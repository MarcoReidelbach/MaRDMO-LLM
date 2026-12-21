'''Django settings of the tests: no RDMO, a temporary storage, mails kept in memory, django-q in sync.'''
SECRET_KEY = 'tests'
DEBUG = False
USE_TZ = True
SITE_ID = 1
LANGUAGE_CODE = 'en'
INSTALLED_APPS = [
    'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.sites',
    'django_q', 'mardmo_llm',
]
MIDDLEWARE = [
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
]
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'APP_DIRS': True}]
ROOT_URLCONF = 'tests.urls'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
DEFAULT_FROM_EMAIL = 'rdmo@example.org'
Q_CLUSTER = {'name': 'tests', 'sync': True, 'orm': 'default', 'workers': 1, 'timeout': 60, 'retry': 120}
