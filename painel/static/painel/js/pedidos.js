/* =================================================================
   QUADRO DE PEDIDOS — aviso de pedido novo
   De 10 em 10 segundos pergunta ao servidor se chegou pedido. Se chegou:
   toca um aviso (se o som estiver ligado), mostra um aviso na tela,
   atualiza o quadro e põe o número de pendentes no título da aba.
   O navegador só libera som depois de um toque do usuário — por isso o
   botão "Som". A escolha fica guardada neste aparelho.
   ================================================================= */
(function () {
  const raiz = document.querySelector("[data-notificador]");
  if (!raiz) return;

  const url = raiz.dataset.url;
  let ultimoId = Number(raiz.dataset.ultimoId) || 0;
  const botaoSom = document.getElementById("btn-som");
  const tituloOriginal = document.title.replace(/^\(\d+\)\s*/, "");
  const CHAVE_SOM = "gela-painel-som";
  const INTERVALO_MS = 10000;

  let somLigado = false;
  try { somLigado = localStorage.getItem(CHAVE_SOM) === "on"; } catch (e) { /* sem localStorage */ }
  let audio = null;

  function contextoDeAudio() {
    if (!audio) {
      const Classe = window.AudioContext || window.webkitAudioContext;
      if (!Classe) return null;
      audio = new Classe();
    }
    if (audio.state === "suspended") audio.resume();
    return audio;
  }

  // dois tons curtos (agudo-grave), sem arquivo de som
  function tocarAviso() {
    if (!somLigado) return;
    const ctx = contextoDeAudio();
    if (!ctx) return;
    [[880, 0], [660, 0.22]].forEach(([frequencia, atraso]) => {
      const osc = ctx.createOscillator();
      const ganho = ctx.createGain();
      const inicio = ctx.currentTime + atraso;
      osc.frequency.value = frequencia;
      ganho.gain.setValueAtTime(0.0001, inicio);
      ganho.gain.exponentialRampToValueAtTime(0.25, inicio + 0.02);
      ganho.gain.exponentialRampToValueAtTime(0.0001, inicio + 0.2);
      osc.connect(ganho).connect(ctx.destination);
      osc.start(inicio);
      osc.stop(inicio + 0.22);
    });
  }

  function atualizarBotao() {
    botaoSom.setAttribute("aria-pressed", String(somLigado));
    botaoSom.textContent = somLigado ? "🔔 Som ligado" : "🔕 Som desligado — toque para ligar";
  }

  botaoSom.addEventListener("click", () => {
    somLigado = !somLigado;
    try { localStorage.setItem(CHAVE_SOM, somLigado ? "on" : "off"); } catch (e) { /* ok */ }
    atualizarBotao();
    if (somLigado) tocarAviso(); // toque de teste (e libera o som neste navegador)
  });
  atualizarBotao();

  // selo do menu lateral + título da aba
  function mostrarPendentes(quantidade) {
    document.title = quantidade > 0 ? `(${quantidade}) ${tituloOriginal}` : tituloOriginal;
    let selo = document.getElementById("badge-pendentes");
    if (quantidade > 0) {
      if (!selo) {
        const link = document.querySelector('.dashboard-nav a[href$="/dashboard/pedidos/"]');
        if (link) {
          selo = document.createElement("span");
          selo.className = "nav-badge";
          selo.id = "badge-pendentes";
          link.append(" ", selo);
        }
      }
      if (selo) selo.textContent = quantidade;
    } else if (selo) {
      selo.remove();
    }
  }

  function avisarNovos(quantidade) {
    tocarAviso();
    if (typeof mostrarAviso === "function") {
      mostrarAviso(quantidade === 1 ? "🔔 Novo pedido!" : `🔔 ${quantidade} novos pedidos!`);
    }
    if (window.htmx) window.htmx.trigger(document.body, "quadro-atualizar");
  }

  async function verificar() {
    try {
      const resposta = await fetch(`${url}?depois=${ultimoId}`, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (!resposta.ok) return;
      const dados = await resposta.json();
      mostrarPendentes(dados.pendentes);
      if (dados.novos > 0) avisarNovos(dados.novos);
      ultimoId = Math.max(ultimoId, dados.ultimo_id);
    } catch (erro) {
      /* sem internet por um instante: tenta no próximo ciclo */
    }
  }

  // aviso vindo do servidor (ex: "esse pedido já mudou de etapa")
  document.body.addEventListener("painel-aviso", (evento) => {
    if (typeof mostrarAviso === "function") mostrarAviso(evento.detail.value);
  });

  setInterval(verificar, INTERVALO_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") verificar();
  });
})();
