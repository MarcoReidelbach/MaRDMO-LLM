'''Django settings of the tests with RDMO and MaRDMO: ``pytest --ds=tests.settings_rdmo``.

RDMO's defaults with MaRDMO and the add-on installed as the README says;
the questionnaire is imported from the folder in QUESTIONNAIRE (the
catalog folder of MaRDMO-Questionnaire), as MaRDMO's own tests do.
'''
from pathlib import Path

from rdmo.core.settings import *  # noqa: F401,F403  (RDMO's defaults)
from rdmo.core.settings import INSTALLED_APPS, MIDDLEWARE, PROJECT_EXPORTS, PROJECT_IMPORTS, _

BASE_DIR = Path(__file__).parent
MEDIA_ROOT = BASE_DIR / 'media_root'
STATIC_ROOT = BASE_DIR / 'static_root'
SECRET_KEY = 'mardmo-llm-tests'
DEBUG = False
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}

INSTALLED_APPS = ['MaRDMO', 'mardmo_llm', 'django_q'] + INSTALLED_APPS
MIDDLEWARE = MIDDLEWARE + ['MaRDMO.middleware.MaRDMOInterview']
ROOT_URLCONF = 'tests.urls_rdmo'

MARDMO_PROVIDER = {
    'mardi': {
        'items': 'data/items.json',
        'properties': 'data/properties.json',
        'api': 'https://portal.mardi4nfdi.de/w/api.php',
        'sparql': 'https://query.portal.mardi4nfdi.de/sparql',
        'uri': 'https://portal.mardi4nfdi.de',
        'entity_uri': 'http://portal.mardi4nfdi.de',
        'oauth2_client_id': 'mardmo-llm-tests',
        'oauth2_client_secret': 'mardmo-llm-tests',
    },
}

from MaRDMO.optionsets import OPTIONSET_PROVIDERS as MARDMO_OPTIONSET_PROVIDERS  # noqa: E402

OPTIONSET_PROVIDERS = MARDMO_OPTIONSET_PROVIDERS
PROJECT_EXPORTS = PROJECT_EXPORTS + [
    ('mardmo-document', _('MaRDMO document (JSON)'), 'MaRDMO.documents.DocumentExport'),
]
PROJECT_IMPORTS = PROJECT_IMPORTS + [
    ('mardmo-document', _('MaRDMO document (JSON)'), 'MaRDMO.documents.DocumentImport'),
    ('mardmo-llm-paper', _('Paper (PDF)'), 'mardmo_llm.imports.PaperImport'),
]
PROJECT_IMPORTS_LIST = ['mardmo-document', 'mardmo-llm-paper']

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
DEFAULT_FROM_EMAIL = 'rdmo@example.org'
Q_CLUSTER = {'name': 'tests', 'sync': True, 'orm': 'default', 'workers': 1, 'timeout': 60, 'retry': 120}
MARDMO_LLM = {'models': ['claude-opus-5-5', 'claude-sonnet-5-5'], 'default': 'claude-opus-5-5'}
