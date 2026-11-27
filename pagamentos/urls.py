from django.urls import path

from . import views

urlpatterns = [
    path("iniciar/<int:pedido_id>/", views.iniciar_pagamento, name="iniciar_pagamento"),
    path("retorno/sucesso/", views.retorno_sucesso, name="pagamento_sucesso"),
    path("retorno/erro/", views.retorno_erro, name="pagamento_erro"),
    path("webhook/", views.webhook, name="webhook_pagamento"),
]
