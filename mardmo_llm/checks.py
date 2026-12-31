'''Errors and warnings of ``manage.py check`` for a site that runs the import of papers.'''
import os
import shutil
from importlib.util import find_spec
from urllib.parse import urlsplit
from urllib.request import getproxies

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError
from django.urls import NoReverseMatch, reverse

from .config import SOCKS
from .config import settings as load_settings

IMPORT_CLASS = 'mardmo_llm.imports.PaperImport'


def _is_socks(proxy):
    return urlsplit(proxy or '').scheme in SOCKS


def _check_proxies(config):
    '''A SOCKS proxy needs a package: socksio for the language model's client, PySocks for MaRDMO's requests.

    Without PySocks a run ends well, but every search of the portal and
    Wikidata fails: all items come out as new.
    '''
    found, proxies = [], getproxies()
    inherited = _is_socks(proxies.get('https') or proxies.get('all'))
    if (_is_socks(config.proxy) or (config.proxy is None and inherited)) and not config.replay \
            and not find_spec('socksio'):
        origin = "MARDMO_LLM['proxy']" if config.proxy else 'HTTPS_PROXY'
        found.append(Warning(f'{origin} is a SOCKS proxy, but socksio is not installed: runs fail.',
                             hint='pip install socksio', id='mardmo_llm.W011'))
    if inherited and not find_spec('socks'):
        found.append(Warning('HTTPS_PROXY is a SOCKS proxy, but PySocks is not installed: MaRDMO cannot search the '
                             'MaRDI Portal and Wikidata, and every item of a paper comes out as new.',
                             hint="pip install PySocks; or, if only the language model needs the proxy, set "
                                  "MARDMO_LLM['proxy'] instead of HTTPS_PROXY.", id='mardmo_llm.W012'))
    return found


@register()
def check_site(app_configs, **kwargs):
    try:
        config = load_settings()
    except (TypeError, ValueError) as error:
        return [Warning(f'MARDMO_LLM: {error}', id='mardmo_llm.W001')]
    found = []
    variable = config.api_key_env or 'ANTHROPIC_API_KEY'
    if not config.replay and not os.environ.get(variable):
        found.append(Warning(f'The environment variable {variable} with the key of '
                             f'{config.base_url or "the Claude API"} is not set: runs fail.',
                             hint='Set it in the environment of the web server and of qcluster.',
                             id='mardmo_llm.W002'))
    cluster = getattr(settings, 'Q_CLUSTER', None)
    if 'django_q' not in settings.INSTALLED_APPS or cluster is None:
        found.append(Error('django_q is not in INSTALLED_APPS or Q_CLUSTER is not set: papers are read in '
                           "django-q's qcluster, and no run starts without it.",
                           hint="Add 'django_q' to INSTALLED_APPS, set Q_CLUSTER and run manage.py qcluster.",
                           id='mardmo_llm.E001'))
    elif not cluster.get('sync') and int(cluster.get('retry', 60)) <= config.timeout:
        found.append(Warning(f"Q_CLUSTER['retry'] ({cluster.get('retry', 60)} s) is not larger than "
                             f"MARDMO_LLM['timeout'] ({config.timeout} s): django-q hands a run out again "
                             'while it runs (it is not run twice, but waits for nothing).',
                             hint=f"Set Q_CLUSTER['retry'] to more than {config.timeout}.",
                             id='mardmo_llm.W004'))
    found += _check_proxies(config)
    if config.transcribe == 'pages' and not shutil.which('pdftoppm'):
        found.append(Warning("MARDMO_LLM['transcribe'] is 'pages', but pdftoppm is not installed.",
                             hint='Install poppler (Debian: poppler-utils).', id='mardmo_llm.W005'))
    if config.review and not all(shutil.which(tool) for tool in ('pdftoppm', 'pdfinfo', 'pdftotext')):
        found.append(Warning("MARDMO_LLM['review'] is on, but poppler is not installed: formulas that differ from the "
                             'paper are not reported, since they cannot be compared with its pages.',
                             hint='Install poppler (Debian: poppler-utils).', id='mardmo_llm.W013'))
    try:
        reverse('mardmo_llm:run', kwargs={'project_id': 1, 'run_id': '0' * 32})
    except NoReverseMatch:
        found.append(Warning("The add-on's URLs are not included: the emails have no link to the result.",
                             hint="path('mardmo-llm/', include('mardmo_llm.urls')) in config/urls.py.",
                             id='mardmo_llm.W006'))
    imports = getattr(settings, 'PROJECT_IMPORTS', {})
    if not isinstance(imports, dict):
        # RDMO 2 (a list of tuples): the commands work, the import in RDMO's interface needs RDMO 3
        found.append(Warning('PROJECT_IMPORTS is a list, as in RDMO 2: the import "Paper (PDF)" needs RDMO 3 and '
                             'MaRDMO 0.9.0; only the commands (mardmo_llm_extract, mardmo_llm_benchmark, …) work.',
                             hint='Update RDMO to version 3, or use the commands only.', id='mardmo_llm.W010'))
    elif not any(path == IMPORT_CLASS for path in imports.values()):
        found.append(Warning('"Paper (PDF)" is not in PROJECT_IMPORTS: users cannot start an import.',
                             hint=f"PROJECT_IMPORTS.update({{'mardmo-llm-paper': '{IMPORT_CLASS}'}})",
                             id='mardmo_llm.W007'))
    return found


@register(Tags.database)
def check_schedule(app_configs, databases=None, **kwargs):
    '''The nightly clean-up is scheduled (``manage.py check --database default``: checks of tables run only then).'''
    if not databases or 'django_q' not in settings.INSTALLED_APPS:
        return []
    from django_q.models import Schedule

    from .jobs import SCHEDULE
    try:
        if Schedule.objects.filter(name=SCHEDULE).exists():
            return []
    except DatabaseError:                       # manage.py migrate checks a new site before it makes the tables
        return []
    return [Warning(f"django-q has no schedule '{SCHEDULE}': results are not deleted after their 7 days, nor the "
                    'runs of deleted projects that were not running.',
                    hint='Run manage.py mardmo_llm_schedule once.', id='mardmo_llm.W009')]
