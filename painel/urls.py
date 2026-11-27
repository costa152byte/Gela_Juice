from django.urls import path

from . import views, views_pedidos

urlpatterns = [
    # --- acesso ---
    path("dashboard/login/", views.dashboard_login, name="dashboard_login"),
    path("dashboard/logout/", views.dashboard_logout, name="dashboard_logout"),

    # --- visão geral e pedidos ---
    path("dashboard/", views.dashboard, name="dashboard"),
    path("dashboard/pedido/<int:pk>/confirmar/", views.dashboard_confirmar_pedido, name="dashboard_confirmar_pedido"),
    path("dashboard/pedido/<int:pk>/preparar/", views.dashboard_preparar_pedido, name="dashboard_preparar_pedido"),
    path("dashboard/pedido/<int:pk>/concluir/", views.dashboard_concluir_pedido, name="dashboard_concluir_pedido"),
    path("dashboard/pedido/<int:pk>/cancelar/", views.dashboard_cancelar_pedido, name="dashboard_cancelar_pedido"),

    # --- quadro de pedidos ---
    path("dashboard/pedidos/", views_pedidos.quadro_pagina, name="painel_pedidos"),
    path("dashboard/pedidos/quadro/", views_pedidos.quadro_parcial, name="painel_pedidos_quadro"),
    path("dashboard/pedidos/novos/", views_pedidos.novos, name="painel_pedidos_novos"),
    path("dashboard/pedidos/<int:pk>/avancar/", views_pedidos.pedido_avancar, name="painel_pedido_avancar"),
    path("dashboard/pedidos/<int:pk>/cancelar/", views_pedidos.pedido_cancelar, name="painel_pedido_cancelar"),
    path("dashboard/pedidos/<int:pk>/comanda/", views_pedidos.comanda, name="painel_pedido_comanda"),

    # --- cardápio ---
    path("dashboard/cardapio/", views.cardapio_lista, name="painel_cardapio"),
    path("dashboard/cardapio/novo/", views.produto_form, name="painel_produto_novo"),
    path("dashboard/cardapio/reordenar/", views.produto_reordenar, name="painel_produto_reordenar"),
    path("dashboard/cardapio/<int:pk>/editar/", views.produto_form, name="painel_produto_editar"),
    path("dashboard/cardapio/<int:pk>/excluir/", views.produto_excluir, name="painel_produto_excluir"),
    path("dashboard/cardapio/<int:pk>/alternar/<str:campo>/", views.produto_alternar, name="painel_produto_alternar"),
    path("dashboard/cardapio/<int:pk>/preco/", views.produto_preco, name="painel_produto_preco"),
    path("dashboard/cardapio/<int:pk>/mover/<str:direcao>/", views.produto_mover, name="painel_produto_mover"),

    # --- combos ---
    path("dashboard/combos/", views.combos_lista, name="painel_combos"),
    path("dashboard/combos/novo/", views.combo_form, name="painel_combo_novo"),
    path("dashboard/combos/reordenar/", views.combo_reordenar, name="painel_combo_reordenar"),
    path("dashboard/combos/<int:pk>/editar/", views.combo_form, name="painel_combo_editar"),
    path("dashboard/combos/<int:pk>/excluir/", views.combo_excluir, name="painel_combo_excluir"),
    path("dashboard/combos/<int:pk>/alternar/<str:campo>/", views.combo_alternar, name="painel_combo_alternar"),
    path("dashboard/combos/<int:pk>/preco/", views.combo_preco, name="painel_combo_preco"),
    path("dashboard/combos/<int:pk>/mover/<str:direcao>/", views.combo_mover, name="painel_combo_mover"),
]
