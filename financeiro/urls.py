from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/financeiro/", views.caixa, name="fin_caixa"),
    path("dashboard/financeiro/venda/nova/", views.venda_form, name="fin_venda_nova"),
    path("dashboard/financeiro/venda/<int:pk>/editar/", views.venda_form, name="fin_venda_editar"),
    path("dashboard/financeiro/venda/<int:pk>/excluir/", views.venda_excluir, name="fin_venda_excluir"),
    path("dashboard/financeiro/gasto/novo/", views.despesa_form, name="fin_despesa_nova"),
    path("dashboard/financeiro/gasto/<int:pk>/editar/", views.despesa_form, name="fin_despesa_editar"),
    path("dashboard/financeiro/gasto/<int:pk>/excluir/", views.despesa_excluir, name="fin_despesa_excluir"),
    path("dashboard/financeiro/fechamento/", views.fechamento, name="fin_fechamento"),
    path("dashboard/financeiro/vendas/", views.vendas_lista, name="fin_vendas"),
    path("dashboard/financeiro/gastos/", views.despesas_lista, name="fin_gastos"),
    path("dashboard/financeiro/relatorio/", views.relatorio, name="fin_relatorio"),
    path("dashboard/financeiro/exportar/", views.exportar, name="fin_exportar"),
]
