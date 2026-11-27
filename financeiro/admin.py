from django.contrib import admin

from .models import Despesa, FechamentoCaixa, Venda


@admin.register(Venda)
class VendaAdmin(admin.ModelAdmin):
    list_display = ["data", "valor", "forma_pagamento", "origem", "observacao"]
    list_filter = ["origem", "forma_pagamento", "data"]
    date_hierarchy = "data"
    search_fields = ["observacao"]


@admin.register(Despesa)
class DespesaAdmin(admin.ModelAdmin):
    list_display = ["data", "tipo", "categoria", "descricao", "valor", "pago_com"]
    list_filter = ["tipo", "pago_com", "data"]
    date_hierarchy = "data"
    search_fields = ["descricao", "categoria", "fornecedor"]


@admin.register(FechamentoCaixa)
class FechamentoCaixaAdmin(admin.ModelAdmin):
    list_display = ["data", "troco_inicial", "dinheiro_contado"]
