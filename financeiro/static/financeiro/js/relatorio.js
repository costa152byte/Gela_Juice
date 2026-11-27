/* =================================================================
   RELATÓRIO DO MÊS — gráfico de vendas (barras) e gastos (linha) por dia.
   Chart.js vem do próprio projeto (static/financeiro/vendor), sem CDN.
   Os mesmos números ficam numa tabela ("Ver os números dia a dia"),
   então quem não enxerga o gráfico tem o mesmo conteúdo.
   ================================================================= */
document.addEventListener("DOMContentLoaded", () => {
  const canvas = document.getElementById("grafico-mes");
  const fonte = document.getElementById("serie-diaria");
  if (!canvas || !fonte || typeof Chart === "undefined") return;

  const dados = JSON.parse(fonte.textContent);
  const reais = (n) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const semAnimacao = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  new Chart(canvas, {
    data: {
      labels: dados.map((d) => d.dia),
      datasets: [
        { type: "bar", label: "Vendas", data: dados.map((d) => d.vendas), backgroundColor: "#5FA23D", borderRadius: 4, order: 2 },
        { type: "line", label: "Gastos", data: dados.map((d) => d.gastos), borderColor: "#C2570C", backgroundColor: "#C2570C", tension: 0.25, pointRadius: 2, order: 1 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: semAnimacao ? false : undefined,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "bottom" },
        tooltip: {
          callbacks: {
            title: (itens) => `Dia ${itens[0].label}`,
            label: (contexto) => ` ${contexto.dataset.label}: ${reais(contexto.parsed.y)}`,
          },
        },
      },
      scales: {
        y: { beginAtZero: true, ticks: { callback: (valor) => reais(valor) } },
        x: { title: { display: true, text: "Dia do mês" } },
      },
    },
  });
});
