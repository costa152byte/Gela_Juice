from django.contrib import admin
from django.utils.html import format_html

from .models import Combo, ConfiguracaoLoja, HistoricoStatus, ImagemProduto, ItemPedido, Pedido, Produto


class ImagemProdutoInline(admin.TabularInline):
    model = ImagemProduto
    extra = 1
    fields = ["imagem", "legenda", "ordem"]


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    inlines = [ImagemProdutoInline]
    list_display = ["miniatura", "nome", "categoria", "preco", "destaque", "disponivel", "ativo", "ordem"]
    list_display_links = ["miniatura", "nome"]
    list_editable = ["preco", "destaque", "disponivel", "ativo", "ordem"]
    list_filter = ["categoria", "ativo", "disponivel", "destaque", "acompanhamento"]
    search_fields = ["nome", "descricao"]
    ordering = ["categoria", "ordem", "nome"]

    def miniatura(self, obj):
        if obj.imagem:
            return format_html(
                '<img src="{}" style="width:48px;height:48px;object-fit:cover;border-radius:8px;">',
                obj.imagem.url,
            )
        return format_html(
            '<span style="font-size:28px;">{}</span>', obj.emoji_categoria
        )

    miniatura.short_description = "Foto"


class ItemPedidoInline(admin.TabularInline):
    model = ItemPedido
    extra = 0
    readonly_fields = ["produto", "nome_produto", "preco_unitario", "quantidade", "subtotal"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class HistoricoStatusInline(admin.TabularInline):
    model = HistoricoStatus
    extra = 0
    can_delete = False
    readonly_fields = ["status", "em"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ["id", "nome_cliente", "status_colorido", "forma_entrega", "total", "criado_em"]
    list_filter = ["status", "forma_entrega", "criado_em"]
    search_fields = ["nome_cliente", "telefone_cliente"]
    readonly_fields = ["codigo", "total", "criado_em", "atualizado_em"]
    inlines = [ItemPedidoInline, HistoricoStatusInline]
    list_per_page = 30

    def status_colorido(self, obj):
        return format_html(
            '<span style="color:{};font-weight:700;">● {}</span>',
            obj.get_status_cor(),
            obj.get_status_display(),
        )

    status_colorido.short_description = "Status"


@admin.register(ConfiguracaoLoja)
class ConfiguracaoLojaAdmin(admin.ModelAdmin):
    # Singleton: o admin sempre leva direto pra única linha existente,
    # sem lista, sem opção de adicionar uma segunda.
    def has_add_permission(self, request):
        return not ConfiguracaoLoja.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        config = ConfiguracaoLoja.obter()
        from django.shortcuts import redirect

        return redirect("admin:loja_configuracaoloja_change", config.pk)


@admin.register(Combo)
class ComboAdmin(admin.ModelAdmin):
    list_display = ["nome", "composicao", "preco", "disponivel", "ativo", "ordem"]
    list_editable = ["preco", "disponivel", "ativo", "ordem"]
    list_filter = ["ativo", "disponivel"]
    search_fields = ["nome", "composicao"]
