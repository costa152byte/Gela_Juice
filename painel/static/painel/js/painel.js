/* =================================================================
   PAINEL — comportamentos de interface
   - Pré-visualização do card enquanto o produto é editado
   - Arrastar para reordenar linhas (computador); ↑ ↓ funcionam em qualquer tela
   - Aviso temporário (toast)
   As ações de linha (esgotar, ativar, preço, mover) são feitas pelo HTMX
   direto nos templates (atributos hx-*), sem JavaScript aqui.
   ================================================================= */

// Os mesmos emojis usados no site (loja/static/js/main.js: CATEGORY_ICON)
const EMOJI_POR_CATEGORIA = { acai: "🥣", sucos: "🥤", salgados: "🥐" };

function getCsrfToken() {
  return document.body.dataset.csrf || "";
}

/* ---------------- aviso temporário ---------------- */
let toastTimer;
function mostrarAviso(mensagem, erro = false) {
  const toast = document.getElementById("painel-toast");
  if (!toast) return;
  toast.textContent = mensagem;
  toast.classList.toggle("painel-toast--error", erro);
  toast.hidden = false;
  requestAnimationFrame(() => toast.classList.add("is-visible"));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => { toast.hidden = true; }, 220);
  }, 2400);
}

/* ---------------- pré-visualização do produto ---------------- */
function formatarPreco(texto) {
  // aceita "13,90", "13.90" e "1.234,50"
  let valor = String(texto || "").replace(/[R$\s]/g, "");
  if (valor.includes(",")) valor = valor.replace(/\./g, "").replace(",", ".");
  const numero = parseFloat(valor);
  if (Number.isNaN(numero) || numero < 0) return "R$ 0,00";
  return numero.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

function setupProdutoPreview() {
  const raiz = document.querySelector("[data-produto-preview]");
  if (!raiz) return;

  const campo = (id) => document.getElementById(id);
  const nome = campo("id_nome");
  const descricao = campo("id_descricao");
  const preco = campo("id_preco");
  const categoria = campo("id_categoria");
  const foto = campo("id_imagem");
  const disponivel = campo("id_disponivel");
  const destaque = campo("id_destaque");

  const previewCard = campo("preview-card");
  const previewNome = campo("preview-nome");
  const previewDescricao = campo("preview-descricao");
  const previewPreco = campo("preview-preco");
  const previewImg = campo("preview-img");
  const previewEmoji = campo("preview-emoji");
  const previewBadge = campo("preview-badge");

  let urlFoto = raiz.dataset.imagemAtual || "";

  function atualizar() {
    previewNome.textContent = nome.value.trim() || "Nome do produto";
    previewDescricao.textContent = descricao.value.trim() || "A descrição curta aparece aqui.";
    previewPreco.textContent = formatarPreco(preco.value);

    if (urlFoto) {
      previewImg.src = urlFoto;
      previewImg.hidden = false;
      previewEmoji.hidden = true;
    } else {
      previewImg.hidden = true;
      previewEmoji.hidden = false;
      previewEmoji.textContent = EMOJI_POR_CATEGORIA[categoria.value] || "🥤";
    }

    const esgotado = disponivel && !disponivel.checked;
    previewCard.classList.toggle("product-card--soldout", esgotado);
    previewBadge.classList.toggle("product-card__badge--soldout", esgotado);
    if (esgotado) {
      previewBadge.textContent = "Esgotado";
      previewBadge.hidden = false;
    } else if (destaque && destaque.checked) {
      previewBadge.textContent = "Mais pedido";
      previewBadge.hidden = false;
    } else {
      previewBadge.hidden = true;
    }
  }

  [nome, descricao, preco, categoria, disponivel, destaque].forEach((el) => {
    if (el) {
      el.addEventListener("input", atualizar);
      el.addEventListener("change", atualizar);
    }
  });

  if (foto) {
    foto.addEventListener("change", () => {
      const arquivo = foto.files && foto.files[0];
      if (arquivo) urlFoto = URL.createObjectURL(arquivo); // só no navegador; nada é enviado ainda
      atualizar();
    });
  }

  atualizar();
}

/* ---------------- arrastar para reordenar ---------------- */
// Usa delegação de eventos no document: continua funcionando depois que o
// HTMX troca blocos inteiros da página (↑ ↓).
function setupReordenar() {
  let arrastada = null;
  let ordemAntes = "";

  const idsDoCorpo = (corpo) =>
    Array.from(corpo.querySelectorAll("tr[data-reorder-row]")).map((linha) => Number(linha.dataset.id));

  // A linha só vira "arrastável" quando o clique começa na alça (⋮⋮) —
  // assim dá para selecionar texto e usar os campos normalmente.
  document.addEventListener("mousedown", (evento) => {
    const alca = evento.target.closest && evento.target.closest(".drag-handle");
    if (alca) alca.closest("tr").draggable = true;
  });

  document.addEventListener("dragstart", (evento) => {
    const linha = evento.target.closest && evento.target.closest("tr[data-reorder-row]");
    if (!linha || !linha.draggable) return;
    arrastada = linha;
    ordemAntes = idsDoCorpo(linha.parentElement).join(",");
    linha.classList.add("is-dragging");
    if (evento.dataTransfer) {
      evento.dataTransfer.effectAllowed = "move";
      evento.dataTransfer.setData("text/plain", linha.dataset.id);
    }
  });

  document.addEventListener("dragover", (evento) => {
    if (!arrastada) return;
    const corpo = evento.target.closest && evento.target.closest("tbody[data-reorder-url]");
    if (!corpo || corpo !== arrastada.parentElement) return; // só dentro da mesma categoria
    evento.preventDefault();

    const outras = Array.from(corpo.querySelectorAll("tr[data-reorder-row]:not(.is-dragging)"));
    const depoisDe = outras.find((linha) => {
      const caixa = linha.getBoundingClientRect();
      return evento.clientY < caixa.top + caixa.height / 2;
    });
    if (depoisDe) corpo.insertBefore(arrastada, depoisDe);
    else corpo.appendChild(arrastada);
  });

  // sem isto, alguns navegadores tentam "abrir" o texto solto
  document.addEventListener("drop", (evento) => {
    if (arrastada) evento.preventDefault();
  });

  document.addEventListener("dragend", async () => {
    if (!arrastada) return;
    const linha = arrastada;
    arrastada = null;
    linha.classList.remove("is-dragging");
    linha.draggable = false;

    const corpo = linha.parentElement;
    const ids = idsDoCorpo(corpo);
    if (ids.join(",") === ordemAntes) return; // soltou no mesmo lugar

    try {
      const resposta = await fetch(corpo.dataset.reorderUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
        body: JSON.stringify({ ids }),
      });
      if (!resposta.ok) throw new Error(String(resposta.status));
      mostrarAviso("Ordem salva ✓");
    } catch (erro) {
      mostrarAviso("Não foi possível salvar a ordem. Atualizando a página...", true);
      setTimeout(() => window.location.reload(), 1400);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupProdutoPreview();
  setupReordenar();
});
