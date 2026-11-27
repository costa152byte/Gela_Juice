from django.apps import AppConfig


class FinanceiroConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "financeiro"
    verbose_name = "Controle da loja"

    def ready(self):
        from . import signals  # noqa: F401  (liga pedido concluído -> venda)
