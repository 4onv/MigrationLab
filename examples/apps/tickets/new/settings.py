import os

SECRET_KEY = "tickets-local-only"
DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1"]
ROOT_URLCONF = "urls"
INSTALLED_APPS = ["tickets"]
MIDDLEWARE = []
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["TICKETS_DB_NAME"],
        "HOST": os.environ["TICKETS_DB_HOST"],
        "PORT": os.environ["TICKETS_DB_PORT"],
        "USER": os.environ["TICKETS_DB_USER"],
        "PASSWORD": os.environ["TICKETS_DB_PASSWORD"],
        "OPTIONS": {"connect_timeout": 5},
    }
}
