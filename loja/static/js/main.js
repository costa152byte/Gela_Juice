/* =================================================================
   GELA JUICE — main.js
   Organizado por responsabilidade (Clean Code):
   - Config
   - Dados de produtos
   - Utilitários
   - Carrinho (state + persistência)
   - Renderização (produtos / carrinho)
   - Filtros
   - Checkout via WhatsApp
   - Interações de UI (menu, drawer, scroll, animações)
   ================================================================= */

/* =================================================================
   1. CONFIGURAÇÃO — ALTERE AQUI
   ================================================================= */

// Configuração e produtos agora vêm do Django (injetados no home.html a
// partir do banco de dados — ver loja/views.py e o <script> no fim do
// template). Os valores abaixo só entram em ação se o site for aberto
// como HTML estático, sem o Django por trás (ex: testes rápidos).
const GELA_CONFIG = window.GELA_CONFIG || {
  whatsappNumber: "556199893803",
  address: "QR 629 conjunto 3 casa 5",
  city: "Brasília - DF",
  mapsUrl: "https://maps.app.goo.gl/TQ5a5zDrREUTCkM56",
  instagram: "https://www.instagram.com/gelajuice/",
  criarPedidoUrl: null,
  iniciarPagamentoUrlBase: null,
  csrfToken: null,
};

const WHATSAPP_NUMBER = GELA_CONFIG.whatsappNumber;

const STORE_CONFIG = {
  address: GELA_CONFIG.address,
  city: GELA_CONFIG.city,
  mapsUrl: GELA_CONFIG.mapsUrl,
  instagram: GELA_CONFIG.instagram,
};

/* =================================================================
   2. DADOS DE PRODUTOS
   Fictícios e fáceis de editar. Basta alterar preço, nome, imagem
   ou adicionar novos itens ao array abaixo.
   category: "acai" | "sucos" | "salgados"
   featured: true = aparece em "Os queridinhos da Gela"
   pairing: true = aparece em "Para acompanhar"
   ================================================================= */
// Vem do banco de dados via Django admin (ver o <script> no fim de
// home.html). O array fixo abaixo só é usado como alternativa quando o
// site é aberto sem o Django por trás.
const products = window.GELA_PRODUCTS || [
  { id: 4, name: "Açaí na Garrafa", category: "acai", description: "Praticidade para levar para qualquer lugar.", price: 13.90, image: "img/acai/acai-garrafa.webp", featured: true },
  { id: 5, name: "Suco de Laranja", category: "sucos", description: "Feito com laranjas selecionadas.", price: 8.00, image: "img/sucos/laranja.jpg", featured: false },
  { id: 6, name: "Suco de Maracujá", category: "sucos", description: "Azedinho na medida certa.", price: 9.00, image: "img/sucos/maracuja.jpg", featured: false },
  { id: 8, name: "Abacaxi com Hortelã", category: "sucos", description: "A combinação clássica que refresca.", price: 10.00, image: "img/sucos/abacaxi-hortela.jpg", featured: true },
  { id: 10, name: "Suco de Manga", category: "sucos", description: "Tropical e naturalmente doce.", price: 8.00, image: "img/sucos/manga.jpg", featured: false },
  { id: 11, name: "Pão pizza", category: "salgados", description: "Massa macia com recheio cremoso.", price: 5.00, image: "img/salgados/paopizza.jpg", pairing: true },
  { id: 12, name: "Frango", category: "salgados", description: "Crocante por fora, saboroso por dentro.", price: 5.00, image: "img/salgados/frango.jpg", pairing: true },
  { id: 13, name: "Carne", category: "salgados", description: "Massa amanteigada com recheio especial.", price: 5.00, image: "img/salgados/carne.jpg", pairing: true },
  { id: 14, name: "Enroladinho", category: "salgados", description: "Prático e cheio de sabor.", price: 5.00, image: "img/salgados/enroladinho.jpg", pairing: true },
  { id: 15, name: "Pão de Queijo", category: "salgados", description: "Quentinho e derretendo por dentro.", price: 2.00, image: "img/salgados/pao-de-queijo.jpg", pairing: true },
];

// Combos cadastrados no painel (ids no formato "combo-3", pra não colidir
// com ids de produto dentro do carrinho).
const combos = window.GELA_COMBOS || [];

// Emojis usados como ícone visual enquanto não há fotos reais dos produtos
const CATEGORY_ICON = { acai: "🥣", sucos: "🥤", salgados: "🥐" };

/* =================================================================
   3. UTILITÁRIOS
   ================================================================= */
function formatCurrency(value) {
  return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

function qs(selector, scope = document) {
  return scope.querySelector(selector);
}

function qsa(selector, scope = document) {
  return Array.from(scope.querySelectorAll(selector));
}

/* =================================================================
   4. CARRINHO — STATE E PERSISTÊNCIA (LocalStorage)
   ================================================================= */
const CART_STORAGE_KEY = "gela-juice-cart";
// Código do pedido em andamento (vai no link de acompanhamento da mensagem do
// WhatsApp e na gravação do pedido). Zera quando o carrinho ou os dados mudam;
// enquanto não mudar, tocar de novo em "Finalizar" NÃO cria outro pedido.
let codigoPedidoAtual = null;
let cart = loadCart();

function loadCart() {
  try {
    const raw = localStorage.getItem(CART_STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch (error) {
    console.warn("Não foi possível carregar o carrinho salvo:", error);
    return [];
  }
}

function saveCart() {
  codigoPedidoAtual = null;
  try {
    localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(cart));
  } catch (error) {
    console.warn("Não foi possível salvar o carrinho:", error);
  }
}

function addToCart(item) {
  const existing = cart.find((cartItem) => cartItem.id === item.id);

  if (existing) {
    existing.quantity += 1;
  } else {
    cart.push({
      id: item.id,
      name: item.name,
      price: item.price,
      quantity: 1,
    });
  }

  saveCart();
  renderCart();
  updateCartIndicators();
}

function removeFromCart(id) {
  cart = cart.filter((item) => item.id !== id);
  saveCart();
  renderCart();
  updateCartIndicators();
}

function updateQuantity(id, delta) {
  const item = cart.find((cartItem) => cartItem.id === id);
  if (!item) return;

  item.quantity += delta;

  if (item.quantity <= 0) {
    removeFromCart(id);
    return;
  }

  saveCart();
  renderCart();
  updateCartIndicators();
}

function clearCart() {
  cart = [];
  saveCart();
  renderCart();
  updateCartIndicators();
}

function calculateCartTotal() {
  return cart.reduce((total, item) => total + item.price * item.quantity, 0);
}

function getCartItemCount() {
  return cart.reduce((count, item) => count + item.quantity, 0);
}

/* =================================================================
   5. RENDERIZAÇÃO — PRODUTOS
   ================================================================= */
function createProductCard(product) {
  const template = qs("#product-card-template");
  const card = template.content.cloneNode(true).firstElementChild;

  const imageWrap = qs(".product-card__image-wrap", card);
  const imageEl = qs(".product-card__image", card);
  const badgeEl = qs(".product-card__badge", card);

  if (product.image) {
    imageEl.src = product.image;
    imageEl.alt = product.name;
    imageEl.loading = "lazy";

    // Se a foto não carregar, mostra o emoji da categoria no lugar
    imageEl.addEventListener(
      "error",
      () => showEmojiFallback(imageWrap, imageEl, product),
      { once: true }
    );
  } else {
    // Produto sem foto cadastrada no admin: emoji direto, sem tentar carregar nada
    showEmojiFallback(imageWrap, imageEl, product);
  }

  const soldOut = product.available === false;
  if (soldOut) {
    card.classList.add("product-card--soldout");
    badgeEl.textContent = "Esgotado";
    badgeEl.classList.add("product-card__badge--soldout");
    badgeEl.hidden = false;
  } else if (product.featured) {
    badgeEl.hidden = false;
  } else {
    badgeEl.remove();
  }

  qs(".product-card__open", card).textContent = product.name;
  qs(".product-card__description", card).textContent = product.description;
  qs(".product-card__price", card).textContent = formatCurrency(product.price);

  const addButton = qs(".product-card__add", card);
  if (soldOut) {
    addButton.disabled = true;
    addButton.setAttribute("aria-label", "Esgotado");
  }
  addButton.addEventListener("click", () => {
    addToCart(product);
    showToast("Adicionado ao pedido ✓");
    addButton.classList.add("is-added");
    setTimeout(() => addButton.classList.remove("is-added"), 600);
  });

  // Clicar em qualquer parte do card (menos no botão "+") abre os detalhes.
  // O título é um <button> de verdade, então o teclado também funciona.
  card.addEventListener("click", (event) => {
    if (event.target.closest(".product-card__add")) return;
    openProductModal(product);
  });

  return card;
}

// Troca a foto por um emoji da categoria SEM apagar o selo "Mais pedido"
// (mexer no textContent do contêiner apagaria tudo que está dentro dele).
function showEmojiFallback(imageWrap, imageEl, product) {
  imageEl.remove();
  const emoji = document.createElement("span");
  emoji.className = "product-card__emoji";
  emoji.setAttribute("aria-hidden", "true");
  emoji.textContent = CATEGORY_ICON[product.category] || "🥤";
  imageWrap.appendChild(emoji);
}

function renderProducts(list, containerSelector) {
  const container = qs(containerSelector);
  if (!container) return;

  container.innerHTML = "";
  list.forEach((product) => container.appendChild(createProductCard(product)));

  observeProductCards(container);
}

function renderFeaturedProducts() {
  const featured = products.filter((product) => product.featured).slice(0, 4);
  renderProducts(featured, "#featured-products");
}

function renderPairingProducts() {
  const pairing = products.filter((product) => product.pairing);
  renderProducts(pairing, "#pairing-products");
}

// Estado do cardápio: categoria escolhida + texto da busca
const menuState = { category: "todos", search: "" };

// "Manga", "manga" e "mângá" valem o mesmo na busca (sem acento, sem maiúscula)
function normalizeText(text) {
  return String(text || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

function getFilteredMenuProducts() {
  const term = normalizeText(menuState.search);

  return products.filter((product) => {
    // "combos" não filtra a grade: ele só leva até a seção de combos
    const matchesCategory =
      menuState.category === "todos" ||
      menuState.category === "combos" ||
      product.category === menuState.category;

    const matchesSearch =
      !term ||
      normalizeText(`${product.name} ${product.description} ${product.categoryLabel || ""}`).includes(term);

    return matchesCategory && matchesSearch;
  });
}

function renderMenuProducts() {
  const list = getFilteredMenuProducts();
  renderProducts(list, "#menu-products");

  const emptyMessage = qs("#menu-empty");
  if (emptyMessage) emptyMessage.hidden = list.length > 0;
}

/* =================================================================
   6. FILTROS E BUSCA DO CARDÁPIO (página /cardapio/)
   ================================================================= */
function filterProducts(filter) {
  menuState.category = filter;
  renderMenuProducts();

  qsa(".filter-btn").forEach((btn) => {
    const isActive = btn.dataset.filter === filter;
    btn.classList.toggle("is-active", isActive);
    btn.setAttribute("aria-selected", String(isActive));
  });

  if (filter === "combos") {
    const section = document.getElementById("combos");
    if (section) section.scrollIntoView({ behavior: "smooth" });
  }
}

function setupMenuFilters() {
  const bar = qs("#menu-filters");
  if (!bar) return; // só existe na página do cardápio

  // Categoria que veio na URL (?categoria=sucos); o Django já marcou o botão
  menuState.category = bar.dataset.initial || "todos";

  qsa(".filter-btn", bar).forEach((btn) => {
    btn.addEventListener("click", () => filterProducts(btn.dataset.filter));
  });

  const searchInput = qs("#menu-search");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      menuState.search = searchInput.value;
      renderMenuProducts();
    });
  }
}

/* =================================================================
   7. RENDERIZAÇÃO — CARRINHO
   ================================================================= */
function createCartItemRow(item) {
  const template = qs("#cart-item-template");
  const row = template.content.cloneNode(true).firstElementChild;

  qs(".cart-item__name", row).textContent = item.name;
  qs(".cart-item__unit-price", row).textContent = `${formatCurrency(item.price)} / unidade`;
  qs(".cart-item__count", row).textContent = item.quantity;
  qs(".cart-item__subtotal", row).textContent = formatCurrency(item.price * item.quantity);

  qs(".cart-item__increase", row).addEventListener("click", () => updateQuantity(item.id, 1));
  qs(".cart-item__decrease", row).addEventListener("click", () => updateQuantity(item.id, -1));
  qs(".cart-item__remove", row).addEventListener("click", () => removeFromCart(item.id));

  return row;
}

function renderCart() {
  const container = qs("#cart-items");
  const emptyMessage = qs("#cart-empty-message");

  container.innerHTML = "";

  if (cart.length === 0) {
    container.appendChild(emptyMessage);
    emptyMessage.hidden = false;
  } else {
    cart.forEach((item) => container.appendChild(createCartItemRow(item)));
  }

  qs("#cart-total").textContent = formatCurrency(calculateCartTotal());

  const checkoutForm = qs("#checkout-form");
  if (checkoutForm) checkoutForm.hidden = cart.length === 0;
}

function updateCartIndicators() {
  const count = getCartItemCount();
  const total = calculateCartTotal();

  const cartCountEl = qs("#cart-count");
  cartCountEl.textContent = count;
  cartCountEl.hidden = count === 0;

  const bottomBadge = qs("#bottom-cart-count");
  if (bottomBadge) {
    bottomBadge.textContent = count;
    bottomBadge.hidden = count === 0;
  }

  const cartFab = qs("#cart-fab");
  const cartFabSummary = qs("#cart-fab-summary");

  if (count > 0) {
    cartFabSummary.textContent = `🛒 ${count} ${count === 1 ? "item" : "itens"} • ${formatCurrency(total)}`;
    cartFab.hidden = false;
  } else {
    cartFab.hidden = true;
  }
}

/* ---------- Dados do cliente (formulário do carrinho) ---------- */
const CHECKOUT_STORAGE_KEY = "gela-juice-checkout";

// Só dígitos com DDD (10 ou 11). Aceita "(61) 99876-5432" e "+55 61 99876-5432".
// Mesma regra do servidor (loja/views.py: normalizar_telefone).
function normalizarTelefone(texto) {
  let digitos = String(texto || "").replace(/\D/g, "");
  if (digitos.startsWith("55") && (digitos.length === 12 || digitos.length === 13)) digitos = digitos.slice(2);
  return digitos.length === 10 || digitos.length === 11 ? digitos : "";
}

function formatarTelefone(digitos) {
  if (digitos.length === 11) return `(${digitos.slice(0, 2)}) ${digitos.slice(2, 7)}-${digitos.slice(7)}`;
  if (digitos.length === 10) return `(${digitos.slice(0, 2)}) ${digitos.slice(2, 6)}-${digitos.slice(6)}`;
  return digitos;
}

// 12 letras minúsculas/dígitos, gerados no navegador (crypto = aleatório de verdade).
// Bytes >= 252 são descartados: 256 não é múltiplo de 36, e usar o "resto" daria
// um pouco mais de chance às primeiras letras.
function gerarCodigoPedido() {
  const alfabeto = "abcdefghijklmnopqrstuvwxyz0123456789";
  const cripto = window.crypto || window.msCrypto;
  let codigo = "";
  while (codigo.length < 12) {
    const bytes = new Uint8Array(24);
    cripto.getRandomValues(bytes);
    for (const byte of bytes) {
      if (byte < 252 && codigo.length < 12) codigo += alfabeto[byte % 36];
    }
  }
  return codigo;
}

function mostrarErroCheckout(mensagem, campo) {
  const erro = qs("#co-erro");
  if (erro) {
    erro.textContent = mensagem;
    erro.hidden = false;
  }
  if (campo) {
    campo.setAttribute("aria-invalid", "true");
    campo.focus();
  }
  return { ok: false };
}

function limparErroCheckout() {
  const erro = qs("#co-erro");
  if (erro) erro.hidden = true;
  qsa("#checkout-form [aria-invalid]").forEach((campo) => campo.removeAttribute("aria-invalid"));
}

// Lê e valida o formulário. Sem o formulário na página (site aberto como HTML
// puro), segue sem dados — o cliente preenche na conversa do WhatsApp.
function validarCheckout() {
  const form = qs("#checkout-form");
  if (!form) return { ok: true, dados: null };

  const nome = form.elements.nome.value.trim();
  const telefoneDigitado = form.elements.telefone.value.trim();
  const telefone = normalizarTelefone(telefoneDigitado);
  const entrega = form.elements.entrega.value === "entrega" ? "entrega" : "retirada";
  const endereco = form.elements.endereco.value.trim();
  const observacoes = form.elements.observacoes.value.trim();

  if (nome.length < 2) return mostrarErroCheckout("Diga seu nome para sabermos quem é o pedido.", form.elements.nome);
  if (telefoneDigitado && !telefone) {
    return mostrarErroCheckout("O WhatsApp parece incompleto. Use DDD + número, ex: (61) 99999-9999.", form.elements.telefone);
  }
  if (entrega === "entrega" && endereco.length < 5) {
    return mostrarErroCheckout("Informe o endereço para a entrega.", form.elements.endereco);
  }

  limparErroCheckout();
  return { ok: true, dados: { nome, telefone, entrega, endereco: entrega === "entrega" ? endereco : "", observacoes } };
}

function salvarCheckout(dados) {
  try {
    // observações ficam de fora: valem só para este pedido
    const { nome, telefone, entrega, endereco } = dados;
    localStorage.setItem(CHECKOUT_STORAGE_KEY, JSON.stringify({ nome, telefone, entrega, endereco }));
  } catch (error) {
    /* sem localStorage (modo privado): o cliente só precisa digitar de novo */
  }
}

function setupCheckoutForm() {
  const form = qs("#checkout-form");
  if (!form) return;

  const campoEndereco = qs("#co-endereco-campo");
  const atualizarEndereco = () => {
    campoEndereco.hidden = form.elements.entrega.value !== "entrega";
  };

  // quem já pediu antes não precisa digitar tudo de novo
  try {
    const salvo = JSON.parse(localStorage.getItem(CHECKOUT_STORAGE_KEY) || "null");
    if (salvo && typeof salvo === "object") {
      form.elements.nome.value = salvo.nome || "";
      form.elements.telefone.value = salvo.telefone ? formatarTelefone(salvo.telefone) : "";
      form.elements.endereco.value = salvo.endereco || "";
      if (salvo.entrega === "entrega") form.elements.entrega.value = "entrega";
    }
  } catch (error) {
    /* dado salvo corrompido: ignora */
  }
  atualizarEndereco();

  form.addEventListener("input", () => {
    codigoPedidoAtual = null; // dados mudaram: o próximo envio é um pedido novo
    limparErroCheckout();
  });
  form.addEventListener("change", () => {
    atualizarEndereco();
    codigoPedidoAtual = null;
  });
  // Enter dentro de um campo não deve "enviar" o formulário (recarregaria a página)
  form.addEventListener("submit", (evento) => evento.preventDefault());
}

/* =================================================================
   8. CHECKOUT VIA WHATSAPP
   ================================================================= */
// Sem `dados`, devolve a mensagem "genérica" (botões de WhatsApp do site, que
// deixam o cliente preencher nome/entrega na própria conversa).
function buildWhatsAppMessage(dados = null, codigo = null) {
  if (cart.length === 0) {
    return "Olá! Gostaria de conhecer o cardápio da Gela Juice.";
  }

  const lines = cart.map(
    (item) => `${item.quantity}x ${item.name}\n${formatCurrency(item.price * item.quantity)}`
  );

  const total = formatCurrency(calculateCartTotal());

  let rodape;
  if (dados) {
    rodape = [`Nome: ${dados.nome}`];
    if (dados.telefone) rodape.push(`WhatsApp: ${formatarTelefone(dados.telefone)}`);
    rodape.push(dados.entrega === "entrega" ? `Entrega em: ${dados.endereco}` : "Retirada na loja");
    if (dados.observacoes) rodape.push(`Observações: ${dados.observacoes}`);
    if (codigo && GELA_CONFIG.criarPedidoUrl) {
      rodape.push("", `Acompanhe seu pedido: ${window.location.origin}/pedido/${codigo}/`);
    }
  } else {
    rodape = ["Nome:", "Forma de entrega/retirada:", "Observações:"];
  }

  return [
    "Olá! 👋",
    "",
    "Gostaria de fazer um pedido na Gela Juice.",
    "",
    "🥤 MEU PEDIDO",
    "",
    ...lines,
    "",
    "------------------",
    "",
    `TOTAL: ${total}`,
    "",
    ...rodape,
  ].join("\n");
}

function getWhatsAppUrl(message) {
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(message)}`;
}

/* Grava o pedido no banco (pra aparecer no painel/dashboard) antes de
   seguir pro WhatsApp ou pro pagamento online. Se o Django não estiver
   configurado (site aberto como HTML puro) ou a gravação falhar, o
   checkout continua normalmente — isso nunca deve travar uma venda. */
async function registrarPedidoNoBanco(dados, codigo) {
  if (!GELA_CONFIG.criarPedidoUrl || cart.length === 0) return null;

  try {
    const response = await fetch(GELA_CONFIG.criarPedidoUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": GELA_CONFIG.csrfToken || "",
      },
      body: JSON.stringify({
        codigo,
        nome: dados ? dados.nome : "",
        telefone: dados ? dados.telefone : "",
        forma_entrega: dados ? dados.entrega : "retirada",
        endereco: dados ? dados.endereco : "",
        observacoes: dados ? dados.observacoes : "",
        itens: cart.map((item) => ({
          id: item.id,
          name: item.name,
          price: item.price,
          quantity: item.quantity,
        })),
      }),
    });

    if (response.status === 409) {
      // algum item acabou depois que a página carregou
      const data = await response.json().catch(() => ({}));
      return { conflict: true, message: data.erro || "Alguns itens acabaram." };
    }
    if (!response.ok) return null;
    return await response.json(); // { pedido_id, total, codigo, acompanhar_url, repetido }
  } catch (error) {
    console.warn("Não foi possível registrar o pedido no banco:", error);
    return null;
  }
}

function checkoutWhatsApp() {
  if (cart.length === 0) return;

  const validacao = validarCheckout();
  if (!validacao.ok) return; // a mensagem de erro já está na tela

  const dados = validacao.dados;
  if (dados) salvarCheckout(dados);

  // Mesmo código no link da mensagem e na gravação; reaproveitado se a pessoa
  // tocar de novo sem mexer em nada (o servidor devolve o pedido que já existe).
  if (!codigoPedidoAtual) codigoPedidoAtual = gerarCodigoPedido();
  const codigo = codigoPedidoAtual;
  const message = buildWhatsAppMessage(dados, codigo);

  // Em segundo plano e SEM esperar: o window.open precisa acontecer logo no
  // clique, senão o navegador do celular bloqueia a nova aba.
  registrarPedidoNoBanco(dados, codigo).then((resultado) => {
    if (resultado && resultado.conflict) showToast(resultado.message);
  });
  window.open(getWhatsAppUrl(message), "_blank", "noopener");
}

/* Fluxo de pagamento online (Pix/Cartão via Mercado Pago): registra o
   pedido e só então redireciona pro checkout — precisamos do ID do
   pedido salvo antes de iniciar o pagamento. */
async function checkoutPagamentoOnline() {
  if (cart.length === 0) return;

  if (!GELA_CONFIG.criarPedidoUrl || !GELA_CONFIG.iniciarPagamentoUrlBase) {
    showToast("Pagamento online indisponível neste momento.");
    return;
  }

  const validacao = validarCheckout();
  if (!validacao.ok) return;
  const dados = validacao.dados;
  if (dados) salvarCheckout(dados);

  if (!codigoPedidoAtual) codigoPedidoAtual = gerarCodigoPedido();
  const resultado = await registrarPedidoNoBanco(dados, codigoPedidoAtual);

  if (resultado && resultado.conflict) {
    showToast(resultado.message);
    return;
  }

  if (!resultado || !resultado.pedido_id) {
    showToast("Não foi possível iniciar o pagamento. Tente pelo WhatsApp.");
    return;
  }

  window.location.href = `${GELA_CONFIG.iniciarPagamentoUrlBase}${resultado.pedido_id}/`;
}

/* =================================================================
   9. UI — MENU MOBILE
   ================================================================= */
function setupMobileMenu() {
  const menuToggle = qs("#menu-toggle");
  const nav = qs("#primary-nav");
  const overlay = qs("#mobile-nav-overlay");

  function closeMenu() {
    nav.classList.remove("is-open");
    overlay.hidden = true;
    menuToggle.setAttribute("aria-expanded", "false");
  }

  function openMenu() {
    nav.classList.add("is-open");
    overlay.hidden = false;
    menuToggle.setAttribute("aria-expanded", "true");
  }

  menuToggle.addEventListener("click", () => {
    const isOpen = nav.classList.contains("is-open");
    isOpen ? closeMenu() : openMenu();
  });

  overlay.addEventListener("click", closeMenu);

  // ESC fecha o dropdown e devolve o foco ao botão do hambúrguer
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && nav.classList.contains("is-open")) {
      closeMenu();
      menuToggle.focus();
    }
  });

  // Se a tela passar a ser larga (ex: girar o celular) com o menu aberto,
  // fecha — senão o overlay invisível continuaria cobrindo a página.
  window.matchMedia("(min-width: 901px)").addEventListener("change", (event) => {
    if (event.matches) closeMenu();
  });
  qsa("a", nav).forEach((link) => link.addEventListener("click", closeMenu));
}

/* =================================================================
   10. UI — CARRINHO (DRAWER)
   ================================================================= */
function setupCartDrawer() {
  const drawer = qs("#cart-drawer");
  const overlay = qs("#cart-overlay");
  const openTriggers = [qs("#cart-toggle"), qs("#cart-fab"), qs("#bottom-cart-btn")].filter(Boolean);
  const closeBtn = qs("#cart-close");

  function openDrawer() {
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    overlay.hidden = false;
    qs("#cart-toggle").setAttribute("aria-expanded", "true");
  }

  function closeDrawer() {
    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    overlay.hidden = true;
    qs("#cart-toggle").setAttribute("aria-expanded", "false");
  }

  openTriggers.forEach((trigger) => trigger.addEventListener("click", openDrawer));
  closeBtn.addEventListener("click", closeDrawer);
  overlay.addEventListener("click", closeDrawer);

  qs("#cart-clear").addEventListener("click", clearCart);
  qs("#checkout-whatsapp-btn").addEventListener("click", checkoutWhatsApp);

  const checkoutPaymentBtn = qs("#checkout-payment-btn");
  if (checkoutPaymentBtn) {
    checkoutPaymentBtn.addEventListener("click", checkoutPagamentoOnline);
  }
}

/* =================================================================
   11. UI — BOTÕES DE WHATSAPP (hero, flutuante, footer)
   ================================================================= */
function setupWhatsAppButtons() {
  const targets = [
    qs("#hero-whatsapp-btn"),
    qs("#whatsapp-fab"),
    qs("#footer-whatsapp-link"),
    qs("#nav-whatsapp-btn"),
    qs("#bottom-contact-link"),
  ].filter(Boolean);

  targets.forEach((link) => {
    link.href = getWhatsAppUrl(buildWhatsAppMessage());
    link.addEventListener("click", (event) => {
      // Atualiza a mensagem no clique para refletir o carrinho mais recente
      event.currentTarget.href = getWhatsAppUrl(buildWhatsAppMessage());
    });
  });
}

function setupComboButtons() {
  qsa(".combo-card__btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const combo = combos.find((item) => item.id === btn.dataset.comboId);
      if (!combo || combo.available === false) return;

      addToCart({ id: combo.id, name: combo.name, price: combo.price });
      showToast("Adicionado ao pedido ✓");
      btn.classList.add("is-added");
      setTimeout(() => btn.classList.remove("is-added"), 600);
    });
  });
}

/* =================================================================
   12. UI — LOCALIZAÇÃO / INSTAGRAM (usa STORE_CONFIG)
   ================================================================= */
function setupStoreLinks() {
  const addressEl = qs("#location-address");
  if (addressEl) addressEl.textContent = STORE_CONFIG.address;

  const howToArriveBtn = qs("#how-to-arrive-btn");
  if (howToArriveBtn) howToArriveBtn.href = STORE_CONFIG.mapsUrl;

  const instagramFollowBtn = qs("#instagram-follow-btn");
  if (instagramFollowBtn) instagramFollowBtn.href = STORE_CONFIG.instagram;

  const footerInstagramLink = qs("#footer-instagram-link");
  if (footerInstagramLink) footerInstagramLink.href = STORE_CONFIG.instagram;
}

/* Posts reais do Instagram embutidos via widget oficial.
   Adicione o link do post (ex: "https://www.instagram.com/p/XXXXXXX/")
   para ele aparecer na seção "Siga a Gela". */
const instagramPosts = [
  "https://www.instagram.com/p/DcE82xCtK11/",
  "https://www.instagram.com/p/DcE8xGKNiwZ/",
];

function renderInstagramPosts() {
  const container = qs("#instagram-posts");
  if (!container) return;

  container.innerHTML = "";

  instagramPosts.forEach((permalink) => {
    const blockquote = document.createElement("blockquote");
    blockquote.className = "instagram-media";
    blockquote.setAttribute("data-instgrm-permalink", permalink);
    blockquote.setAttribute("data-instgrm-version", "14");
    container.appendChild(blockquote);
  });

  processInstagramEmbeds();
}

// O script oficial do Instagram (embed.js) carrega de forma assíncrona e só
// processa automaticamente os blockquotes que já existiam quando ele carregou.
// Como os nossos são inseridos depois (via JS), chamamos .process() manualmente
// — e tentamos de novo em 300ms se o script ainda não tiver carregado.
function processInstagramEmbeds() {
  if (window.instgrm && window.instgrm.Embeds) {
    window.instgrm.Embeds.process();
  } else {
    setTimeout(processInstagramEmbeds, 300);
  }
}

/* =================================================================
   13. UI — TOAST DE FEEDBACK
   ================================================================= */
let toastTimeout;
function showToast(message) {
  const toast = qs("#toast");
  toast.textContent = message;
  toast.hidden = false;

  requestAnimationFrame(() => toast.classList.add("is-visible"));

  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => { toast.hidden = true; }, 250);
  }, 2200);
}

/* =================================================================
   14. UI — ANIMAÇÕES (IntersectionObserver)
   ================================================================= */
let cardObserver;

function getCardObserver() {
  if (cardObserver) return cardObserver;

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (prefersReducedMotion) {
    cardObserver = { observe: (el) => el.classList.add("is-visible") };
    return cardObserver;
  }

  cardObserver = new IntersectionObserver(
    (entries, observer) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.15 }
  );

  return cardObserver;
}

function observeProductCards(container) {
  const observer = getCardObserver();
  qsa(".product-card", container).forEach((card) => observer.observe(card));
}


/* =================================================================
   MODAL DE DETALHES DO PRODUTO
   Abre ao clicar num card: galeria de fotos + descrição detalhada.
   Usa o <dialog> nativo (foco preso, ESC e fundo escurecido de graça).
   Os dados vêm de window.GELA_PRODUCTS (images, longDescription...).
   ================================================================= */
const productModal = {
  dialog: null,
  product: null,
  images: [],
  index: 0,
  touchStartX: null,
};

function getProductImages(product) {
  if (Array.isArray(product.images) && product.images.length) return product.images;
  if (product.image) return [{ src: product.image, alt: product.name }];
  return [];
}

function openProductModal(product) {
  if (!productModal.dialog) return;

  productModal.product = product;
  productModal.images = getProductImages(product);
  productModal.index = 0;

  qs("#product-modal-title").textContent = product.name;
  qs("#product-modal-category").textContent = product.categoryLabel || "";
  qs("#product-modal-description").textContent =
    product.longDescription || product.description || "";
  qs("#product-modal-price").textContent = formatCurrency(product.price);

  const addButton = qs("#product-modal-add");
  const soldOut = product.available === false;
  addButton.disabled = soldOut;
  addButton.textContent = soldOut ? "Esgotado" : "Adicionar ao pedido";

  renderModalGallery();

  const dialog = productModal.dialog;
  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  } else {
    dialog.setAttribute("open", ""); // navegadores muito antigos
  }
  document.body.classList.add("is-modal-open");
}

function closeProductModal() {
  const dialog = productModal.dialog;
  if (!dialog) return;

  if (typeof dialog.close === "function" && dialog.open) {
    dialog.close(); // dispara o evento "close", que limpa o estado abaixo
  } else {
    dialog.removeAttribute("open");
    document.body.classList.remove("is-modal-open");
  }
}

function changeModalImage(step) {
  const total = productModal.images.length;
  if (total < 2) return;
  productModal.index = (productModal.index + step + total) % total;
  renderModalGallery();
}

function goToModalImage(index) {
  productModal.index = index;
  renderModalGallery();
}

function renderModalGallery() {
  const { product, images, index } = productModal;

  const imageEl = qs("#product-modal-image");
  const emojiEl = qs("#product-modal-emoji");
  const prevBtn = qs("#product-modal-prev");
  const nextBtn = qs("#product-modal-next");
  const counterEl = qs("#product-modal-counter");
  const thumbsEl = qs("#product-modal-thumbs");

  const showEmoji = () => {
    imageEl.hidden = true;
    emojiEl.hidden = false;
    emojiEl.textContent = CATEGORY_ICON[product.category] || "🥤";
  };

  if (images.length > 0) {
    const current = images[index];
    emojiEl.hidden = true;
    imageEl.hidden = false;
    imageEl.onerror = showEmoji; // foto quebrada: cai pro emoji
    imageEl.src = current.src;
    imageEl.alt = current.alt || product.name;
  } else {
    showEmoji();
  }

  const hasMany = images.length > 1;
  prevBtn.hidden = !hasMany;
  nextBtn.hidden = !hasMany;
  counterEl.hidden = !hasMany;
  counterEl.textContent = `${index + 1} / ${images.length}`;

  thumbsEl.hidden = !hasMany;
  thumbsEl.innerHTML = "";
  if (hasMany) {
    images.forEach((image, i) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "product-modal__thumb";
      button.setAttribute("aria-label", `Ver foto ${i + 1} de ${images.length}`);
      if (i === index) button.setAttribute("aria-current", "true");

      const thumb = document.createElement("img");
      thumb.src = image.src;
      thumb.alt = "";
      thumb.loading = "lazy";
      button.appendChild(thumb);

      button.addEventListener("click", () => goToModalImage(i));
      item.appendChild(button);
      thumbsEl.appendChild(item);
    });
  }
}

function setupProductModal() {
  const dialog = qs("#product-modal");
  if (!dialog) return;
  productModal.dialog = dialog;

  qs("#product-modal-close").addEventListener("click", closeProductModal);
  qs("#product-modal-prev").addEventListener("click", () => changeModalImage(-1));
  qs("#product-modal-next").addEventListener("click", () => changeModalImage(1));

  // Clique no fundo escurecido (fora da janela) fecha. O clique no
  // backdrop chega com o próprio <dialog> como alvo.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) closeProductModal();
  });

  // Também chamado quando o usuário aperta ESC (comportamento nativo)
  dialog.addEventListener("close", () => {
    document.body.classList.remove("is-modal-open");
  });

  dialog.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") changeModalImage(-1);
    if (event.key === "ArrowRight") changeModalImage(1);
  });

  // Deslizar o dedo na foto troca de imagem (celular)
  const stage = qs("#product-modal-stage");
  stage.addEventListener("touchstart", (event) => {
    productModal.touchStartX = event.changedTouches[0].clientX;
  }, { passive: true });
  stage.addEventListener("touchend", (event) => {
    if (productModal.touchStartX === null) return;
    const deltaX = event.changedTouches[0].clientX - productModal.touchStartX;
    productModal.touchStartX = null;
    if (Math.abs(deltaX) > 40) changeModalImage(deltaX < 0 ? 1 : -1);
  }, { passive: true });

  // Adicionar pelo modal: fecha a janela e só então mostra o aviso
  // (o aviso ficaria escondido atrás de um <dialog> aberto).
  qs("#product-modal-add").addEventListener("click", () => {
    const product = productModal.product;
    if (!product || product.available === false) return;
    addToCart(product);
    closeProductModal();
    showToast("Adicionado ao pedido ✓");
  });
}

/* =================================================================
   UI — CABEÇALHO, DROPDOWN DO MENU E DESTAQUE DA SEÇÃO ATIVA
   ================================================================= */

// Cabeçalho transparente no topo da página; sólido (com sombra) ao rolar.
function setupHeaderScroll() {
  const header = qs("#header");
  if (!header) return;

  let ticking = false;
  const update = () => {
    header.classList.toggle("is-scrolled", window.scrollY > 8);
    ticking = false;
  };

  window.addEventListener(
    "scroll",
    () => {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(update); // no máximo 1 atualização por quadro
      }
    },
    { passive: true }
  );
  update();
}

// Dropdown "Cardápio" (computador). No desktop abre também ao passar o
// mouse (CSS); aqui cuidamos do clique/teclado: botão da setinha, clique
// fora e ESC fecham. No celular ele fica sempre aberto dentro da gaveta.
function setupNavDropdown() {
  const dropdown = qs("[data-dropdown]");
  if (!dropdown) return;

  const toggle = qs(".nav-dropdown__toggle", dropdown);
  const setOpen = (open) => {
    dropdown.classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
  };

  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    setOpen(!dropdown.classList.contains("is-open"));
  });

  document.addEventListener("click", (event) => {
    if (!dropdown.contains(event.target)) setOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && dropdown.classList.contains("is-open")) {
      setOpen(false);
      toggle.focus();
    }
  });

  qsa(".nav-dropdown__item, .nav-dropdown__all", dropdown).forEach((link) =>
    link.addEventListener("click", () => setOpen(false))
  );
}

// Marca no menu a seção da página que está na tela (Sobre, Localização...).
// Só considera links que apontam para a página atual (ex: /#sobre na home).
function setupScrollSpy() {
  if (!("IntersectionObserver" in window)) return;

  const targets = qsa(".header__nav-link[data-nav]")
    .map((link) => {
      const url = new URL(link.href, window.location.href);
      if (!url.hash || url.pathname !== window.location.pathname) return null;
      return { link, section: document.getElementById(url.hash.slice(1)) };
    })
    .filter((target) => target && target.section);

  if (!targets.length) return;

  // Links "da página" (aria-current="page"): saem de cena enquanto uma
  // seção está marcada e voltam quando nenhuma está.
  const pageLinks = qsa('.header__nav-link[aria-current="page"]');
  const visible = new Set();

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) visible.add(entry.target);
        else visible.delete(entry.target);
      });

      const active = targets.find((target) => visible.has(target.section));
      targets.forEach((target) => target.link.removeAttribute("aria-current"));

      if (active) {
        active.link.setAttribute("aria-current", "true");
        pageLinks.forEach((link) => link.removeAttribute("aria-current"));
      } else {
        pageLinks.forEach((link) => link.setAttribute("aria-current", "page"));
      }
    },
    // faixa fina no meio da tela: a seção "ativa" é a que cruza o centro
    { rootMargin: "-45% 0px -50% 0px" }
  );

  targets.forEach((target) => observer.observe(target.section));
}

/* =================================================================
   15. INICIALIZAÇÃO
   ================================================================= */
function setCurrentYear() {
  const yearEl = qs("#current-year");
  if (yearEl) yearEl.textContent = new Date().getFullYear();
}

function init() {
  // Cardápio/filtros primeiro: o estado inicial (categoria da URL) precisa
  // estar definido antes de desenhar a grade.
  setupMenuFilters();

  renderFeaturedProducts();
  renderPairingProducts();
  renderMenuProducts();
  renderCart();
  updateCartIndicators();
  setupCheckoutForm();

  setupMobileMenu();
  setupNavDropdown();
  setupHeaderScroll();
  setupScrollSpy();
  setupCartDrawer();
  setupProductModal();
  setupWhatsAppButtons();
  setupComboButtons();
  setupStoreLinks();
  renderInstagramPosts();
  setCurrentYear();
}

document.addEventListener("DOMContentLoaded", init);
