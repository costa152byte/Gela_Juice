import secrets
import string
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from .imagens import otimizar_campo_se_novo


class Produto(models.Model):
    """Produto do cardápio (açaí, suco ou salgado).

    Equivalente ao antigo `Servico` do projeto de referência, adaptado
    para o catálogo da Gela Juice.
    """

    class Categoria(models.TextChoices):
        ACAI = "acai", "Açaí"
        SUCOS = "sucos", "Sucos Naturais"
        SALGADOS = "salgados", "Salgados"

    nome = models.CharField(max_length=100)
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    descricao = models.CharField(
        max_length=200,
        help_text="Frase curta, aparece embaixo do nome no card.",
    )
    descricao_longa = models.TextField(
        "Descrição detalhada",
        blank=True,
        help_text=(
            "Aparece na janela que abre ao clicar no card do produto. "
            "Se ficar em branco, o site usa a descrição curta."
        ),
    )
    preco = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    imagem = models.ImageField(
        "Foto principal",
        upload_to="produtos/",
        blank=True,
        null=True,
        help_text=(
            "Se deixar em branco, o site mostra um emoji da categoria "
            "no lugar da foto."
        ),
    )
    destaque = models.BooleanField(
        "Em destaque",
        default=False,
        help_text='Aparece em "Os queridinhos da Gela" (máx. 4 exibidos).',
    )
    acompanhamento = models.BooleanField(
        "É acompanhamento",
        default=False,
        help_text='Aparece em "Para acompanhar" (salgados, em geral).',
    )
    ativo = models.BooleanField(
        default=True,
        help_text="Desmarque para tirar o produto do site sem apagá-lo.",
    )
    disponivel = models.BooleanField(
        "Disponível hoje",
        default=True,
        help_text=(
            "Desmarque quando acabar: o produto continua aparecendo no site, "
            'marcado como "Esgotado", e não pode ser adicionado ao pedido.'
        ),
    )
    ordem = models.PositiveIntegerField(
        default=0,
        help_text="Produtos com número menor aparecem primeiro dentro da categoria.",
    )

    class Meta:
        ordering = ["categoria", "ordem", "nome"]
        verbose_name = "Produto"
        verbose_name_plural = "Produtos"

    def __str__(self):
        return f"{self.nome} — R$ {self.preco}"

    def save(self, *args, **kwargs):
        otimizar_campo_se_novo(self.imagem)
        super().save(*args, **kwargs)

    @property
    def descricao_para_modal(self):
        return self.descricao_longa.strip() or self.descricao

    def todas_as_imagens(self):
        """Foto principal + fotos extras da galeria, na ordem certa.

        Devolve uma lista de dicts {"src": url, "alt": texto}. Usa
        `imagens_extras.all()`, então vale a pena fazer prefetch_related
        quando for chamado para vários produtos de uma vez.
        """
        imagens = []
        if self.imagem:
            imagens.append({"src": self.imagem.url, "alt": self.nome})
        for extra in self.imagens_extras.all():
            imagens.append({"src": extra.imagem.url, "alt": extra.legenda or self.nome})
        return imagens

    @property
    def emoji_categoria(self):
        return {
            self.Categoria.ACAI: "🥣",
            self.Categoria.SUCOS: "🥤",
            self.Categoria.SALGADOS: "🥐",
        }.get(self.categoria, "🥤")


class ImagemProduto(models.Model):
    """Foto extra de um produto (galeria que abre ao clicar no card)."""

    produto = models.ForeignKey(
        Produto, on_delete=models.CASCADE, related_name="imagens_extras"
    )
    imagem = models.ImageField(upload_to="produtos/galeria/")
    legenda = models.CharField(
        max_length=120,
        blank=True,
        help_text="Opcional. Descreve a foto (também ajuda leitores de tela).",
    )
    ordem = models.PositiveIntegerField(
        default=0, help_text="Menor número aparece primeiro."
    )

    class Meta:
        ordering = ["ordem", "id"]
        verbose_name = "Foto extra"
        verbose_name_plural = "Fotos extras"

    def __str__(self):
        return f"Foto extra de {self.produto.nome}"

    def save(self, *args, **kwargs):
        otimizar_campo_se_novo(self.imagem)
        super().save(*args, **kwargs)


class Combo(models.Model):
    """Combinação com preço fechado (ex: Suco natural + Salgado).

    Antes os combos ficavam escritos direto no HTML; agora são cadastrados
    no painel. `composicao` é texto livre porque os combos da Gela são
    genéricos ("1 suco natural + 1 salgado"), não produtos específicos.
    """

    nome = models.CharField(max_length=100)
    composicao = models.CharField(
        max_length=200,
        help_text='O que vem no combo. Ex: "1 Açaí 300ml + 1 salgado".',
    )
    descricao = models.CharField(max_length=200, blank=True)
    preco = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    ativo = models.BooleanField(
        default=True, help_text="Desmarque para tirar o combo do site sem apagá-lo."
    )
    disponivel = models.BooleanField(
        "Disponível hoje",
        default=True,
        help_text='Desmarque quando não der para fazer: aparece como "Esgotado".',
    )
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordem", "nome"]
        verbose_name = "Combo"
        verbose_name_plural = "Combos"

    def __str__(self):
        return f"{self.nome} — R$ {self.preco}"


class ConfiguracaoLoja(models.Model):
    """Dados gerais da loja — pensado como singleton (uma linha só).

    Equivalente ao antigo `STORE_CONFIG` do main.js: em vez de editar o
    JavaScript, esses dados agora são editados direto no Django admin.
    """

    nome_loja = models.CharField(max_length=100, default="Gela Juice")
    whatsapp_numero = models.CharField(
        max_length=20,
        help_text="Formato internacional, só dígitos. Ex: 5561999998888",
    )
    endereco = models.CharField(max_length=200, blank=True)
    cidade = models.CharField(max_length=100, default="Brasília - DF")
    maps_url = models.URLField("Link do Google Maps", blank=True)
    instagram_url = models.URLField(blank=True)
    horario_seg_sex = models.CharField(
        "Horário (segunda a sexta)", max_length=50, blank=True
    )
    horario_sabado = models.CharField(
        "Horário (sábado)", max_length=50, blank=True
    )
    horario_domingo = models.CharField(
        "Horário (domingo)", max_length=50, blank=True
    )

    class Meta:
        verbose_name = "Configuração da loja"
        verbose_name_plural = "Configuração da loja"

    def __str__(self):
        return self.nome_loja

    def save(self, *args, **kwargs):
        # Garante que só existe uma linha (padrão singleton simples).
        # force_insert é descartado: se a linha 1 já existe, atualizamos
        # ela em vez de estourar IntegrityError.
        self.pk = 1
        kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # a configuração da loja não pode ser apagada pelo admin

    @classmethod
    def obter(cls):
        config, _ = cls.objects.get_or_create(pk=1)
        return config


ALFABETO_CODIGO = string.ascii_lowercase + string.digits
TAMANHO_CODIGO = 12


def gerar_codigo():
    """Código aleatório do pedido (12 letras minúsculas/dígitos, ~62 bits).
    É o "segredo" do link público de acompanhamento: o número do pedido é
    sequencial e fácil de adivinhar, o código não."""
    return "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(TAMANHO_CODIGO))


class Pedido(models.Model):
    """Pedido feito no site.

    Equivalente ao antigo `Agendamento`, mas em vez de um serviço com
    data/hora marcada, um pedido tem vários itens (ver `ItemPedido`) e é
    fechado na hora — sem agendamento.
    """

    class Status(models.TextChoices):
        PENDENTE = "pendente", "Pendente"
        CONFIRMADO = "confirmado", "Confirmado"
        PREPARANDO = "preparando", "Preparando"
        CONCLUIDO = "concluido", "Concluído"
        CANCELADO = "cancelado", "Cancelado"

    class FormaEntrega(models.TextChoices):
        RETIRADA = "retirada", "Retirada no local"
        ENTREGA = "entrega", "Entrega"

    codigo = models.CharField(
        max_length=16, unique=True, editable=False,
        help_text="Segredo do link de acompanhamento do cliente (/pedido/<codigo>/).",
    )
    nome_cliente = models.CharField(max_length=100)
    telefone_cliente = models.CharField(
        "WhatsApp do cliente", max_length=20, blank=True, help_text="Só dígitos, com DDD (ex: 61998765432)."
    )
    forma_entrega = models.CharField(
        max_length=20, choices=FormaEntrega.choices, default=FormaEntrega.RETIRADA
    )
    endereco_entrega = models.CharField("Endereço de entrega", max_length=200, blank=True)
    observacoes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDENTE
    )
    total = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Pedido"
        verbose_name_plural = "Pedidos"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # guarda o status que veio do banco, para notar quando ele muda
        self._status_original = self.status if self.pk else None

    def __str__(self):
        return f"Pedido #{self.pk} — {self.nome_cliente} — R$ {self.total}"

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = gerar_codigo()
        novo = self._state.adding
        super().save(*args, **kwargs)
        # Cada mudança de status vira uma linha do histórico (usada na linha do
        # tempo do cliente e no "há quanto tempo" do painel). Salvar de novo sem
        # mudar o status — ou só o total — não cria evento.
        if novo or self.status != self._status_original:
            HistoricoStatus.objects.create(pedido=self, status=self.status)
        self._status_original = self.status

    def recalcular_total(self):
        total = sum(
            (item.preco_unitario * item.quantidade for item in self.itens.all()),
            Decimal("0.00"),
        )
        self.total = total
        self.save(update_fields=["total"])
        return total

    def get_status_cor(self):
        cores = {
            self.Status.PENDENTE: "#FE9E13",
            self.Status.CONFIRMADO: "#0E9CB0",
            self.Status.PREPARANDO: "#6B2A66",
            self.Status.CONCLUIDO: "#5FA23D",
            self.Status.CANCELADO: "#C0392B",
        }
        return cores.get(self.status, "#888")


class HistoricoStatus(models.Model):
    """Um momento da vida do pedido: "ficou Confirmado às 14:32"."""

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="historico")
    status = models.CharField(max_length=20, choices=Pedido.Status.choices)
    em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["em", "id"]
        verbose_name = "Histórico de status"
        verbose_name_plural = "Histórico de status"

    def __str__(self):
        return f"Pedido #{self.pedido_id}: {self.get_status_display()} em {self.em:%d/%m %H:%M}"


class ItemPedido(models.Model):
    """Um produto (+ quantidade) dentro de um pedido."""

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="itens")
    produto = models.ForeignKey(
        Produto, on_delete=models.SET_NULL, null=True, related_name="itens_pedido"
    )
    combo = models.ForeignKey(
        Combo, on_delete=models.SET_NULL, null=True, blank=True, related_name="itens_pedido"
    )
    nome_produto = models.CharField(
        max_length=100,
        help_text="Nome do produto OU do combo, guardado à parte para preservar o pedido mesmo se ele mudar ou for removido depois.",
    )
    preco_unitario = models.DecimalField(max_digits=8, decimal_places=2)
    quantidade = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "Item do pedido"
        verbose_name_plural = "Itens do pedido"

    def __str__(self):
        return f"{self.quantidade}x {self.nome_produto}"

    @property
    def subtotal(self):
        return self.preco_unitario * self.quantidade
