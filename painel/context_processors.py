from loja.models import Pedido


def pedidos_pendentes(request):
    """Número de pedidos novos (ainda não confirmados) para o selo do menu do painel.
    Só roda para administradores dentro do /dashboard/ — o site público não paga essa consulta."""
    usuario = getattr(request, "user", None)
    if not (usuario and usuario.is_authenticated and usuario.is_staff and request.path.startswith("/dashboard/")):
        return {}
    return {"pedidos_pendentes_count": Pedido.objects.filter(status=Pedido.Status.PENDENTE).count()}
