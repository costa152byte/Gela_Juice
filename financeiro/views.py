"""Telas do controle da loja (/dashboard/financeiro/). Todas exigem administrador.

As contas ficam em services.py; aqui só se lê/valida o que o usuário mandou e
se escolhe o que mostrar. Tudo funciona sem JavaScript (formulários normais).
"""

import datetime
import re
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from painel.decorators import staff_required

from .exportacao import montar_planilha, nome_do_mes
from .forms import DespesaForm, FechamentoForm, VendaForm
from .models import Despesa, FechamentoCaixa, FormaPagamento, Venda
from .services import (
    conferencia_caixa, limites_do_mes, mes_anterior, mes_seguinte, relatorio_do_mes, resumo_periodo, somar,
)

CATEGORIAS_PADRAO = ["Frutas", "Polpas e açaí", "Embalagens", "Salgados (insumos)", "Gás", "Limpeza", "Aluguel", "Luz", "Internet"]


def _dia_da_requisicao(request):
    """Data escolhida (?data=AAAA-MM-DD). Inválida ou futura vira hoje."""
    hoje = timezone.localdate()
    try:
        dia = datetime.date.fromisoformat(request.GET.get("data", ""))
    except ValueError:
        return hoje
    return min(dia, hoje)


def _url_caixa(dia):
    return f"{reverse('fin_caixa')}?data={dia:%Y-%m-%d}"


def _categorias_sugeridas():
    usadas = (
        Despesa.objects.exclude(categoria="").order_by("categoria").values_list("categoria", flat=True).distinct()
    )
    return sorted(set(CATEGORIAS_PADRAO) | set(usadas))


# ======================================================================
# Caixa do dia
# ======================================================================

@staff_required
def caixa(request):
    dia = _dia_da_requisicao(request)
    hoje = timezone.localdate()
    resumo = resumo_periodo(dia, dia)
    return render(request, "financeiro/caixa.html", {
        "dia": dia,
        "eh_hoje": dia == hoje,
        "anterior": dia - datetime.timedelta(days=1),
        "proximo": dia + datetime.timedelta(days=1) if dia < hoje else None,
        "resumo": resumo,
        # só as formas que tiveram venda no dia, com o nome em português
        "por_forma": [(rotulo, resumo["vendas_por_forma"][valor])
                      for valor, rotulo in FormaPagamento.choices if resumo["vendas_por_forma"][valor] > 0],
        "conferencia": conferencia_caixa(dia),
        "vendas": Venda.objects.filter(data=dia).select_related("pedido").order_by("-criado_em"),
        "despesas": Despesa.objects.filter(data=dia).order_by("-criado_em"),
        "venda_form": VendaForm(initial={"data": dia}),
        "despesa_form": DespesaForm(initial={"data": dia}),
        "categorias": _categorias_sugeridas(),
        "abas": "caixa",
    })


# ======================================================================
# Vendas
# ======================================================================

@staff_required
def venda_form(request, pk=None):
    venda = get_object_or_404(Venda, pk=pk) if pk else None
    if request.method == "POST":
        form = VendaForm(request.POST, instance=venda)
        if form.is_valid():
            salva = form.save(commit=False)
            if salva.criado_por_id is None:
                salva.criado_por = request.user
            salva.save()
            messages.success(request, f"Venda de R$ {salva.valor:.2f} salva.".replace(".", ","))
            return redirect(_url_caixa(salva.data))
        messages.error(request, "Confira os campos destacados em vermelho.")
    else:
        inicial = {}
        if not venda:
            inicial["data"] = _dia_da_requisicao(request)
        form = VendaForm(instance=venda, initial=inicial)
    return render(request, "financeiro/venda_form.html", {"form": form, "venda": venda, "abas": "caixa"})


@staff_required
def venda_excluir(request, pk):
    venda = get_object_or_404(Venda, pk=pk)
    if venda.pedido_id:
        messages.error(
            request,
            f"Esta venda veio do pedido #{venda.pedido_id}. Para removê-la, cancele o pedido no painel.",
        )
        return redirect(_url_caixa(venda.data))
    if request.method == "POST":
        dia = venda.data
        venda.delete()
        messages.success(request, "Venda excluída.")
        return redirect(_url_caixa(dia))
    return render(request, "painel/confirmar_exclusao.html", {
        "titulo": f"Excluir a venda de R$ {venda.valor}?",
        "aviso": "Use isto só para corrigir um lançamento errado.",
        "voltar_url": "fin_caixa",
    })


# ======================================================================
# Gastos
# ======================================================================

@staff_required
def despesa_form(request, pk=None):
    despesa = get_object_or_404(Despesa, pk=pk) if pk else None
    if request.method == "POST":
        form = DespesaForm(request.POST, request.FILES, instance=despesa)
        if form.is_valid():
            salva = form.save(commit=False)
            if salva.criado_por_id is None:
                salva.criado_por = request.user
            salva.save()
            messages.success(request, "Gasto salvo.")
            return redirect(_url_caixa(salva.data))
        messages.error(request, "Confira os campos destacados em vermelho.")
    else:
        inicial = {}
        if not despesa:
            inicial["data"] = _dia_da_requisicao(request)
        form = DespesaForm(instance=despesa, initial=inicial)
    return render(request, "financeiro/despesa_form.html", {
        "form": form, "despesa": despesa, "categorias": _categorias_sugeridas(), "abas": "caixa",
    })


@staff_required
def despesa_excluir(request, pk):
    despesa = get_object_or_404(Despesa, pk=pk)
    if request.method == "POST":
        dia = despesa.data
        despesa.delete()
        messages.success(request, "Gasto excluído.")
        return redirect(_url_caixa(dia))
    return render(request, "painel/confirmar_exclusao.html", {
        "titulo": f"Excluir o gasto “{despesa.descricao}”?",
        "aviso": "Use isto só para corrigir um lançamento errado.",
        "voltar_url": "fin_caixa",
    })


# ======================================================================
# Fechamento de caixa
# ======================================================================

@staff_required
def fechamento(request):
    dia = _dia_da_requisicao(request)
    existente = FechamentoCaixa.objects.filter(data=dia).first()
    instancia = existente or FechamentoCaixa(data=dia)

    if request.method == "POST":
        form = FechamentoForm(request.POST, instance=instancia)
        if form.is_valid():
            salvo = form.save(commit=False)
            salvo.data = dia
            salvo.fechado_por = request.user
            salvo.save()
            messages.success(request, f"Caixa de {dia:%d/%m/%Y} salvo.")
            return redirect(f"{reverse('fin_fechamento')}?data={dia:%Y-%m-%d}")
        messages.error(request, "Confira os campos destacados em vermelho.")
    else:
        form = FechamentoForm(instance=instancia)

    conferencia = conferencia_caixa(dia)
    return render(request, "financeiro/fechamento.html", {
        "form": form, "dia": dia, "existente": existente, "conferencia": conferencia,
        "resumo": resumo_periodo(dia, dia), "abas": "fechamento",
    })


# ======================================================================
# Relatório mensal, listas por mês e exportação
# ======================================================================

POR_PAGINA = 50


def _mes_da_requisicao(request):
    """(ano, mês) de ?mes=AAAA-MM. Inválido, anterior a 2000 ou futuro vira o mês atual."""
    hoje = timezone.localdate()
    atual = (hoje.year, hoje.month)
    texto = request.GET.get("mes", "")
    if not re.fullmatch(r"\d{4}-\d{2}", texto):
        return atual
    ano, mes = int(texto[:4]), int(texto[5:])
    if not (1 <= mes <= 12) or ano < 2000 or (ano, mes) > atual:
        return atual
    return ano, mes


def _valor_mes(ano, mes):
    return f"{ano}-{mes:02d}"


def _contexto_de_mes(request):
    """Tudo que o seletor de mês (anterior / escolher / próximo) precisa."""
    hoje = timezone.localdate()
    ano, mes = _mes_da_requisicao(request)
    atual = (hoje.year, hoje.month)
    meses, (a, m) = [], atual
    for _ in range(36):
        meses.append((_valor_mes(a, m), nome_do_mes(a, m)))
        a, m = mes_anterior(a, m)
    if _valor_mes(ano, mes) not in dict(meses):
        meses.append((_valor_mes(ano, mes), nome_do_mes(ano, mes)))
    ant, prox = mes_anterior(ano, mes), (mes_seguinte(ano, mes) if (ano, mes) < atual else None)
    return {
        "ano": ano, "mes": mes, "mes_valor": _valor_mes(ano, mes), "mes_nome": nome_do_mes(ano, mes),
        "meses": meses,
        "mes_anterior_valor": _valor_mes(*ant),
        "mes_proximo_valor": _valor_mes(*prox) if prox else None,
    }


def _com_percentual(pares):
    """[(rótulo, Decimal)] -> [{rotulo, valor, pct}] só com valores > 0 (para as barras)."""
    total = sum((valor for _, valor in pares), Decimal("0"))
    return [
        {"rotulo": rotulo, "valor": valor, "pct": (valor / total * 100).quantize(Decimal("0.1")) if total else 0}
        for rotulo, valor in pares if valor > 0
    ]


@staff_required
def relatorio(request):
    cm = _contexto_de_mes(request)
    r = relatorio_do_mes(cm["ano"], cm["mes"])
    resumo = r["resumo"]
    return render(request, "financeiro/relatorio.html", {
        **cm, "r": r, "resumo": resumo, "comparacao": r["comparacao"], "abas": "relatorio",
        "serie_json": [
            {"dia": x["data"].day, "data": x["data"].isoformat(), "vendas": float(x["vendas"]), "gastos": float(x["gastos"])}
            for x in r["serie"]
        ],
        "por_forma": _com_percentual([(rotulo, resumo["vendas_por_forma"][valor]) for valor, rotulo in FormaPagamento.choices]),
        "por_origem": _com_percentual([(o["origem"], o["total"]) for o in r["vendas_por_origem"]]),
        "por_tipo": _com_percentual([(rotulo, resumo["gastos_por_tipo"][valor])
                                     for valor, rotulo in Despesa.Tipo.choices if valor != Despesa.Tipo.PERDA]),
        "por_categoria": _com_percentual([(c["categoria"], c["total"]) for c in r["gastos_por_categoria"]]),
        "por_motivo": _com_percentual([(m["motivo"], m["total"]) for m in r["perdas_por_motivo"]]),
    })


def _lista(request, modelo, campos_busca, filtros_choice, template, aba):
    cm = _contexto_de_mes(request)
    primeiro, ultimo = limites_do_mes(cm["ano"], cm["mes"])
    queryset = modelo.objects.filter(data__range=(primeiro, ultimo))

    aplicados = {}
    for campo, valores_validos in filtros_choice.items():
        escolhido = request.GET.get(campo, "")
        if escolhido in valores_validos:  # valor desconhecido é ignorado, não dá erro
            queryset = queryset.filter(**{campo: escolhido})
            aplicados[campo] = escolhido
    busca = request.GET.get("q", "").strip()[:60]
    if busca:
        condicao = Q()
        for campo in campos_busca:
            condicao |= Q(**{f"{campo}__icontains": busca})
        queryset = queryset.filter(condicao)
        aplicados["q"] = busca

    queryset = queryset.order_by("-data", "-criado_em", "-pk")
    # Atenção ao nome: "pagina" já é usado pelo layout do painel (rota atual).
    # Chamar a página de resultados de "registros" evita a colisão.
    registros = Paginator(queryset, POR_PAGINA).get_page(request.GET.get("pagina"))

    return render(request, template, {
        **cm, "abas": aba, "registros": registros, "total": somar(queryset), "quantidade": registros.paginator.count,
        "filtros": aplicados,
        # parâmetros a manter ao trocar de mês/página (tudo menos mes e pagina)
        "query_base": urlencode(aplicados),
    })


@staff_required
def vendas_lista(request):
    return _lista(request, Venda, ["observacao"],
                  {"forma_pagamento": FormaPagamento.values, "origem": Venda.Origem.values},
                  "financeiro/lista_vendas.html", "vendas")


@staff_required
def despesas_lista(request):
    return _lista(request, Despesa, ["descricao", "categoria", "fornecedor"],
                  {"tipo": Despesa.Tipo.values},
                  "financeiro/lista_gastos.html", "gastos")


@staff_required
def exportar(request):
    ano, mes = _mes_da_requisicao(request)
    resposta = HttpResponse(
        montar_planilha(ano, mes),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resposta["Content-Disposition"] = f'attachment; filename="gela-juice-{ano}-{mes:02d}.xlsx"'
    return resposta
