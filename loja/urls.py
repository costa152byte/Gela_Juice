from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("cardapio/", views.cardapio, name="cardapio"),
    path("api/pedidos/criar/", views.criar_pedido, name="criar_pedido"),
    path("pedido/<str:codigo>/", views.acompanhar, name="acompanhar"),
    path("pedido/<str:codigo>/status/", views.acompanhar_status, name="acompanhar_status"),
]
