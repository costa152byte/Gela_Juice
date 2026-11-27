"""Exportação do mês para Excel (.xlsx).

Todos os números vêm de services.py (o mesmo código da tela), então a planilha
nunca diverge do relatório. Totais são gravados como VALORES (não fórmulas):
arquivos gerados na hora não têm resultado calculado guardado, e visualizadores
sem motor de cálculo (pré-visualização do celular, e-mail) mostrariam vazio.
"""

import io

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Despesa, FormaPagamento, Venda
from .services import relatorio_do_mes

FONTE = "Arial"
ROXO = "46104E"
MOEDA = '"R$" #,##0.00'
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


def nome_do_mes(ano, mes):
    return f"{MESES[mes - 1]} de {ano}"


def _cabecalho(ws, titulos, larguras):
    for coluna, (titulo, largura) in enumerate(zip(titulos, larguras), start=1):
        celula = ws.cell(row=1, column=coluna, value=titulo)
        celula.font = Font(name=FONTE, bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", start_color=ROXO)
        celula.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(coluna)].width = largura
    ws.freeze_panes = "A2"


def _escrever(ws, linha, valores, formatos=None):
    for coluna, valor in enumerate(valores, start=1):
        celula = ws.cell(row=linha, column=coluna, value=valor)
        celula.font = Font(name=FONTE)
        # Segurança: o openpyxl transforma texto que começa com "=" em FÓRMULA.
        # Nomes de clientes do site e descrições digitadas são texto livre; sem
        # isto, "=HYPERLINK(...)" viraria uma fórmula executada no Excel de quem
        # abrir a planilha. Marcamos explicitamente como texto.
        if isinstance(valor, str) and valor.startswith(("=", "+", "-", "@")):
            celula.data_type = "s"
        if formatos and formatos.get(coluna):
            celula.number_format = formatos[coluna]


def montar_planilha(ano, mes, hoje=None):
    """Devolve os bytes do .xlsx com as abas Resumo, Vendas e Gastos do mês."""
    r = relatorio_do_mes(ano, mes, hoje=hoje)
    resumo, inicio, fim = r["resumo"], r["inicio"], r["fim"]
    wb = Workbook()

    # ---------------- Resumo ----------------
    ws = wb.active
    ws.title = "Resumo"
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 18
    ws["A1"] = f"Gela Juice — {nome_do_mes(ano, mes)}"
    ws["A1"].font = Font(name=FONTE, bold=True, size=14, color=ROXO)
    ws["A2"] = f"Período: {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}" + ("" if r["mes_completo"] else " (mês em andamento)")
    ws["A2"].font = Font(name=FONTE, italic=True)

    linha = 4

    def secao(titulo):
        nonlocal linha
        ws.cell(row=linha, column=1, value=titulo).font = Font(name=FONTE, bold=True, color="FFFFFF")
        for c in (1, 2, 3):
            ws.cell(row=linha, column=c).fill = PatternFill("solid", start_color=ROXO)
        linha += 1

    def item(rotulo, valor, formato=MOEDA, negrito=False):
        nonlocal linha
        a = ws.cell(row=linha, column=1, value=rotulo)
        b = ws.cell(row=linha, column=2, value=valor)
        a.font = Font(name=FONTE, bold=negrito)
        b.font = Font(name=FONTE, bold=negrito)
        b.number_format = formato
        if isinstance(rotulo, str) and rotulo.startswith(("=", "+", "-", "@")):
            a.data_type = "s"  # categorias são texto digitado: nunca fórmula
        linha += 1

    secao("Resultado do mês")
    item("Vendas", float(resumo["vendas_total"]))
    item("Gastos (compras, fixas e outras)", float(resumo["gastos_total"]))
    item("Resultado (vendas − gastos)", float(resumo["resultado"]), negrito=True)
    item("Perdas (indicador — não entra no resultado)", float(resumo["perdas_total"]))
    if resumo["perdas_percentual"] is not None:
        item("Perdas sobre as compras", float(resumo["perdas_percentual"]) / 100, formato="0.0%")
    item("Ticket médio", float(r["ticket_medio"]) if r["ticket_medio"] is not None else "—")
    linha += 1

    secao("Vendas por forma de pagamento")
    for valor, rotulo in FormaPagamento.choices:
        if resumo["vendas_por_forma"][valor] > 0:
            item(rotulo, float(resumo["vendas_por_forma"][valor]))
    linha += 1

    secao("Gastos por tipo")
    for valor, rotulo in Despesa.Tipo.choices:
        item(rotulo, float(resumo["gastos_por_tipo"][valor]))
    linha += 1

    if r["gastos_por_categoria"]:
        secao("Gastos por categoria")
        for c in r["gastos_por_categoria"]:
            item(c["categoria"], float(c["total"]))
        linha += 1
    if r["perdas_por_motivo"]:
        secao("Perdas por motivo")
        for m in r["perdas_por_motivo"]:
            item(m["motivo"], float(m["total"]))

    # ---------------- Vendas ----------------
    wv = wb.create_sheet("Vendas")
    _cabecalho(wv, ["Data", "Hora", "Valor", "Pagamento", "Origem", "Observação", "Pedido nº"], [12, 8, 14, 22, 12, 40, 10])
    vendas = Venda.objects.filter(data__range=(inicio, fim)).order_by("data", "criado_em")
    linha_v = 2
    for v in vendas:
        _escrever(wv, linha_v, [v.data, timezone.localtime(v.criado_em).strftime("%H:%M"), float(v.valor),
                                v.get_forma_pagamento_display(), v.get_origem_display(), v.observacao, v.pedido_id],
                  {1: "dd/mm/yyyy", 3: MOEDA})
        linha_v += 1
    _escrever(wv, linha_v + 1, ["Total", None, float(resumo["vendas_total"])], {3: MOEDA})
    wv.cell(row=linha_v + 1, column=1).font = Font(name=FONTE, bold=True)
    wv.cell(row=linha_v + 1, column=3).font = Font(name=FONTE, bold=True)
    wv.auto_filter.ref = f"A1:G{max(linha_v - 1, 1)}"

    # ---------------- Gastos ----------------
    wg = wb.create_sheet("Gastos")
    _cabecalho(wg, ["Data", "Tipo", "Categoria", "Descrição", "Valor", "Pago com", "Fornecedor", "Motivo (perdas)"], [12, 20, 18, 36, 14, 12, 20, 20])
    despesas = Despesa.objects.filter(data__range=(inicio, fim)).order_by("data", "criado_em")
    linha_g = 2
    for g in despesas:
        _escrever(wg, linha_g, [g.data, g.get_tipo_display(), g.categoria, g.descricao, float(g.valor),
                                g.get_pago_com_display() if g.tipo != Despesa.Tipo.PERDA else "", g.fornecedor,
                                g.get_motivo_display() if g.motivo else ""],
                  {1: "dd/mm/yyyy", 5: MOEDA})
        linha_g += 1
    total_geral = resumo["gastos_total"] + resumo["perdas_total"]
    _escrever(wg, linha_g + 1, ["Total (inclui perdas)", None, None, None, float(total_geral)], {5: MOEDA})
    wg.cell(row=linha_g + 1, column=1).font = Font(name=FONTE, bold=True)
    wg.cell(row=linha_g + 1, column=5).font = Font(name=FONTE, bold=True)
    wg.auto_filter.ref = f"A1:H{max(linha_g - 1, 1)}"

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
