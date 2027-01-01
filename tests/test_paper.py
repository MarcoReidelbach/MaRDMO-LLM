'''The paper's publication: found by its identifier, compared with the PDF, put into the result.'''
import copy

import pytest
import requests

from mardmo_llm import pages, paper

from . import fakes

PAGE = ('Mathematical Biosciences 179 (2002) 21-55\nAnalysis of logistic growth models\nA. Tsoularis, J. Wallace\n'
        'doi:10.1016/S0025-5564(02)00096-2\n')
DOI = '10.1016/s0025-5564(02)00096-2'


def publication(identifier=DOI, title='Analysis of logistic growth models', scheme='doi', **changes):
    return {'scheme': scheme, 'identifier': identifier, 'id': f'new:{scheme}:{identifier}', 'title': title,
            'source': 'new', 'failed': [], **changes}


@pytest.fixture
def pdf(tmp_path):
    def write(*texts):
        path = tmp_path / 'paper.pdf'
        path.write_bytes(fakes.pdf(*texts))
        return path
    return write


@pytest.mark.parametrize('scheme, identifier, page, found', [
    ('doi', DOI, PAGE, True),                                                   # whatever the case
    ('doi', '10.1000/xyz', 'https://doi.org/10.1000/xyz.', True),
    ('doi', '10.1000/xyz', 'https://doi.org/10.1000/\nxyz Published', True),    # over a line break
    ('doi', '10.1000/xyz', 'doi:10.1000/xyz12', False),                         # the beginning of another one
    ('doi', '10.1000/xyz', 'doi:10.1000/xyz.12', False),
    ('arxiv', '2301.01234', 'arXiv:2301.01234v2 [math.DS] 3 Jan 2023', True),
    ('arxiv', '2301.01234', 'arXiv:2301.012345', False),
    ('arxiv', '2301.01234', 'arXiv:12301.01234', False),
    ('zbmath', '1406.35106', 'Zbl 1406.35106', True),
])
def test_an_identifier_is_printed_whole(scheme, identifier, page, found):
    assert paper.printed(scheme, identifier, page) is found


@pytest.mark.parametrize('title, found', [
    ('Analysis of Logistic Growth Models', True),
    ('Analysis of logis-tic growth models', True),
    ('An analysis of logistic growth models', True),                # one word of six differs
    ('Analysis of predator-prey models', False),
    ('Growth of models of logistic analysis in mathematical biosciences', False),
    ('', False),
])
def test_a_title_stands_together_on_the_page(title, found):
    assert paper.has_title(title, PAGE) is found


def test_the_pdf_is_compared_by_its_first_page(pdf):
    path = pdf(PAGE, 'doi:10.1000/cited')
    assert paper.compare(path, publication()) == paper.IDENTIFIER
    # another version's identifier: the title decides
    assert paper.compare(path, publication('10.1000/preprint')) == paper.TITLE
    assert paper.compare(path, publication('10.1000/cited', 'Another paper')) == paper.DIFFERS
    assert paper.compare(path, publication('10.1000/other', '')) == paper.NO_TITLE
    assert paper.compare(pdf('', PAGE), publication()) == paper.NO_TEXT


def test_without_poppler_the_user_confirms(pdf, monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError('pdftotext')
    path = pdf(PAGE)
    monkeypatch.setattr(pages.subprocess, 'run', missing)
    assert paper.compare(path, publication()) == paper.NO_TEXT
    assert not paper.recognised(paper.NO_TEXT) and paper.recognised(paper.TITLE)


class Search:
    def __init__(self, items=(), failed=(), error=None):
        self.found, self.error = {'items': list(items), 'failed': list(failed)}, error

    def search(self, catalog, section, text):
        assert section == 'Publication'
        if self.error:
            raise self.error
        return self.found


ITEM = {'id': 'mardi:Q1614062', 'label': 'Analysis of logistic growth models', 'description': '', 'source': 'mardi'}


def test_the_publication_is_the_item_or_a_new_one(monkeypatch):
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: 'From Crossref')
    found = paper.look_up('doi', DOI, Search([ITEM]), fakes.CATALOG)
    assert (found['id'], found['title'], found['source']) == ('mardi:Q1614062', ITEM['label'], 'mardi')
    # an item without a label (some documents of zbMATH): the title comes from elsewhere
    assert paper.look_up('doi', DOI, Search([{**ITEM, 'label': 'Q1614062'}]), fakes.CATALOG)['title'] == 'From Crossref'
    new = {'id': f'new:doi:{DOI}', 'label': f'doi:{DOI}', 'description': '', 'source': 'new'}
    found = paper.look_up('doi', DOI, Search([new]), fakes.CATALOG)
    assert (found['id'], found['title'], found['source']) == (new['id'], 'From Crossref', 'new')


def test_an_unreachable_portal_does_not_stop_the_import(monkeypatch):
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: '')
    found = paper.look_up('arxiv', '2301.01234', Search(error=requests.ConnectionError('no route')), fakes.CATALOG)
    assert found['id'] == 'new:arxiv:2301.01234' and found['failed'] == ['mardi', 'wikidata']


class Answer:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.mark.parametrize('data, title', [
    ({'message': {'title': ['Growth of <i>E. coli</i> &amp; others']}}, 'Growth of E. coli & others'),
    ({'message': {'title': []}}, ''),
    ({'data': {'attributes': {'titles': [{'title': 'A  data set'}]}}}, 'A data set'),
    ({'result': {'title': {'title': 'A document'}}}, 'A document'),
    ({'result': [{'title': {'title': 'Found'}}]}, 'Found'),
    ({'result': []}, ''),
    ({'result': {'title': {'title': 'zbMATH Open Web Interface contents unavailable due to conflicting '
                                    'licenses.'}}}, ''),
    ({'message': 'no object'}, ''),
])
def test_the_title_of_each_source(data, title):
    assert paper._title(Answer(data)) == title
    assert paper._title(requests.ConnectionError()) == ''


OLD = 'new:doi:10.1000/xyz'


def result(*publications):
    document = copy.deepcopy(fakes.document())
    document['items'][-1:] = publications
    claims = [*fakes.CLAIMS,
              {'item': OLD, 'key': 'Name', 'basis': 'external', 'evidence': None, 'reason': 'Crossref'},
              {'item': OLD, 'key': 'publication-to-entity #1', 'basis': 'inferred', 'evidence': None, 'reason': 'new'}]
    return {'document': document, 'claims': claims, 'unresolved': []}


FOUND = {'id': OLD, 'section': 'Publication', 'answers': {'Name': 'Another paper'},
         'blocks': {'publication-to-entity': [{'P2ME': 'invents', 'ModelEntityRelatant': [{'id': 'm1'}]}]}}


def test_the_users_publication_replaces_the_models():
    before = result(FOUND)
    after = paper.with_publication(before, publication(), Search(), fakes.CATALOG)
    new = f'new:doi:{DOI}'
    # the relation to the model stays, the answers of the other publication go with their claim
    assert after['document']['items'][-1] == {'id': new, 'section': 'Publication', 'blocks': FOUND['blocks']}
    assert after['document']['items'][:-1] == before['document']['items'][:-1]
    assert [claim['key'] for claim in after['claims'] if claim['item'] == new] == ['publication-to-entity #1']
    assert not [claim for claim in after['claims'] if claim['item'] == OLD]
    assert after['claims'][:2] == fakes.CLAIMS and after['unresolved'] == []


def test_the_same_publication_stays_as_it_is():
    before = result(FOUND)
    assert paper.with_publication(before, publication('10.1000/xyz'), Search(), fakes.CATALOG) == before


def test_another_publication_beside_the_users_is_removed():
    other = {'id': 'mardi:Q7', 'section': 'Publication'}
    before = result(other, FOUND)
    before['claims'].append({'item': 'mardi:Q7', 'key': 'Name', 'basis': 'external', 'evidence': None, 'reason': 'x'})
    after = paper.with_publication(before, publication('10.1000/xyz'), Search(), fakes.CATALOG)
    assert after['document'] == result(FOUND)['document'] and after['claims'] == result(FOUND)['claims']


def test_a_missing_publication_is_added_and_said():
    after = paper.with_publication(result(), publication(), Search(), fakes.CATALOG)
    assert after['document']['items'][-1] == {'id': f'new:doi:{DOI}', 'section': 'Publication'}
    assert 'not linked' in after['unresolved'][0]


def test_a_source_that_did_not_answer_is_asked_again():
    unanswered = publication(failed=['mardi'])
    after = paper.with_publication(result(FOUND), unanswered, Search([ITEM]), fakes.CATALOG)
    assert after['document']['items'][-1]['id'] == 'mardi:Q1614062'
    # still no answer: the identifier as the user gave it
    after = paper.with_publication(result(FOUND), unanswered, Search(error=requests.Timeout()), fakes.CATALOG)
    assert after['document']['items'][-1]['id'] == f'new:doi:{DOI}'


def test_the_answers_the_model_wrote_for_the_publication_go_with_their_claims():
    links = {'publication-to-entity': [{'P2ME': 'invents', 'ModelEntityRelatant': [{'id': 'm1', 'text': 'm1'}]}]}
    model = {'id': 'm1', 'section': 'Mathematical Model', 'answers': {'Name': 'growth model'}}
    item = {'id': 'mardi:Q7', 'section': 'Publication', 'answers': {'Name': 'A paper'}, 'blocks': links}
    claims = [{'item': 'm1', 'key': 'Name'}, {'item': 'mardi:Q7', 'key': 'Name'},
              {'item': 'mardi:Q7', 'key': 'publication-to-entity #1'}]
    result = {'document': {'items': [model, item]}, 'claims': claims}
    assert paper.links_only(result, 'mardi:Q7') == {
        'document': {'items': [model, {'id': 'mardi:Q7', 'section': 'Publication', 'blocks': links}]},
        'claims': [claims[0], claims[2]]}
    assert item['answers'] == {'Name': 'A paper'}               # the draft itself is not changed
    assert paper.links_only(result, 'mardi:Q8') is result
