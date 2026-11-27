/* =================================================================
   CONTROLE DA LOJA — comportamentos de interface
   - Formulário de gasto: o campo "Motivo" só aparece para PERDA, e
     "Pago com"/"Fornecedor" não se aplicam a perda
   - Fechamento de caixa: a diferença é calculada enquanto você digita
   Tudo funciona sem JavaScript também (o servidor valida do mesmo jeito).
   ================================================================= */

// "1.234,50", "12,5" e "12.5" -> número. Devolve NaN se não for um valor válido.
// Mesma regra do servidor (loja/valores.py): "1.200" sem vírgula é ambíguo -> inválido.
function parseValor(texto) {
  let valor = String(texto || "").replace(/[R$\s]/g, "");
  if (!valor) return NaN;
  if (valor.includes(",")) valor = valor.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(valor)) return NaN;
  return /^\d+(\.\d+)?$/.test(valor) ? parseFloat(valor) : NaN;
}

const paraCentavos = (numero) => Math.round(numero * 100);
const formatarBRL = (centavos) =>
  (centavos / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

function setupFormularioDeGasto() {
  document.querySelectorAll("[data-despesa-form]").forEach((formulario) => {
    const tipo = formulario.querySelector('select[name="tipo"]');
    if (!tipo) return;
    const soPerda = formulario.querySelectorAll("[data-so-perda]");
    const naoPerda = formulario.querySelectorAll("[data-nao-perda]");

    const atualizar = () => {
      const ehPerda = tipo.value === "perda";
      soPerda.forEach((el) => { el.hidden = !ehPerda; });
      naoPerda.forEach((el) => { el.hidden = ehPerda; });
    };
    tipo.addEventListener("change", atualizar);
    atualizar();
  });
}

function setupFechamento() {
  const raiz = document.querySelector("[data-fechamento]");
  if (!raiz) return;

  const troco = raiz.querySelector('input[name="troco_inicial"]');
  const contado = raiz.querySelector('input[name="dinheiro_contado"]');
  const saidaEsperado = raiz.querySelector("[data-esperado]");
  const saidaDiferenca = raiz.querySelector("[data-diferenca]");

  // vindos do servidor com ponto decimal ("100.00")
  const vendasDinheiro = paraCentavos(parseFloat(raiz.dataset.vendasDinheiro) || 0);
  const gastosDinheiro = paraCentavos(parseFloat(raiz.dataset.gastosDinheiro) || 0);

  function atualizar() {
    const trocoValor = parseValor(troco.value);
    const esperado = (Number.isNaN(trocoValor) ? 0 : paraCentavos(trocoValor)) + vendasDinheiro - gastosDinheiro;
    saidaEsperado.textContent = formatarBRL(esperado);

    const contadoValor = parseValor(contado.value);
    saidaDiferenca.classList.remove("is-ok", "is-sobra", "is-falta");
    if (Number.isNaN(contadoValor)) {
      saidaDiferenca.textContent = "Digite quanto você contou para ver a diferença.";
      return;
    }
    const diferenca = paraCentavos(contadoValor) - esperado;
    if (diferenca === 0) {
      saidaDiferenca.textContent = "Bate certinho ✓";
      saidaDiferenca.classList.add("is-ok");
    } else if (diferenca > 0) {
      saidaDiferenca.textContent = `Sobrou ${formatarBRL(diferenca)}`;
      saidaDiferenca.classList.add("is-sobra");
    } else {
      saidaDiferenca.textContent = `Faltou ${formatarBRL(-diferenca)}`;
      saidaDiferenca.classList.add("is-falta");
    }
  }

  [troco, contado].forEach((campo) => campo.addEventListener("input", atualizar));
  atualizar();
}

document.addEventListener("DOMContentLoaded", () => {
  setupFormularioDeGasto();
  setupFechamento();
});
