'''The parts of the pipeline: provenance, tools, usage, estimate, benchmark.'''
import csv
import json

import pytest

from mardmo_llm import lint, provenance
from mardmo_llm.benchmark import COLUMNS, as_example, builtin_example, papers, rescore, row, run_benchmark, run_name
from mardmo_llm.config import PRICES
from mardmo_llm.estimate import estimate, pdf_pages
from mardmo_llm.tools import Toolbox, all_tools
from mardmo_llm.usage import Ledger, Usage

from . import fakes

# Provenance

PAGES = provenance.pages(fakes.TRANSCRIPT)


def test_the_pages_of_a_transcript():
    assert sorted(PAGES) == [1, 2]
    assert 'carrying capacity' in PAGES[2]
    assert provenance.pages('no markers') == {1: 'no markers'}


@pytest.mark.parametrize('evidence, expected', [
    ({'page': 2, 'quote': 'where N is the population size'}, (True, 2)),
    # spacing, case and punctuation do not count
    ({'page': 2, 'quote': 'Where  N is the\npopulation-size'}, (True, 2)),
    # a quote over the page break, given with the first page
    ({'page': 1, 'quote': 'population growth. The population grows as'}, (True, 1)),
    # the right quote on the wrong page: verified, with the page it is on
    ({'page': 1, 'quote': 'where N is the population size'}, (True, 2)),
    ({'page': 2, 'quote': 'where N is the number of cells'}, (False, None)),
    # too short to prove anything
    ({'page': 2, 'quote': 'N is'}, (False, None)),
    (None, (False, None)),
])
def test_a_quote_is_verified_in_the_transcript(evidence, expected):
    assert provenance.verify(evidence, PAGES) == expected


def test_ligatures_and_accents_match_their_letters():
    assert provenance.verify({'page': 1, 'quote': 'the ﬁrst eﬀective Schrödinger term'},
                             {1: 'the first effective Schrodinger term'}) == (True, 1)


def test_what_is_wrong_with_claims():
    claims = [
        {'item': 'f1', 'key': 'Formula', 'basis': 'stated', 'evidence': None, 'reason': None},
        {'item': 'f1', 'key': 'Name', 'basis': 'inferred', 'evidence': None, 'reason': None},
        {'item': 'f1', 'key': 'Description', 'basis': 'stated', 'reason': None,
         'evidence': {'page': 1, 'locator': 'p. 1', 'quote': 'x' * 301}},
        {'item': 'q1', 'key': 'Name', 'basis': 'external', 'evidence': None, 'reason': None, 'verified': True},
    ]
    checked, problems = provenance.check_claims(claims, fakes.TRANSCRIPT)
    assert problems == ['f1 / Formula: a stated claim needs evidence (page, locator, quote).',
                        'f1 / Name: an inferred claim needs a reason.',
                        'f1 / Description: the quote is longer than 300 characters.']
    # the model cannot verify a claim itself
    assert [claim['verified'] for claim in checked] == [False, False, False, False]


def test_foreign_ids_in_items_answers_and_blocks():
    document = fakes.document('mardi:Q1')
    document['items'][0]['answers']['Research Field'] = [{'id': 'wikidata:Q42', 'text': 'x'}, 'mardi:Q2']
    assert provenance.foreign_ids(document, {'mardi:Q2'}) == ['mardi:Q1', 'wikidata:Q42']
    assert provenance.foreign_ids(fakes.document(), {fakes.TIME}) == []


# Tools

def test_the_tools():
    tools = all_tools(fakes.SCHEMA)
    names = [tool['name'] for tool in tools]
    assert names == ['finish_document', 'item', 'put_items', 'remove_items', 'search', 'submit_inventory',
                     'submit_matches']
    for tool in tools:
        if tool.get('strict'):
            schema = tool['input_schema']
            assert schema['additionalProperties'] is False
            assert sorted(schema['required']) == sorted(schema['properties'])
    search = next(tool for tool in tools if tool['name'] == 'search')
    assert search['input_schema']['properties']['section']['enum'] == [
        'Mathematical Model', 'Mathematical Formulation', 'Quantity']
    put = next(tool for tool in tools if tool['name'] == 'put_items')
    assert put['input_schema']['properties']['items'] is fakes.SCHEMA['properties']['items']


def test_the_toolbox_keeps_the_ids_the_tools_returned():
    toolbox = Toolbox(fakes.Services(), fakes.CATALOG)
    text, error = toolbox.run('search', {'section': 'Quantity', 'text': 'time'})
    assert not error and json.loads(text)['items'][0]['id'] == fakes.TIME
    assert toolbox.seen == {fakes.TIME} and toolbox.sections == {fakes.TIME: {'Quantity'}}
    assert toolbox.run('item', {'section': 'Quantity', 'id': 'mardi:Q1'}) == (
        "Error: 'mardi:Q1' is no item of the MaRDI Portal or Wikidata", True)
    assert toolbox.run('delete_everything', {}) == ("There is no tool 'delete_everything'.", True)


# Usage

def test_cost_by_the_list_price():
    response = {'input_tokens': 1_000_000, 'output_tokens': 100_000, 'cache_creation_input_tokens': 200_000,
                'cache_read_input_tokens': 2_000_000}
    usage = Usage()
    usage.add(response, price=PRICES['claude-opus-5-5'])
    # 4 + 2 + 0.2 × 4 × 1.25 + 2 × 0.2
    assert usage.cost() == pytest.approx(4 + 2 + 1.0 + 0.4)
    usage.add(response, price=None)   # a model without a price
    assert usage.cost() is None


def test_a_long_prompt_costs_more_on_haiku():
    usage = Usage()
    usage.add({'input_tokens': 10_000, 'cache_read_input_tokens': 90_000, 'output_tokens': 1_000},
              price=PRICES['claude-haiku-5-5'])
    short = (10_000 * 0.10 + 90_000 * 0.01 + 1_000 * 0.50) / 1e6
    assert usage.cost() == pytest.approx(short)
    # one token more in the prompt: the whole request at the long price
    usage.add({'input_tokens': 10_001, 'cache_read_input_tokens': 90_000, 'output_tokens': 1_000},
              price=PRICES['claude-haiku-5-5'])
    long = (10_001 * 0.50 + 90_000 * 0.05 + 1_000 * 2.50) / 1e6
    assert usage.cost() == pytest.approx(short + long)


def test_the_ledger():
    ledger = Ledger('claude-sonnet-5-5')
    ledger.record('match', {'input_tokens': 10, 'output_tokens': 5}, 1.5)
    ledger.record('match', {'input_tokens': 10, 'output_tokens': 5}, 0.5)
    ledger.record('relate', {'input_tokens': 1}, 1.0)
    total = ledger.as_dict()['total']
    assert (total['input_tokens'], total['output_tokens'], total['requests'], total['seconds']) == (21, 10, 3, 3.0)
    assert total['cost'] == pytest.approx((21 * 2 + 10 * 10) / 1e6)


# Estimate

def test_the_estimate(tmp_path):
    pdf = tmp_path / 'paper.pdf'
    pdf.write_bytes(b'%PDF /Type /Pages ' + b'/Type /Page ' * 12)
    assert pdf_pages(pdf) == 12
    guess = estimate(pdf, fakes.SCHEMA, 'high', items=40)
    assert guess.pages == 12 and guess.items == 40
    costs = [guess.cost(model) for model in ('claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5',
                                             'claude-fable-5-2')]
    assert 0 < costs[0] < costs[1] < costs[2] < costs[3]
    assert estimate(pdf, fakes.SCHEMA, 'low', items=40).output_tokens < guess.output_tokens


# Benchmark

def test_papers_need_a_pdf_and_a_truth(tmp_path):
    (tmp_path / 'pdf').mkdir()
    (tmp_path / 'truth').mkdir()
    for name in ('a', 'b'):
        (tmp_path / 'pdf' / f'{name}.pdf').write_bytes(b'%PDF')
    for name in ('b', 'c'):
        (tmp_path / 'truth' / f'{name}.json').write_text('{}')
    assert list(papers(tmp_path / 'pdf', tmp_path / 'truth')) == ['b']


def test_a_documentation_as_example_shows_portal_items_as_ids():
    small = {'items': [{'id': 'mardi:Q1', 'section': 'Quantity', 'answers': {'Name': 'time'}},
                       {'id': 'user:1', 'section': 'Quantity', 'answers': {'Name': 'size'}}]}
    assert as_example(small)['items'] == [{'id': 'mardi:Q1', 'section': 'Quantity'}, {**small['items'][1], 'id': 'q1'}]


def test_the_builtin_example_follows_the_guide():
    example = builtin_example()
    assert example['format'] == 'mardmo-documentation/1' and example['catalog'] == 'mardmo-model-catalog'
    assert not any(str(item['id']).startswith('user:') for item in example['items'])
    assert lint.errors(example) == [] and lint.questions(example) == []
    rows = [(block, row.get('MM2MF') or row.get('T2MF')) for item in example['items'] for block in
            ('model-to-formulation', 'task-to-formulation') for row in (item.get('blocks') or {}).get(block, [])]
    assert 'contains-definition' not in {role for _, role in rows}
    assert ('task-to-formulation', 'assumes') not in rows and ('model-to-formulation', 'assumes') in rows
    reused = [item for item in example['items'] if item['id'].startswith('mardi:') and 'answers' in item]
    assert reused == []


def test_the_benchmark_table(tmp_path):
    truth = tmp_path / 'p.json'
    truth.write_text(json.dumps(fakes.document()))
    total = {'f1': 0.9, 'precision': 1.0, 'recall': 0.8}
    score = {'items': {'total': total}, 'facts': {'total': total}, 'symbols': {'f1': 1.0},
             'texts': {'similarity': 0.7}, 'reuse': {'reused': 1, 'created': 0, 'missing': 0}}

    def extract(pdf, model, effort, paper, number):
        if number == 2:
            raise RuntimeError('rate limited')
        return {'document': fakes.document(), 'claims': fakes.CLAIMS, 'unresolved': [], 'seconds': 12.3,
                'usage': {'total': {'input_tokens': 1, 'cache_read_input_tokens': 2, 'output_tokens': 3, 'cost': 0.5}}}

    cases = [('p', 'p.pdf', truth, 'claude-opus-5-5', 'high', number) for number in (1, 2)]
    rows = run_benchmark(cases, extract, lambda extraction, expected: score, tmp_path / 'out', log=lambda text: None)
    assert rows[0]['items_f1'] == 0.9 and rows[0]['cost_usd'] == 0.5 and rows[0]['stated'] == 1
    assert rows[1]['error'] == 'RuntimeError: rate limited' and rows[1]['items_f1'] == ''
    with open(tmp_path / 'out' / 'benchmark.csv', encoding='utf-8') as file:
        written = list(csv.DictReader(file))
    assert [line['run'] for line in written] == ['1', '2'] and list(written[0]) == COLUMNS
    assert json.loads((tmp_path / 'out' / 'p.claude-opus-5-5.high.1.json').read_text())['score'] == score
    assert row('p', 'm', 'e', 1)['error'] == ''


def test_without_a_scorer_the_results_are_kept_and_scored_later(tmp_path):
    truth = tmp_path / 'truth' / 'p.json'
    truth.parent.mkdir()
    truth.write_text(json.dumps(fakes.document()))
    total = {'f1': 0.9, 'precision': 1.0, 'recall': 0.8}
    score = {'items': {'total': total}, 'facts': {'total': total}, 'symbols': {'f1': 1.0},
             'texts': {'similarity': 0.7}, 'reuse': {'reused': 1, 'created': 0, 'missing': 0}}

    def extract(pdf, model, effort, paper, number):
        if number == 2:
            raise RuntimeError('rate limited')
        return {'document': fakes.document(), 'claims': fakes.CLAIMS, 'unresolved': [], 'seconds': 1.0,
                'usage': {'total': {'input_tokens': 1, 'cache_read_input_tokens': 2, 'output_tokens': 3, 'cost': 0.5}}}

    cases = [('p', 'p.pdf', truth, 'claude-opus-5-5', 'high', number) for number in (1, 2)]
    out = tmp_path / 'out'
    rows = run_benchmark(cases, extract, None, out, log=lambda text: None)
    assert rows[0]['items_f1'] == '' and rows[0]['cost_usd'] == 0.5
    kept = out / 'p.claude-opus-5-5.high.1.json'
    assert 'score' not in json.loads(kept.read_text())

    rows = rescore(out, truth.parent, lambda extraction, expected: score, log=lambda text: None)
    assert rows[0]['items_f1'] == 0.9 and rows[0]['cost_usd'] == 0.5 and rows[0]['run'] == 1
    assert rows[1]['error'] == 'RuntimeError: rate limited'
    assert json.loads(kept.read_text())['score'] == score
    with open(out / 'benchmark.csv', encoding='utf-8') as file:
        assert [line['items_f1'] for line in csv.DictReader(file)] == ['0.9', '']


def test_a_gateway_model_name_fits_into_a_file_name(tmp_path):
    assert run_name('p', 'claude-opus-5-5', 'high', 1) == 'p.claude-opus-5-5.high.1'
    assert run_name('p', 'zib/konrad-1.3', 'high', 2) == 'p.zib_konrad-1_3.high.2'
    truth = tmp_path / 'truth' / 'p.json'
    truth.parent.mkdir()
    truth.write_text(json.dumps(fakes.document()))
    total = {'f1': 0.9, 'precision': 1.0, 'recall': 0.8}
    score = {'items': {'total': total}, 'facts': {'total': total}, 'symbols': {'f1': 1.0},
             'texts': {'similarity': 0.7}, 'reuse': {'reused': 1, 'created': 0, 'missing': 0}}

    def extract(pdf, model, effort, paper, number):
        return {'document': fakes.document(), 'claims': fakes.CLAIMS, 'unresolved': [], 'seconds': 1.0,
                'model': model, 'usage': {'total': {'input_tokens': 1, 'cache_read_input_tokens': 2,
                                                    'output_tokens': 3, 'cost': 0.0}}}

    out = tmp_path / 'out'
    rows = run_benchmark([('p', 'p.pdf', truth, 'zib/konrad-1.3', 'high', 1)], extract, None, out,
                         log=lambda text: None)
    assert rows[0]['error'] == '' and (out / 'p.zib_konrad-1_3.high.1.json').exists()
    rows = rescore(out, truth.parent, lambda extraction, expected: score, log=lambda text: None)
    assert rows[0]['model'] == 'zib/konrad-1.3' and rows[0]['items_f1'] == 0.9


def test_the_extract_command_shows_the_builtin_example_unless_told_otherwise(tmp_path):
    from mardmo_llm.management.commands.mardmo_llm_extract import worked_example
    assert worked_example('builtin') == builtin_example()
    assert worked_example('none') is None
    other = tmp_path / 'other.json'
    other.write_text('{"items": [{"id": "wikidata:Q1", "section": "Research Problem", "answers": {"Name": "x"}}]}')
    assert worked_example(str(other))['items'] == [{'id': 'wikidata:Q1', 'section': 'Research Problem'}]


@pytest.mark.parametrize('quote, page, verified', [
    ('$N = S + U_1 + U_2$', 1, True),
    ('N=S+U_1+U_2', 1, True),               # spaces and $ do not count
    ('N = S + U_1 - U_2', 1, False),        # another sign
    ('N = S + U_1 + U_2', 2, False),        # a short quote counts on its page only
    ('D = 10', 2, False),                   # a part of a longer number
    ('S + U_1', 1, True),
    ('N_0', 2, False),                      # too short to prove anything
    ('r(1 - x)', 2, True),                  # \left and \right do not count
])
def test_a_short_quote_is_compared_sign_by_sign(quote, page, verified):
    pages = {1: 'The population is $N = S + U_1 + U_2$, S', 2: r'$D = 100$ and $N_0$, so $r \left( 1 - x \right)$'}
    assert provenance.verify({'quote': quote, 'page': page}, pages) == (verified, page if verified else None)
