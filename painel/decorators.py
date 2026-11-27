from django.contrib.auth.decorators import user_passes_test


def staff_required(view_func):
    """Só deixa passar quem está logado, ativo e marcado como administrador
    (is_staff). Os demais são mandados para a tela de login do painel."""
    return user_passes_test(
        lambda user: user.is_active and user.is_staff,
        login_url="dashboard_login",
    )(view_func)
