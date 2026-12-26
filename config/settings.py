"""
Django settings for NetworkPredict AI.

Configuration follows the approved project proposal: PostgreSQL is the
target database, run via Docker Compose for local development, with Django
connecting over the Compose network by service name rather than localhost.

A SQLite fallback is used only when no DATABASE_HOST is configured. This
keeps `manage.py test` and quick local runs usable in environments without
Docker (for example, this sandbox); it is not a substitute for PostgreSQL
in actual development or any later deployment.
"""

import sys
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
)
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = env("DJANGO_DEBUG")
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-dev-key-change-me" if DEBUG else None)
if not SECRET_KEY:
    SECRET_KEY = "insecure-test-only-key" if "test" in sys.argv else env("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "drf_spectacular",
    "apps.accounts",
    "apps.networks",
    "apps.datasets",
    "apps.ml_pipeline",
    "apps.predictions",
    "apps.alerts",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Database ---------------------------------------------------------------

_database_host = env("DATABASE_HOST", default=None)

if _database_host:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="networkpredict"),
            "USER": env("POSTGRES_USER", default="networkpredict"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": _database_host,
            "PORT": env("DATABASE_PORT", default="5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --- Auth --------------------------------------------------------------------

AUTH_USER_MODEL = "accounts.CustomUser"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalization ------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- DRF / API docs ------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "apps.accounts.authentication.ExpiringTokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "DEFAULT_THROTTLE_RATES": {"auth": env("AUTH_THROTTLE_RATE", default="20/min")},
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "NetworkPredict AI API",
    "DESCRIPTION": (
        "Network traffic forecasting API. Authenticate with `Authorization: Token <key>` "
        "or a Django session. Timestamps are ISO 8601 in UTC. Traffic volumes are bytes "
        "per aggregation interval; rates are Mbps (bytes * 8 / interval_seconds / 1000000).\n\n"
        "Roles: every authenticated role can read. Admin and Analyst can create and update networks, "
        "datasets, experiments, forecasts and alert states. Only Admin can delete a network.\n\n"
        "Lists use page-number pagination (`page`, `page_size` up to 200; traffic up to 5000). "
        "CSV uploads are limited to 50 MB and imported by the background worker.\n\n"
        "Errors: 400 returns field names mapped to message lists; other errors return `detail`. "
        "409 means the resource state or its history forbids the operation; 429 means rate limited."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "SourceTypeEnum": "apps.datasets.models.Dataset.SourceType",
        "DatasetStatusEnum": "apps.datasets.models.Dataset.Status",
        "ExperimentStatusEnum": "apps.ml_pipeline.models.MLExperiment.Status",
        "AlertStatusEnum": "apps.alerts.models.Alert.Status",
        "AlgorithmEnum": "apps.ml_pipeline.models.ModelArtifact.Algorithm",
    },
}

AUTH_TOKEN_TTL_HOURS = env.int("AUTH_TOKEN_TTL_HOURS", default=168)

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOWED_ORIGIN_REGEXES = [r"^http://(localhost|127\.0\.0\.1):\d+$"] if DEBUG else []
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r"^/api/.*$"
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

if not DEBUG:
    SESSION_COOKIE_SECURE = env.bool("SECURE_COOKIES", default=True)
    CSRF_COOKIE_SECURE = env.bool("SECURE_COOKIES", default=True)
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)

# --- File upload limits (Section: Dataset Management) ---------------------------

DATA_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024  # 50 MB, matches the CSV upload limit

# --- ML pipeline (Section 9: model serialization) -------------------------------

# Joblib artifacts live only here. services/serialization.py refuses to load
# any path outside this directory, so a ModelArtifact.file_path is never an
# arbitrary, user-controlled path (Section 9 of the Week 2 brief).
ML_ARTIFACTS_ROOT = env("ML_ARTIFACTS_ROOT", default=str(BASE_DIR / "ml_artifacts"))

# --- Ingestion and alerting ------------------------------------------------------

CESNET_SOURCE_ROOT = env("CESNET_SOURCE_ROOT", default=str(BASE_DIR / "cesnet_data"))
MAX_SYNTHETIC_ROWS = env.int("MAX_SYNTHETIC_ROWS", default=200_000)
ALERT_WARNING_FRACTION = env.float("ALERT_WARNING_FRACTION", default=0.8)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "loggers": {"apps": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")}},
}
