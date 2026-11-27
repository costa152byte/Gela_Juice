"""
Integração com o Mercado Pago (Checkout Pro).

Este arquivo é o ÚNICO lugar que fala com a API do Mercado Pago — todo o
resto do app (views, dashboard) chama os métodos daqui. Isso facilita
trocar de provedor de pagamento no futuro (Stripe, PagSeguro, etc.) sem
mexer no resto do código.

COMO ATIVAR DE VERDADE
-----------------------
1. Crie uma conta em https://www.mercadopago.com.br/ (ou use a que a
   Gela Juice já tiver).
2. No painel, vá em "Seu negócio" -> "Configurações" -> "Credenciais" e
   copie o Access Token e a Public Key (use as de TESTE primeiro).
3. Rode `pip install mercadopago` (já está no requirements.txt).
4. Defina as variáveis de ambiente MERCADOPAGO_ACCESS_TOKEN e
   MERCADOPAGO_PUBLIC_KEY (local: arquivo .env; Render: aba
   Environment).
5. Pronto — `criar_preferencia()` abaixo já vai funcionar de verdade,
   sem precisar mudar nenhuma linha de código.

Enquanto as credenciais não estiverem configuradas, os métodos abaixo
levantam `PagamentoNaoConfigurado` em vez de quebrar com um erro
genérico — e a view trata isso mostrando uma mensagem clara.
"""

from decimal import Decimal

from django.conf import settings


class PagamentoNaoConfigurado(Exception):
    """As credenciais do Mercado Pago ainda não foram preenchidas."""


def _get_sdk():
    if not settings.MERCADOPAGO_ACCESS_TOKEN:
        raise PagamentoNaoConfigurado(
            "MERCADOPAGO_ACCESS_TOKEN não configurado. Veja as instruções "
            "no topo de pagamentos/services.py."
        )

    try:
        import mercadopago
    except ImportError as exc:
        raise PagamentoNaoConfigurado(
            "Pacote 'mercadopago' não instalado. Rode: pip install mercadopago"
        ) from exc

    return mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)


class MercadoPagoService:
    """Pequena fachada sobre o SDK oficial do Mercado Pago."""

    @staticmethod
    def criar_preferencia(pedido):
        """Cria uma preferência de checkout para o Pedido e devolve
        (preference_id, checkout_url).
        """
        sdk = _get_sdk()

        itens = [
            {
                "title": item.nome_produto,
                "quantity": item.quantidade,
                "unit_price": float(item.preco_unitario),
                "currency_id": "BRL",
            }
            for item in pedido.itens.all()
        ]

        preference_data = {
            "items": itens,
            "payer": {"name": pedido.nome_cliente},
            "back_urls": {
                "success": f"{settings.SITE_URL}/pagamentos/retorno/sucesso/?pedido={pedido.id}",
                "failure": f"{settings.SITE_URL}/pagamentos/retorno/erro/?pedido={pedido.id}",
                "pending": f"{settings.SITE_URL}/pagamentos/retorno/sucesso/?pedido={pedido.id}",
            },
            "auto_return": "approved",
            "notification_url": f"{settings.SITE_URL}/pagamentos/webhook/",
            "external_reference": str(pedido.id),
        }

        resultado = sdk.preference().create(preference_data)
        preferencia = resultado["response"]

        return preferencia["id"], preferencia["init_point"]

    @staticmethod
    def consultar_pagamento(payment_id):
        """Busca os detalhes de um pagamento direto na API do Mercado
        Pago — usado pelo webhook para confirmar o status antes de
        marcar o pedido como pago (nunca confie só no payload do
        webhook, que pode ser forjado).
        """
        sdk = _get_sdk()
        resultado = sdk.payment().get(payment_id)
        return resultado["response"]

    @staticmethod
    def status_mercadopago_para_pagamento(status_mp):
        """Traduz o status do Mercado Pago para o Status do nosso model."""
        from .models import Pagamento

        mapa = {
            "approved": Pagamento.Status.APROVADO,
            "pending": Pagamento.Status.PENDENTE,
            "in_process": Pagamento.Status.PENDENTE,
            "rejected": Pagamento.Status.REJEITADO,
            "cancelled": Pagamento.Status.CANCELADO,
            "refunded": Pagamento.Status.CANCELADO,
        }
        return mapa.get(status_mp, Pagamento.Status.PENDENTE)
