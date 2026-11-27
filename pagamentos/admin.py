from django.contrib import admin

from .models import Pagamento


@admin.register(Pagamento)
class PagamentoAdmin(admin.ModelAdmin):
    list_display = ["id", "pedido", "status", "valor", "provedor", "criado_em"]
    list_filter = ["status", "provedor"]
    readonly_fields = ["pedido", "provedor", "valor", "preference_id", "payment_id", "criado_em", "atualizado_em"]

    def has_add_permission(self, request):
        return False
