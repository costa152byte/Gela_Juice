"""Cálculos do controle da loja. Toda a conta fica aqui (e é testada), as
views só chamam estas funções — assim relatório, painel e Excel nunca divergem.
"""

from decimal import Decimal

from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce

from .models import Despesa, FechamentoCaixa, FormaPagamento, Venda

ZERO = Decimal("0.00")
CENTAVO = Decimal("0.01")
_SOMA = Coalesce(Sum("valor"), Value(ZERO), output_field=DecimalField(max_digits=14, decimal_places=2))


def _q(valor):
    """Arredonda para centavos. O SQLite soma em ponto flutuante e devolve
    Decimal('100') ou 0.30000000000000004; o PostgreSQL devolve exato. Quantizar
    aqui deixa o resultado igual em qualquer banco (e sem ruído de float)."""
    return Decimal(valor).quantize(CENTAVO)


def _soma(queryset):
    return _q(queryset.aggregate(total=_SOMA)["total"])


def somar(queryset):
    """Soma dos `valor` de um queryset de Venda/Despesa, em centavos exatos."""
    return _soma(queryset)


def resumo_periodo(inicio, fim):
    """Números de um período (datas inclusivas).

    resultado = vendas − (compras + fixas + outras). **Perdas ficam de fora** do
    resultado (são indicador): o dinheiro delas já está nas compras.
    """
    vendas = Venda.objects.filter(data__range=(inicio, fim))
    despesas = Despesa.objects.filter(data__range=(inicio, fim))

    por_forma = {f: ZERO for f in FormaPagamento.values}
    for linha in vendas.values("forma_pagamento").annotate(total=_SOMA):
        por_forma[linha["forma_pagamento"]] = _q(linha["total"])

    por_tipo = {t: ZERO for t in Despesa.Tipo.values}
    for linha in despesas.values("tipo").annotate(total=_SOMA):
        por_tipo[linha["tipo"]] = _q(linha["total"])

    total_vendas = sum(por_forma.values(), ZERO)
    perdas = por_tipo[Despesa.Tipo.PERDA]
    gastos = sum((v for t, v in por_tipo.items() if t != Despesa.Tipo.PERDA), ZERO)
    compras = por_tipo[Despesa.Tipo.COMPRA]

    return {
        "inicio": inicio,
        "fim": fim,
        "vendas_total": total_vendas,
        "vendas_quantidade": vendas.count(),
        "vendas_por_forma": por_forma,
        "a_definir": por_forma[FormaPagamento.A_DEFINIR],
        "gastos_total": gastos,
        "gastos_por_tipo": por_tipo,
        "perdas_total": perdas,
        # % das compras que foi para o lixo (None se não houve compra)
        "perdas_percentual": (perdas / compras * 100).quantize(Decimal("0.1")) if compras > 0 else None,
        "resultado": total_vendas - gastos,
    }


def conferencia_caixa(data, fechamento=None):
    """Conta do dinheiro vivo do dia.

    esperado = troco inicial + vendas em dinheiro − gastos pagos em dinheiro
    (perdas não contam: mercadoria jogada fora não tira dinheiro da gaveta).
    diferença = contado − esperado (positivo: sobrou; negativo: faltou).
    """
    if fechamento is None:
        fechamento = FechamentoCaixa.objects.filter(data=data).first()

    vendas_dinheiro = _soma(Venda.objects.filter(data=data, forma_pagamento=FormaPagamento.DINHEIRO))
    gastos_dinheiro = _soma(
        Despesa.objects.filter(data=data, pago_com=Despesa.PagoCom.DINHEIRO).exclude(tipo=Despesa.Tipo.PERDA)
    )
    troco = fechamento.troco_inicial if fechamento else ZERO
    esperado = troco + vendas_dinheiro - gastos_dinheiro
    contado = fechamento.dinheiro_contado if fechamento else None

    return {
        "troco_inicial": troco,
        "vendas_dinheiro": vendas_dinheiro,
        "gastos_dinheiro": gastos_dinheiro,
        "esperado": esperado,
        "contado": contado,
        "diferenca": (contado - esperado) if contado is not None else None,
    }


# ======================================================================
# Relatório mensal
# ======================================================================

import calendar  # noqa: E402
import datetime  # noqa: E402

from django.utils import timezone  # noqa: E402


def limites_do_mes(ano, mes):
    """(primeiro dia, último dia) do mês."""
    return datetime.date(ano, mes, 1), datetime.date(ano, mes, calendar.monthrange(ano, mes)[1])


def mes_anterior(ano, mes):
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def mes_seguinte(ano, mes):
    return (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def serie_diaria(inicio, fim):
    """Vendas e gastos (sem perdas) dia a dia, com zero nos dias sem movimento —
    é o que alimenta o gráfico. Uma lista com UM item por dia do período."""
    vendas = {l["data"]: _q(l["total"]) for l in
              Venda.objects.filter(data__range=(inicio, fim)).values("data").annotate(total=_SOMA)}
    gastos = {l["data"]: _q(l["total"]) for l in
              Despesa.objects.filter(data__range=(inicio, fim)).exclude(tipo=Despesa.Tipo.PERDA)
              .values("data").annotate(total=_SOMA)}
    dias = []
    dia = inicio
    while dia <= fim:
        dias.append({"data": dia, "vendas": vendas.get(dia, ZERO), "gastos": gastos.get(dia, ZERO)})
        dia += datetime.timedelta(days=1)
    return dias


def variacao_percentual(atual, anterior):
    """Quanto cresceu (+) ou caiu (−) em %, ou None se não há base de comparação."""
    if anterior is None or anterior == 0:
        return None
    return ((atual - anterior) / abs(anterior) * 100).quantize(Decimal("0.1"))


def relatorio_do_mes(ano, mes, hoje=None):
    """Tudo que a tela de relatório e o Excel mostram, calculado num lugar só.

    Mês corrente: o período vai até hoje, e a comparação é com o MESMO trecho
    do mês passado (dias 1..hoje) — comparar 12 dias com um mês inteiro
    deixaria o mês atual sempre "pior" sem ser verdade.
    """
    hoje = hoje or timezone.localdate()
    primeiro, ultimo = limites_do_mes(ano, mes)
    fim = min(ultimo, hoje)
    resumo = resumo_periodo(primeiro, fim)
    dias_no_periodo = (fim - primeiro).days + 1

    ano_ant, mes_ant = mes_anterior(ano, mes)
    ant_primeiro, ant_ultimo = limites_do_mes(ano_ant, mes_ant)
    ant_fim = min(ant_ultimo, ant_primeiro + datetime.timedelta(days=dias_no_periodo - 1))
    anterior = resumo_periodo(ant_primeiro, ant_fim)

    vendas = Venda.objects.filter(data__range=(primeiro, fim))
    despesas = Despesa.objects.filter(data__range=(primeiro, fim))

    por_categoria = [
        {"categoria": l["categoria"] or "Sem categoria", "total": _q(l["total"])}
        for l in despesas.exclude(tipo=Despesa.Tipo.PERDA).values("categoria").annotate(total=_SOMA).order_by("-total")
    ]
    por_motivo = [
        {"motivo": dict(Despesa.Motivo.choices).get(l["motivo"], l["motivo"] or "Sem motivo"), "total": _q(l["total"])}
        for l in despesas.filter(tipo=Despesa.Tipo.PERDA).values("motivo").annotate(total=_SOMA).order_by("-total")
    ]
    por_origem = [
        {"origem": dict(Venda.Origem.choices)[l["origem"]], "total": _q(l["total"])}
        for l in vendas.values("origem").annotate(total=_SOMA).order_by("-total")
    ]

    serie = serie_diaria(primeiro, fim)
    dias_com_venda = [d for d in serie if d["vendas"] > 0]
    melhor_dia = max(dias_com_venda, key=lambda d: d["vendas"]) if dias_com_venda else None
    qtd = resumo["vendas_quantidade"]

    return {
        "ano": ano, "mes": mes, "inicio": primeiro, "fim": fim, "mes_completo": fim == ultimo,
        "resumo": resumo,
        "comparacao": {
            "inicio": ant_primeiro, "fim": ant_fim, "resumo": anterior,
            "vendas_pct": variacao_percentual(resumo["vendas_total"], anterior["vendas_total"]),
            "resultado_pct": variacao_percentual(resumo["resultado"], anterior["resultado"]),
            "gastos_pct": variacao_percentual(resumo["gastos_total"], anterior["gastos_total"]),
        },
        "serie": serie,
        "gastos_por_categoria": por_categoria,
        "perdas_por_motivo": por_motivo,
        "vendas_por_origem": por_origem,
        "ticket_medio": _q(resumo["vendas_total"] / qtd) if qtd else None,
        "dias_com_venda": len(dias_com_venda),
        "media_por_dia_com_venda": _q(resumo["vendas_total"] / len(dias_com_venda)) if dias_com_venda else None,
        "melhor_dia": melhor_dia,
    }
