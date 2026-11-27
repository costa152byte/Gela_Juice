from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("pagamentos/", include("pagamentos.urls")),
    path("", include("painel.urls")),
    path("", include("financeiro.urls")),
    path("", include("loja.urls")),
    # Fotos de produto enviadas pelo admin. Servidas pelo próprio Django:
    # simples e suficiente para um site pequeno. Se o tráfego crescer,
    # migre para um armazenamento externo (Cloudinary/S3) — ver README.
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
