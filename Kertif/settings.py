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

SITE_URL = 'https://literacy-collectible-giving-using.trycloudflare.com/'
ALLOWED_HOSTS = [
    'localhost', 
    '127.0.0.1',
    '.trycloudflare.com']
CSRF_TRUSTED_ORIGINS = [
    'https://*.trycloudflare.com',  # CON https://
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
    'static_pages',
    'blog',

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
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                # Kertif custom context processors
                'profiles.context_processors.issuer_context',
                'profiles.context_processors.recipient_context',
                'cart.context_processors.cart_processor',
                'base.context_processors.mercadopago_settings',
            ],
        },
    },
]

WSGI_APPLICATION = 'Kertif.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {
            'timeout': 20,  # Espera hasta 20 segundos si hay un lock de escritura
            'init_command': (
                "PRAGMA journal_mode=WAL;"  # Write-Ahead Logging para mejor concurrencia
                "PRAGMA synchronous=NORMAL;"  # Balance entre velocidad y durabilidad
                "PRAGMA cache_size=10000;"  # ~40MB de cache
                "PRAGMA temp_store=MEMORY;"  # Tablas temporales en RAM
                "PRAGMA mmap_size=268435456;"  # 256MB de memory-mapped I/O
                "PRAGMA busy_timeout=20000;"  # 20 segundos de timeout adicional
            ),
        }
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
LANGUAGE_CODE = 'es-mx'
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
ACCOUNT_AUTHENTICATION_METHOD = 'email'
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_USERNAME_REQUIRED = False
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
ACTIVATION_FEE = Decimal('499.00')  # Tarifa de activación de emisor
CERTIFICATE_EMISSION_FEE = Decimal('35.00')  # Precio por certificado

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
    },
}