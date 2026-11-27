"""Ligação automática: pedido do site concluído -> venda registrada.

Fica em signal (e não só no botão "Concluir" do painel) para valer também
quando o status é mudado por outro caminho, como o admin do Django.
"""

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from loja.models import Pedido

from .models import FormaPagamento, Venda


@receiver(post_save, sender=Pedido)
def sincronizar_venda_do_pedido(sender, instance, **kwargs):
    if instance.status == Pedido.Status.CONCLUIDO:
        if instance.total <= 0:
            return  # pedido vazio não vira venda (valor precisa ser > 0)
        pago_online = instance.pagamentos.filter(status="aprovado").exists()
        Venda.objects.get_or_create(
            pedido=instance,
            defaults={
                "data": timezone.localdate(),
                "origem": Venda.Origem.SITE,
                "valor": instance.total,
                "forma_pagamento": FormaPagamento.ONLINE if pago_online else FormaPagamento.A_DEFINIR,
                "observacao": f"Pedido #{instance.pk} — {instance.nome_cliente}"[:200],
            },
        )
    else:
        # deixou de estar concluído (ex: corrigido no admin): a venda some junto
        Venda.objects.filter(pedido=instance).delete()
