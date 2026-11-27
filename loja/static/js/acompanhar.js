/* =================================================================
   ACOMPANHAMENTO DO PEDIDO — atualiza a página sozinha.
   De 15 em 15 segundos pergunta ao servidor o status; se mudou, recarrega.
   Para quando o pedido termina (concluído/cancelado) e não consulta com a
   aba escondida (poupa bateria e dados do cliente).
   ================================================================= */
(function () {
  const raiz = document.getElementById("track");
  if (!raiz || raiz.dataset.final === "true") return;

  const url = raiz.dataset.statusUrl;
  const statusAtual = raiz.dataset.status;
  const INTERVALO_MS = 15000;

  async function verificar() {
    if (document.visibilityState === "hidden") return;
    try {
      const resposta = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (!resposta.ok) return;
      const dados = await resposta.json();
      if (dados.status !== statusAtual) window.location.reload();
    } catch (erro) {
      /* sem internet por um instante: tenta de novo no próximo ciclo */
    }
  }

  setInterval(verificar, INTERVALO_MS);
  // ao voltar para a aba, confere na hora (não espera o próximo ciclo)
  document.addEventListener("visibilitychange", verificar);
})();
