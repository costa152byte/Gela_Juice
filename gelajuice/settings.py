"""
Configurações do projeto Gela Juice.

Baseado na estrutura do projeto de referência (detailerurbn), com duas
melhorias de segurança que valem a pena manter daqui pra frente:
- SECRET_KEY e DEBUG agora vêm de variáveis de ambiente (com um valor
  padrão só para rodar localmente), em vez de ficarem fixos no código.
- ALLOWED_HOSTS também é configurável por variável de ambiente, pronto
  para o domínio do Render (ou outro) quando for ao ar.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Segurança --------------------------------------------------------
# Em produção, defina DJANGO_SECRET_KEY e DJANGO_DEBUG=False como
# variáveis de ambiente (no painel do Render: Environment). O valor
# abaixo só é usado como fallback para rodar localmente sem configurar
# nada.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-troque-esta-chave-em-producao-gela-juice",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

# Render (e outros PaaS) usam um domínio *.onrender.com dinâmico
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)


# --- Apps ---------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "loja",
    "painel",
    "financeiro",
    "pagamentos",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise serve css/js/imagens estáticas em produção (Render) sem
    # precisar de nginx. Fica logo depois do SecurityMiddleware.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "gelajuice.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "painel.context_processors.pedidos_pendentes",
            ],
        },
    },
]

WSGI_APPLICATION = "gelajuice.wsgi.application"


# --- Banco de dados -------------------------------------------------------

# Local: SQLite (zero configuração). Render: crie um banco PostgreSQL e
# o Render injeta DATABASE_URL automaticamente — o disco do Render é
# EFÊMERO, então SQLite lá seria apagado a cada deploy.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    import dj_database_url

    DATABASES["default"] = dj_database_url.parse(DATABASE_URL, conn_max_age=600)


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# --- Internacionalização ------------------------------------------------

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True


# --- Arquivos estáticos e de mídia ---------------------------------------

STATIC_URL = "static/"
# Não precisamos listar `loja/static` aqui: como "loja" está em
# INSTALLED_APPS, o AppDirectoriesFinder do Django já descobre essa pasta
# sozinho. Declará-la de novo em STATICFILES_DIRS faria o Django encontrar
# cada arquivo duas vezes (gera avisos de "Found another file...").
STATIC_ROOT = BASE_DIR / "staticfiles"

# Fotos de produto enviadas pelo admin (ImageField) ficam aqui — separado
# dos arquivos estáticos do site (css/js/imagens fixas).
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Versão "Compressed" (sem Manifest) de propósito: a Manifest quebra a
    # página inteira se algum arquivo referenciado por {% static %} não existir.
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Endurecimento para produção (só vale com DEBUG=False) -----------------
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # Render termina o HTTPS
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # 30 dias; aumente depois de validar
    CSRF_TRUSTED_ORIGINS = [
        o.strip()
        for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
        if o.strip()
    ]
    if RENDER_EXTERNAL_HOSTNAME:
        CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")


# --- Login do painel administrativo da loja ------------------------------

LOGIN_URL = "dashboard_login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "dashboard_login"


# --- Mercado Pago (ver app `pagamentos`) ---------------------------------
# Preencha essas duas variáveis de ambiente quando for integrar o
# pagamento online de verdade (painel do Mercado Pago -> Credenciais).
MERCADOPAGO_ACCESS_TOKEN = os.environ.get("MERCADOPAGO_ACCESS_TOKEN", "")
MERCADOPAGO_PUBLIC_KEY = os.environ.get("MERCADOPAGO_PUBLIC_KEY", "")

# URL pública do site (sem barra no final), usada para montar as URLs de
# retorno do pagamento (sucesso/erro) e o webhook de notificação.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000")
