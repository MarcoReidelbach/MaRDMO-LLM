'''Errors and warnings of ``manage.py check`` for a site that runs the import of papers.'''
import os
import shutil

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.urls import NoReverseMatch, reverse

from .config import settings as load_settings

IMPORT_CLASS = 'mardmo_llm.imports.PaperImport'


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
    if config.transcribe == 'pages' and not shutil.which('pdftoppm'):
        found.append(Warning("MARDMO_LLM['transcribe'] is 'pages', but pdftoppm is not installed.",
                             hint='Install poppler (Debian: poppler-utils).', id='mardmo_llm.W005'))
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
    if Schedule.objects.filter(name=SCHEDULE).exists():
        return []
    return [Warning(f"django-q has no schedule '{SCHEDULE}': results are not deleted after their 7 days, nor the "
                    'runs of deleted projects that were not running.',
                    hint='Run manage.py mardmo_llm_schedule once.', id='mardmo_llm.W009')]
