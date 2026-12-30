'''The identifiers of the papers in the commands (mardmo_llm.cli, the benchmark's list).'''
import json
from pathlib import Path

import pytest
from django.core.management.base import CommandError

from mardmo_llm import cli, paper
from mardmo_llm.management.commands.mardmo_llm_benchmark import Command

from . import fakes

BENCHMARK = Path(__file__).parent.parent / 'benchmark'


@pytest.fixture(autouse=True)
def parsed(monkeypatch):
    '''Identifiers are read by MaRDMO, titles come from Crossref: both have stand-ins here.'''
    monkeypatch.setattr(paper, 'clean', lambda text: tuple(text.split(':', 1)))
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: 'Logistic growth')


def test_the_publication_of_a_command():
    assert cli.publication('doi:10.1000/xyz', fakes.Services(), fakes.CATALOG) == fakes.PUBLICATION


def test_every_truth_has_an_identifier():
    identifiers = json.loads((BENCHMARK / 'identifiers.json').read_text(encoding='utf-8'))
    assert set(identifiers) == {path.stem for path in (BENCHMARK / 'truth').glob('*.json')}


def test_the_benchmark_names_the_papers(tmp_path):
    options = {'identifiers': None, 'truth': str(tmp_path / 'truth'), 'catalog': fakes.CATALOG}
    with pytest.raises(CommandError, match='does not exist'):
        Command()._publications(options, {'logistic': None}, fakes.Services())
    (tmp_path / 'identifiers.json').write_text('{"logistic": "doi:10.1000/xyz"}')
    assert Command()._publications(options, {'logistic': None}, fakes.Services()) == {'logistic': fakes.PUBLICATION}
    with pytest.raises(CommandError, match='no identifier of other'):
        Command()._publications(options, {'logistic': None, 'other': None}, fakes.Services())
