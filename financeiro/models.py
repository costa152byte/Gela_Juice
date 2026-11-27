"""Controle da loja: vendas, gastos e fechamento de caixa.

Regras de negócio que guiam o desenho (ver ROADMAP, Etapa 2):

- Venda de balcão/WhatsApp é lançada por VALOR TOTAL (itens por venda ficam
  para a Etapa 4, junto com estoque e ficha técnica).
- Pedido do site que vira "Concluído" gera a Venda sozinho (ver signals.py).
- Gastos têm 4 tipos. **Perda é um indicador**: aparece nos relatórios, mas NÃO
  é subtraída do resultado — o dinheiro dela já saiu na "compra de material".
  Subtrair de novo contaria o mesmo dinheiro duas vezes.
- Perda não movimenta dinheiro do caixa (mercadoria jogada fora não tira
  dinheiro da gaveta); compra/fixa/outra pagas em dinheiro, sim.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from loja.imagens import otimizar_campo_se_novo

VALOR_MINIMO = Decimal("0.01")


def hoje():
    return timezone.localdate()


class FormaPagamento(models.TextChoices):
    DINHEIRO = "dinheiro", "Dinheiro"
    PIX = "pix", "Pix"
    DEBITO = "debito", "Cartão de débito"
    CREDITO = "credito", "Cartão de crédito"
    ONLINE = "online", "Pagamento online (site)"
    A_DEFINIR = "a_definir", "A definir"


class Venda(models.Model):
    class Origem(models.TextChoices):
        BALCAO = "balcao", "Balcão"
        WHATSAPP = "whatsapp", "WhatsApp"
        SITE = "site", "Site"

    data = models.DateField(default=hoje)
    origem = models.CharField(max_length=20, choices=Origem.choices, default=Origem.BALCAO)
    forma_pagamento = models.CharField(
        max_length=20, choices=FormaPagamento.choices, default=FormaPagamento.DINHEIRO
    )
    valor = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(VALOR_MINIMO)])
    observacao = models.CharField("Observação", max_length=200, blank=True)
    pedido = models.OneToOneField(
        "loja.Pedido", null=True, blank=True, on_delete=models.SET_NULL, related_name="venda",
        help_text="Preenchido quando a venda veio de um pedido do site.",
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-criado_em"]
        verbose_name = "Venda"
        verbose_name_plural = "Vendas"
        constraints = [models.CheckConstraint(condition=Q(valor__gt=0), name="venda_valor_positivo")]
        indexes = [models.Index(fields=["data"])]

    def __str__(self):
        return f"Venda {self.data:%d/%m} — R$ {self.valor}"


class Despesa(models.Model):
    class Tipo(models.TextChoices):
        COMPRA = "compra", "Compra de material"
        PERDA = "perda", "Perda"
        FIXA = "fixa", "Despesa fixa"
        OUTRA = "outra", "Outra"

    class Motivo(models.TextChoices):
        VENCIDO = "vencido", "Venceu / estragou"
        QUEBROU = "quebrou", "Quebrou / derramou"
        ERRO = "erro", "Erro de preparo"
        SOBRA = "sobra", "Sobra do dia"
        OUTRO = "outro", "Outro"

    class PagoCom(models.TextChoices):
        DINHEIRO = "dinheiro", "Dinheiro"
        PIX = "pix", "Pix"
        CARTAO = "cartao", "Cartão"
        OUTRO = "outro", "Outro"

    data = models.DateField(default=hoje)
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.COMPRA)
    categoria = models.CharField(
        max_length=60, blank=True, help_text='Ex: "Frutas", "Embalagens", "Gás", "Aluguel".'
    )
    descricao = models.CharField("Descrição", max_length=200)
    valor = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(VALOR_MINIMO)])
    fornecedor = models.CharField(max_length=100, blank=True)
    pago_com = models.CharField("Pago com", max_length=20, choices=PagoCom.choices, default=PagoCom.DINHEIRO)
    motivo = models.CharField(
        "Motivo da perda", max_length=20, choices=Motivo.choices, blank=True,
        help_text="Só para perdas.",
    )
    comprovante = models.ImageField(
        "Foto da nota/comprovante", upload_to="comprovantes/", blank=True, null=True
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-criado_em"]
        verbose_name = "Gasto"
        verbose_name_plural = "Gastos"
        constraints = [models.CheckConstraint(condition=Q(valor__gt=0), name="despesa_valor_positivo")]
        indexes = [models.Index(fields=["data"])]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.data:%d/%m} — R$ {self.valor}"

    def clean(self):
        super().clean()
        if self.tipo == self.Tipo.PERDA and not self.motivo:
            raise ValidationError({"motivo": "Diga o motivo da perda."})

    def save(self, *args, **kwargs):
        if self.tipo != self.Tipo.PERDA:
            self.motivo = ""  # motivo só faz sentido em perda
        otimizar_campo_se_novo(self.comprovante)
        super().save(*args, **kwargs)

    @property
    def sai_do_caixa(self):
        """Perda não tira dinheiro da gaveta; os demais, se pagos em dinheiro, sim."""
        return self.tipo != self.Tipo.PERDA and self.pago_com == self.PagoCom.DINHEIRO


class FechamentoCaixa(models.Model):
    """Fechamento de um dia: troco que havia + o que foi contado no fim.
    O "esperado" é calculado (ver services.conferencia_caixa), nunca digitado."""

    data = models.DateField(unique=True, default=hoje)
    troco_inicial = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)],
        help_text="Dinheiro que já estava na gaveta ao abrir.",
    )
    dinheiro_contado = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)],
        help_text="Quanto você contou na gaveta ao fechar.",
    )
    observacao = models.CharField("Observação", max_length=300, blank=True)
    fechado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data"]
        verbose_name = "Fechamento de caixa"
        verbose_name_plural = "Fechamentos de caixa"

    def __str__(self):
        return f"Fechamento {self.data:%d/%m/%Y}"
