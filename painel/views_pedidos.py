"""Telas de pedidos do painel: quadro por etapa, ações, comanda e aviso de novos."""

import json

from django.contrib import messages
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from loja.models import ConfiguracaoLoja, Pedido

from .decorators import staff_required
from .pedidos import ACOES, STATUS_ABERTOS, colunas_do_quadro

S = Pedido.Status


def _htmx(request):
    return request.headers.get("HX-Request") == "true"


def _responder(request, aviso=None):
    """HTMX: devolve o quadro inteiro já atualizado (e um aviso para o toast).
    Sem JavaScript: volta para a página do quadro com a mensagem."""
    if _htmx(request):
        resposta = render(request, "painel/pedidos/_colunas.html", {"colunas": colunas_do_quadro(request)})
        if aviso:
            # ensure_ascii (padrão) mantém o cabeçalho HTTP só com caracteres seguros
            resposta["HX-Trigger"] = json.dumps({"painel-aviso": aviso})
        return resposta
    if aviso:
        messages.info(request, aviso)
    return redirect("painel_pedidos")


@staff_required
def quadro_pagina(request):
    return render(request, "painel/pedidos/quadro.html", {
        "colunas": colunas_do_quadro(request),
        # o aviso de "novo pedido" só dispara para o que chegar DEPOIS deste id
        "ultimo_id": Pedido.objects.aggregate(m=Max("id"))["m"] or 0,
    })


@staff_required
@require_GET
def quadro_parcial(request):
    return render(request, "painel/pedidos/_colunas.html", {"colunas": colunas_do_quadro(request)})


@staff_required
@require_POST
def pedido_avancar(request, pk):
    """Passa o pedido para a PRÓXIMA etapa — mas só se ele ainda estiver na etapa
    que a pessoa estava vendo (campo `de`). Se outra pessoa já mexeu, não pula
    uma etapa por engano: avisa e mostra o quadro atualizado."""
    de = request.POST.get("de", "")
    with transaction.atomic():
        pedido = get_object_or_404(Pedido.objects.select_for_update(), pk=pk)
        if pedido.status != de or pedido.status not in ACOES:
            return _responder(request, f"O pedido #{pedido.pk} já mudou de etapa. Atualizei o quadro.")
        pedido.status = ACOES[pedido.status][1]
        pedido.save(update_fields=["status"])
    return _responder(request)


@staff_required
@require_POST
def pedido_cancelar(request, pk):
    de = request.POST.get("de", "")
    with transaction.atomic():
        pedido = get_object_or_404(Pedido.objects.select_for_update(), pk=pk)
        if pedido.status != de or pedido.status not in STATUS_ABERTOS:
            return _responder(request, f"O pedido #{pedido.pk} já mudou de etapa. Atualizei o quadro.")
        pedido.status = S.CANCELADO
        pedido.save(update_fields=["status"])
    return _responder(request, f"Pedido #{pedido.pk} cancelado.")


@staff_required
@require_GET
def comanda(request, pk):
    pedido = get_object_or_404(Pedido.objects.prefetch_related("itens", "pagamentos"), pk=pk)
    return render(request, "painel/pedidos/comanda.html", {
        "pedido": pedido,
        "itens": list(pedido.itens.all()),
        "pago_online": any(p.status == "aprovado" for p in pedido.pagamentos.all()),
        "loja": ConfiguracaoLoja.obter(),
        "imprimir": request.GET.get("imprimir") == "1",
    })


@staff_required
@require_GET
def novos(request):
    """Consultado de tempos em tempos pela tela do quadro: chegou pedido novo?"""
    ultimo = Pedido.objects.aggregate(m=Max("id"))["m"] or 0
    try:
        depois = int(request.GET.get("depois", ""))
    except ValueError:
        depois = ultimo  # parâmetro ruim: não dispara alarme falso
    return JsonResponse({
        "ultimo_id": ultimo,
        "novos": Pedido.objects.filter(id__gt=depois).count() if depois >= 0 else 0,
        "pendentes": Pedido.objects.filter(status=S.PENDENTE).count(),
    })
