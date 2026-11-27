from django.db import models

from loja.models import Pedido


class Pagamento(models.Model):
    """Registro de uma tentativa/confirmação de pagamento online de um
    Pedido. Guardado separado do Pedido porque um pedido pode ter mais
    de uma tentativa de pagamento (ex: Pix expirou, cliente tentou de novo).
    """

    class Status(models.TextChoices):
        PENDENTE = "pendente", "Pendente"
        APROVADO = "aprovado", "Aprovado"
        REJEITADO = "rejeitado", "Rejeitado"
        CANCELADO = "cancelado", "Cancelado"
        DIVERGENTE = "divergente", "Valor divergente"  # aprovado no MP, mas o valor não bate com o pedido

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="pagamentos")
    provedor = models.CharField(max_length=30, default="mercadopago")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDENTE)
    valor = models.DecimalField(max_digits=8, decimal_places=2)
    preference_id = models.CharField(
        max_length=100, blank=True, help_text="ID da preferência de checkout no Mercado Pago."
    )
    payment_id = models.CharField(
        max_length=100, blank=True, help_text="ID do pagamento no Mercado Pago, preenchido após a confirmação."
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Pagamento"
        verbose_name_plural = "Pagamentos"
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Pagamento #{self.pk} — Pedido #{self.pedido_id} — {self.get_status_display()}"
