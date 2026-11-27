import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from loja.models import Pedido

from .models import Pagamento
from .services import MercadoPagoService, PagamentoNaoConfigurado


def iniciar_pagamento(request, pedido_id):
    """Cria a preferência de pagamento e redireciona o cliente pro
    checkout do Mercado Pago."""
    pedido = get_object_or_404(Pedido, pk=pedido_id)

    try:
        preference_id, checkout_url = MercadoPagoService.criar_preferencia(pedido)
    except PagamentoNaoConfigurado as exc:
        messages.error(
            request,
            "O pagamento online ainda não foi configurado pela loja. "
            f"({exc}) Use o checkout pelo WhatsApp por enquanto.",
        )
        return redirect("home")

    Pagamento.objects.create(
        pedido=pedido,
        valor=pedido.total,
        preference_id=preference_id,
    )

    return redirect(checkout_url)


def retorno_sucesso(request):
    pedido_id = request.GET.get("pedido")
    return render(request, "pagamentos/pagamento_retorno.html", {"sucesso": True, "pedido_id": pedido_id})


def retorno_erro(request):
    pedido_id = request.GET.get("pedido")
    return render(request, "pagamentos/pagamento_retorno.html", {"sucesso": False, "pedido_id": pedido_id})


@csrf_exempt
@require_POST
def webhook(request):
    """Endpoint chamado pelo Mercado Pago quando o status de um pagamento
    muda. Configurado automaticamente via `notification_url` na criação
    da preferência (ver services.py).
    """
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return _resposta_ok()

    payment_id = payload.get("data", {}).get("id") or request.GET.get("id")
    tipo = payload.get("type") or request.GET.get("topic")

    if tipo != "payment" or not payment_id:
        return _resposta_ok()

    try:
        detalhes = MercadoPagoService.consultar_pagamento(payment_id)
    except PagamentoNaoConfigurado:
        return _resposta_ok()

    pedido_id = str(detalhes.get("external_reference") or "")
    if not pedido_id.isdigit() or len(pedido_id) > 12:  # 12 dígitos cabem em qualquer banco
        return _resposta_ok()  # referência estranha (não é um dos nossos pedidos): ignora

    pagamento = Pagamento.objects.filter(pedido_id=int(pedido_id)).order_by("-criado_em").first()
    if pagamento is None:
        return _resposta_ok()

    novo_status = MercadoPagoService.status_mercadopago_para_pagamento(detalhes.get("status"))
    if novo_status == Pagamento.Status.APROVADO and not _valor_confere(detalhes, pagamento):
        # Aprovado, mas o valor/moeda não bate com o que o pedido custa. Pode ser
        # erro, adulteração do checkout ou pagamento de outra coisa: NÃO confirma
        # sozinho — o dono vê "Valor divergente" no admin e decide.
        novo_status = Pagamento.Status.DIVERGENTE

    pagamento.payment_id = str(payment_id)
    pagamento.status = novo_status
    pagamento.save(update_fields=["payment_id", "status", "atualizado_em"])

    # Só confirma quem ainda está esperando. O Mercado Pago reenvia notificações;
    # uma "aprovado" repetida não pode empurrar para trás um pedido que já está
    # em preparo (ou cancelado pelo dono).
    if novo_status == Pagamento.Status.APROVADO:
        pedido = pagamento.pedido
        if pedido.status == pedido.Status.PENDENTE:
            pedido.status = pedido.Status.CONFIRMADO
            pedido.save(update_fields=["status"])

    return _resposta_ok()


def _valor_confere(detalhes, pagamento):
    """O valor pago (e a moeda) precisam ser exatamente os do pagamento que criamos."""
    try:
        pago = Decimal(str(detalhes.get("transaction_amount"))).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return False  # sem valor para conferir: não dá para confirmar com segurança
    moeda = detalhes.get("currency_id")
    return pago == pagamento.valor and moeda in (None, "BRL")


def _resposta_ok():
    from django.http import JsonResponse

    return JsonResponse({"ok": True})
