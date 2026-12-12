from os import getenv

from django.core.exceptions import ImproperlyConfigured

DEBUG = getenv("ZETAWALLET_DEBUG", "1") == "1"
SECRET_KEY = getenv("ZETAWALLET_SECRET_KEY") or (
    "django-insecure-zetawallet-local-development" if DEBUG else ""
)
if not SECRET_KEY:
    raise ImproperlyConfigured("Set ZETAWALLET_SECRET_KEY when debug is disabled.")

ALLOWED_HOSTS = [
    host.strip()
    for host in getenv("ZETAWALLET_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
    if host.strip()
]

render_hostname = getenv("RENDER_EXTERNAL_HOSTNAME")
if render_hostname:
    ALLOWED_HOSTS.append(render_hostname)

if getenv("RENDER") == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ROOT_URLCONF = "zetawallet.urls"
WSGI_APPLICATION = "zetawallet.wsgi.application"
INSTALLED_APPS = ["corsheaders"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]
APPEND_SLASH = False
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in getenv(
        "ZETAWALLET_CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,https://zetawallet.vercel.app",
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_METHODS = ("GET", "POST", "OPTIONS")
CORS_URLS_REGEX = r"^/(wallet/|gno/network$|fees$|address/[^/]+/risk$|tx/|api/v1/reviews$)"

WALLET_DATA_MODE = getenv("ZETAWALLET_DATA_MODE", "live")
GNO_NETWORK_NAME = getenv("ZETAWALLET_GNO_NETWORK_NAME", "Onyx")
GNO_NETWORK = getenv("ZETAWALLET_GNO_NETWORK", "onyx-1")
GNO_PUBLIC_RPC_URL = getenv(
    "ZETAWALLET_GNO_PUBLIC_RPC_URL", "https://rpc.onyx.testnets.gno.land:443"
).rstrip("/")
GNO_RPC_URL = getenv("ZETAWALLET_GNO_RPC_URL", GNO_PUBLIC_RPC_URL).rstrip("/")
GNO_INDEXER_URL = getenv(
    "ZETAWALLET_GNO_INDEXER_URL", "https://indexer.onyx.testnets.gno.land/graphql/query"
)

GNO_REVIEW_CATALOG_REALM = getenv("ZETAWALLET_GNO_REVIEW_CATALOG_REALM", "")
