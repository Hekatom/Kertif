"""
Django settings for Kertif project.
"""

from pathlib import Path
import os
from decouple import config, Csv
from dotenv import load_dotenv
from decimal import Decimal


# Load environment variables from .env file
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config('SECRET_KEY', default='django-insecure-zct6_0tb0^zd!9=y^r+m8z@xaqg3#-qojo^xvm-(8951_d!!od')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config('DEBUG', default=True, cast=bool)

# Internationalization — available UI languages
LANGUAGES = [
    ('en', 'English'),
    ('es-mx', 'Español (México)'),
]
LOCALE_PATHS = [BASE_DIR / 'locale']

SITE_URL = config('SITE_URL', default='https://kertif.com')

# Open Badges: symmetric secret used to encrypt issuer/platform private keys at rest.
# When unset (local dev / tests) private keys are stored unencrypted and clearly marked.
OB_KEY_ENCRYPTION_SECRET = config('KERTIF_OB_KEY_SECRET', default=None)

ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost,127.0.0.1', cast=Csv())

CSRF_TRUSTED_ORIGINS = [
    'https://kertif.com',
    'https://www.kertif.com',
]

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Opcional pero recomendado para desarrollo con túneles
SESSION_COOKIE_SECURE = False  # En desarrollo con cloudflare
CSRF_COOKIE_SECURE = False  # En desarrollo con cloudflare

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sites',  # Required for allauth

    # Your apps
    'base',
    'certificates',
    'courses',
    'profiles',
    'verifications',
    'cart',
    'payments',
    'digitization',
    'notifications',
    'static_pages',
    'blog',
    'management',
    'openbadges',

    # Allauth apps
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'allauth.socialaccount.providers.openid_connect',
    # Social providers
    'allauth.socialaccount.providers.google',
    #'allauth.socialaccount.providers.linkedin_oauth2',
    # 'allauth.socialaccount.providers.microsoft',

    'ckeditor',
    'ckeditor_uploader',
]

# Configuración de CKEditor
CKEDITOR_CONFIGS = {
    'default': {
        'toolbar': 'full',
        'height': 400,
        'width': '100%',
        'toolbar_Custom': [
            ['Bold', 'Italic', 'Underline', 'Strike'],
            ['NumberedList', 'BulletedList', '-', 'Outdent', 'Indent'],
            ['JustifyLeft', 'JustifyCenter', 'JustifyRight', 'JustifyBlock'],
            ['Link', 'Unlink'],
            ['RemoveFormat', 'Source'],
            ['TextColor', 'BGColor'],
            ['Styles', 'Format', 'Font', 'FontSize'],
            ['Table', 'HorizontalRule', 'SpecialChar'],
        ],
    },
}

CKEDITOR_UPLOAD_PATH = "uploads/"
CKEDITOR_IMAGE_BACKEND = "pillow"
CKEDITOR_ALLOW_NONIMAGE_FILES = False

# Required for allauth
SITE_ID = 1

# Authentication backends
AUTHENTICATION_BACKENDS = [
    # Needed to login by username in Django admin, regardless of allauth
    'django.contrib.auth.backends.ModelBackend',
    # allauth specific authentication methods, such as login by email
    'allauth.account.auth_backends.AuthenticationBackend',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Allauth middleware (must be after AuthenticationMiddleware)
    'allauth.account.middleware.AccountMiddleware',
    # Custom middleware to enforce profile completion and activation
    'profiles.middleware.ProfileCompletionMiddleware',
    'profiles.middleware.IssuerActivationMiddleware',
    # Custom middleware to prevent checkout with empty cart
    'cart.middleware.EmptyCartCheckoutMiddleware',
]

ROOT_URLCONF = 'Kertif.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.i18n',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                # Kertif custom context processors
                'profiles.context_processors.issuer_context',
                'profiles.context_processors.recipient_context',
                'cart.context_processors.cart_processor',
                'base.context_processors.mercadopago_settings',
                'management.context_processors.management_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'Kertif.wsgi.application'

# Database
import sys as _sys

# WAL mode is incompatible with Django's shared in-memory test database.
# Use minimal options when running tests to avoid savepoint rollback failures.
_RUNNING_TESTS = 'test' in _sys.argv

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {} if _RUNNING_TESTS else {
            'timeout': 20,
            'init_command': (
                "PRAGMA journal_mode=WAL;"
                "PRAGMA synchronous=NORMAL;"
                "PRAGMA cache_size=10000;"
                "PRAGMA temp_store=MEMORY;"
                "PRAGMA mmap_size=268435456;"
                "PRAGMA busy_timeout=20000;"
            ),
        },
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en'
TIME_ZONE = 'America/Mexico_City'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = []
if os.path.exists(BASE_DIR / "static"):
    STATICFILES_DIRS.append(BASE_DIR / "static")

# Media files (User uploads)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# =============================================================================
# ALLAUTH CONFIGURATION
# =============================================================================

# Email backend
if DEBUG:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    # Configurar en producción con SendGrid, AWS SES, etc.
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = config('EMAIL_HOST', default='smtp.gmail.com')
    EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
    EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
    EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
    EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')

# Account settings
ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_UNIQUE_EMAIL = True

# Email verification
ACCOUNT_EMAIL_VERIFICATION = 'none'  # En producción, cambiar a 'mandatory' si usas email/password

# Redirects
LOGIN_REDIRECT_URL = '/profiles/complete/'
ACCOUNT_LOGOUT_REDIRECT_URL = 'home'
ACCOUNT_SIGNUP_REDIRECT_URL = '/profiles/complete/'

# Behavior
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_LOGOUT_ON_GET = False

# Use profile name instead of username in allauth login/logout messages
ACCOUNT_USER_DISPLAY = 'profiles.utils.get_user_display_name'
SOCIALACCOUNT_LOGIN_ON_GET = False

# Social account settings
SOCIALACCOUNT_AUTO_SIGNUP = True
ACCOUNT_SESSION_REMEMBER = True
SOCIALACCOUNT_EMAIL_VERIFICATION = 'none'
SOCIALACCOUNT_QUERY_EMAIL = True
SOCIALACCOUNT_STORE_TOKENS = True


# IMPORTANTE: Adapter personalizado para manejar cuentas duplicadas
SOCIALACCOUNT_ADAPTER = 'profiles.adapters.CustomSocialAccountAdapter'
ACCOUNT_ADAPTER = 'profiles.adapters.CustomAccountAdapter'
# Después de tus otras configuraciones de allauth
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True

# Configuración de providers
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "secret": os.getenv("GOOGLE_CLIENT_SECRET"),
            "key": ""
        },
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online"},
        "FETCH_USERINFO": True,
    },

    "openid_connect": {
        "APPS": [
            {
                "provider_id": "linkedin",
                "name": "LinkedIn",
                "client_id": os.getenv("LINKEDIN_CLIENT_ID"),
                "secret": os.getenv("LINKEDIN_CLIENT_SECRET"),
                "settings": {
                    "server_url": "https://www.linkedin.com/oauth",
                },
            }
        ]
    }
}

# Pricing configuration
ACTIVATION_FEE = Decimal('499.00')              # Issuer activation (one-time)
CERTIFICATE_EMISSION_FEE = Decimal('35.00')     # Per certificate emission
DIGITIZATION_INDIVIDUAL_FEE = Decimal('40.00')  # Single physical cert digitization
DIGITIZATION_BUNDLE_FEE = Decimal('350.00')     # Bundle: 10 physical certs
DIGITIZATION_BUNDLE_COUNT = 10                  # Certs included in bundle price

# MercadoPago Configuration
MERCADOPAGO_PUBLIC_KEY = os.getenv('MERCADOPAGO_PUBLIC_KEY', default='TEST-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx')
MERCADOPAGO_ACCESS_TOKEN = os.getenv('MERCADOPAGO_ACCESS_TOKEN', default='TEST-xxxxxxxxxxxx-xxxxxx-xxxxxxxxxxxxxxxxxxxx-xxxxxxxxxxxx')
MERCADOPAGO_ENABLED = bool(os.getenv('MERCADOPAGO_ENABLED', default=True))

# settings.py

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
        'file': {
            'class': 'logging.FileHandler',
            'filename': 'payments.log',
            'formatter': 'verbose',
        },
    },
    'loggers': {
        'payments': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'openbadges': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

SILENCED_SYSTEM_CHECKS = ['ckeditor.W001']

# Security Settings for Production
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    X_FRAME_OPTIONS = 'DENY'
