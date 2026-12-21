'''RDMO's tables with the MaRDMO questionnaire, imported once per session (as in MaRDMO's tests/db).

The questionnaire is read from the folder in QUESTIONNAIRE (the catalog
folder of MaRDMO-Questionnaire); without it the tests are skipped.
'''
import os
from pathlib import Path

import pytest
from django.contrib.sites.models import Site
from django.utils import translation
from rdmo.core.xml import parse_xml_to_elements
from rdmo.management.imports import import_elements
from rdmo.projects.models import Membership, Project
from rdmo.questions.models import Catalog

ORDER = ['attributes.xml', 'optionsets.xml', 'conditions.xml']


@pytest.fixture(scope='session')
def django_db_setup(django_db_setup, django_db_blocker):
    folder = os.environ.get('QUESTIONNAIRE')
    if not folder:
        pytest.skip('QUESTIONNAIRE is not set (path to MaRDMO-Questionnaire/catalog)')
    path = Path(folder)
    with django_db_blocker.unblock():
        for name in ORDER + sorted(file.name for file in path.glob('*-catalog.xml')):
            elements, errors = parse_xml_to_elements(xml_file=str(path / name))
            assert not errors, f'{name}: {errors}'
            problems = [element['uri'] for element in import_elements(elements) if element['errors']]
            assert not problems, f'{name}: {problems}'


@pytest.fixture(autouse=True)
def english():
    with translation.override('en'):
        yield


@pytest.fixture(autouse=True)
def storage(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / 'media')


@pytest.fixture
def make_project(db):
    '''A project of a MaRDMO catalog with *user* as owner: ``make_project(user, 'mardmo-model-catalog')``.'''
    def create(user, catalog='mardmo-model-catalog', title='Logistic growth'):
        project = Project.objects.create(title=title, catalog=Catalog.objects.get(uri__endswith=catalog),
                                         site=Site.objects.get_current())
        Membership.objects.create(project=project, user=user, role='owner')
        return project
    return create


@pytest.fixture
def ada(django_user_model):
    return django_user_model.objects.create_user('ada', email='ada@example.org', password='secret')
