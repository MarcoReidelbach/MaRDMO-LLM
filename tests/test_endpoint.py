'''Another endpoint of the Messages API: its key, its prices, page-by-page transcription, inputs checked here.'''
import shutil
import struct
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import anthropic
import pytest

from mardmo_llm import backends, checks, cli, jobs, pages, pipeline
from mardmo_llm.backends import BackendError, ScriptedBackend
from mardmo_llm.config import Price, Settings
from mardmo_llm.estimate import Estimate
from mardmo_llm.loop import PassError, run_pass
from mardmo_llm.pages import Page, PagesError
from mardmo_llm.tools import Toolbox, all_tools, validators
from mardmo_llm.usage import Ledger

from . import fakes
from .test_pipeline import pdf  # noqa: F401  (fixture)

KONRAD = {'base_url': 'https://llm.example.org', 'api_key_env': 'TEST_LLM_KEY', 'models': ['zib/konrad-1x'],
          'default': 'zib/konrad-1x', 'prices': {'zib/konrad-1x': {'input': 0, 'output': 0, 'cache_read': 0}}}


# Settings

def test_the_settings_of_another_endpoint():
    config = Settings(**KONRAD)
    assert config.model() == 'zib/konrad-1x'
    assert config.price('zib/konrad-1x') == Price(input=0, output=0, cache_read=0)
    assert config.price('claude-opus-5-5').input == 4.0          # the list price stays
    assert config.price('unknown-model') is None
    long = Settings(prices={'m': {'input': 1, 'output': 2, 'cache_read': 0.1,
                                  'long': {'input': 2, 'output': 4, 'cache_read': 0.2}, 'long_from': 10}})
    assert long.price('m').tier(11).input == 2


@pytest.mark.parametrize('values', [{'transcribe': 'ocr'}, {'transcribe_effort': 'extreme'}])
def test_wrong_settings_are_refused(values):
    with pytest.raises(ValueError):
        Settings(**values)


def test_a_site_price_and_an_unknown_one():
    free = Ledger('zib/konrad-1x', Price(input=0, output=0, cache_read=0))
    free.record('match', {'input_tokens': 1000, 'output_tokens': 100})
    assert free.as_dict()['total']['cost'] == 0.0
    unknown = Ledger('zib/konrad-1x')                             # no list price
    unknown.record('match', {'input_tokens': 1000})
    assert unknown.as_dict()['total']['cost'] is None
    guess = Estimate(pages=1, items=1, input_tokens=10, cached_tokens=0, output_tokens=10)
    assert guess.cost('zib/konrad-1x') is None
    assert guess.cost('zib/konrad-1x', Price(input=1, output=1, cache_read=0)) == pytest.approx(20 / 1e6)


# The client

class Recorder:
    def __init__(self, **kwargs):
        Recorder.made = kwargs


def test_the_client_of_another_endpoint(monkeypatch):
    monkeypatch.setattr(anthropic, 'Anthropic', Recorder)
    monkeypatch.setenv('TEST_LLM_KEY', 'secret')
    backends.make_client('https://llm.example.org', 'TEST_LLM_KEY')
    assert Recorder.made == {'base_url': 'https://llm.example.org', 'api_key': 'secret',
                             'default_headers': {'Authorization': 'Bearer secret'}}
    backends.make_client()
    assert Recorder.made == {}                                    # the Claude API, key from ANTHROPIC_API_KEY


def test_a_missing_key_is_named(monkeypatch):
    monkeypatch.delenv('TEST_LLM_KEY', raising=False)
    with pytest.raises(BackendError, match='TEST_LLM_KEY with the key of https://llm.example.org is not set'):
        backends.make_client('https://llm.example.org', 'TEST_LLM_KEY')


def test_the_commands_use_the_endpoint_of_the_settings(monkeypatch):
    made = []
    monkeypatch.setattr(cli, 'settings', lambda: Settings(**KONRAD))
    monkeypatch.setattr(backends, 'make_client', lambda *args: made.append(args) or object())
    assert isinstance(cli.backend({}, 'run'), backends.AnthropicBackend)
    assert made == [('https://llm.example.org', 'TEST_LLM_KEY', None)]


# The proxy of the language model

@pytest.fixture
def proxy():
    '''A proxy that notes every request it gets and refuses it: ``(its address, [request line])``.'''
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(self.requestline)
            self.rfile.read(int(self.headers.get('Content-Length', 0)))
            self.send_response(400)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}', asked
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize('environment', [{}, {'HTTP_PROXY': 'http://127.0.0.1:9', 'NO_PROXY': 'llm.example.org'}])
def test_the_requests_go_through_the_proxy_of_the_settings(proxy, environment, monkeypatch):
    '''Also where the environment names another one, or none for this host.'''
    address, asked = proxy
    monkeypatch.setenv('TEST_LLM_KEY', 'secret')
    for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY'):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    config = Settings(**{**KONRAD, 'base_url': 'http://llm.example.org', 'proxy': address})
    monkeypatch.setattr(cli, 'settings', lambda: config)
    for backend in (cli.backend({}, 'run'), jobs.make_backend(config)):
        with pytest.raises(anthropic.BadRequestError):
            backend.send({'model': 'm', 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'x'}]})
    assert asked == ['POST http://llm.example.org/v1/messages HTTP/1.1'] * 2


def test_the_claude_api_through_a_proxy(monkeypatch):
    monkeypatch.setattr(anthropic, 'Anthropic', Recorder)
    monkeypatch.setattr(anthropic, 'DefaultHttpxClient', lambda **kwargs: kwargs)
    backends.make_client(proxy='http://proxy.example.org:3128')
    assert Recorder.made == {'http_client': {'proxy': 'http://proxy.example.org:3128'}}


def test_a_socks_proxy_without_its_package_is_named(monkeypatch):
    monkeypatch.setitem(sys.modules, 'socksio', None)
    with pytest.raises(BackendError, match='install socksio'):
        backends.make_client(proxy='socks5h://localhost:1080')


@pytest.mark.parametrize('address', ['proxy.example.org:3128', 'ftp://proxy.example.org', 'http://', ''])
def test_a_wrong_proxy_is_refused_without_showing_it(address):
    with pytest.raises(ValueError, match="'proxy' is no address of a proxy"):
        Settings(proxy=address)
    with pytest.raises(ValueError) as error:
        Settings(proxy='ftp://user:secret@proxy.example.org')
    assert 'secret' not in str(error.value)


NEEDS_SOCKSIO, NEEDS_PYSOCKS = 'mardmo_llm.W011', 'mardmo_llm.W012'
SOCKS = 'socks5h://user:secret@localhost:1080'


@pytest.mark.parametrize('setting, environment, installed, warned', [
    (SOCKS, {}, (), [NEEDS_SOCKSIO]),
    (SOCKS, {}, ('socksio',), []),
    (None, {'https': SOCKS}, (), [NEEDS_SOCKSIO, NEEDS_PYSOCKS]),
    (None, {'all': SOCKS}, ('socksio',), [NEEDS_PYSOCKS]),
    (None, {'https': SOCKS}, ('socksio', 'socks'), []),
    ('http://proxy.example.org:3128', {'https': SOCKS}, (), [NEEDS_PYSOCKS]),
    ('http://proxy.example.org:3128', {}, (), []),
    (None, {'https': 'http://proxy.example.org:3128'}, (), []),
    (None, {}, (), []),
])
def test_the_check_of_a_socks_proxy(monkeypatch, settings, setting, environment, installed, warned):
    settings.MARDMO_LLM = {'proxy': setting}
    monkeypatch.setattr(checks, 'getproxies', lambda: environment)
    monkeypatch.setattr(checks, 'find_spec', lambda name: name in installed or None)
    found = [warning for warning in checks.check_site(None) if warning.id in (NEEDS_SOCKSIO, NEEDS_PYSOCKS)]
    assert [warning.id for warning in found] == warned
    assert 'secret' not in str(found)


# Transcription page by page

PAGES = [Page(1, (b'\x89PNG one', b'\x89PNG one, below'), 'Logistic growth\nWe study'), Page(2, (b'\x89PNG two',), '')]


def paged_claude(cut_off=()):
    '''fakes.claude, but the transcription comes page by page; pages in *cut_off* run into max_tokens at first.'''
    inner = fakes.claude()

    def script(request, number):
        first = request['messages'][0]['content']
        if first[0]['type'] != 'image':
            return inner(request, number)
        page = 1 if 'page 1 of 2' in first[-1]['text'] else 2
        if page in cut_off and request['output_config']['effort'] != 'low':
            return fakes.response(stop='max_tokens')
        return fakes.response(fakes.text(fakes.TRANSCRIPT.split('<!-- page 2 -->\n')[page - 1]
                                         .replace('<!-- page 1 -->\n', '')), stop='end_turn')
    return script


def test_a_paper_transcribed_page_by_page(pdf):  # noqa: F811
    backend = ScriptedBackend(paged_claude())
    result = pipeline.run(pdf, fakes.CATALOG, fakes.Services(), backend, fakes.PUBLICATION,
                          overrides={**KONRAD, 'transcribe': 'pages'},
                          read_pages=lambda path: PAGES, log=lambda text: None)
    image, below, text = backend.requests[0]['messages'][0]['content']
    assert below['type'] == 'image' and below != image                # the parts of the page, from top to bottom
    assert image['type'] == 'image' and image['source']['media_type'] == 'image/png'
    assert 'page 1 of 2' in text['text'] and '<text_layer>\nLogistic growth\nWe study\n</text_layer>' in text['text']
    assert '<text_layer>\n(none)\n</text_layer>' in backend.requests[1]['messages'][0]['content'][-1]['text']
    # the page markers come from the pipeline: the quote on page 2 is verified there
    assert result['claims'][0]['verified'] is True and result['claims'][0]['page_found'] == 2
    assert result['usage']['passes']['transcribe']['requests'] == 2
    assert result['usage']['total']['cost'] == 0.0
    assert (result['endpoint'], result['transcribed_from'], result['model']) == (
        'https://llm.example.org', 'pages', 'zib/konrad-1x')
    paper = backend.requests[2]['messages'][0]['content'][0]['text']
    assert paper.startswith('<paper>\n<!-- page 1 -->\n# Logistic growth')
    assert '<!-- page 2 -->\nThe population' in paper


def test_a_page_cut_off_is_tried_again_with_low_effort(pdf):  # noqa: F811
    backend = ScriptedBackend(paged_claude(cut_off=(2,)))
    pipeline.transcribe(pdf, backend, Ledger('m'), 'm', 'high', 100, mode='pages', read_pages=lambda path: PAGES,
                        log=lambda text: None)
    assert [request['output_config']['effort'] for request in backend.requests] == ['high', 'high', 'low']


def test_a_page_cut_off_twice_stops_the_run(pdf):  # noqa: F811
    backend = ScriptedBackend(lambda request, number: fakes.response(stop='max_tokens'))
    with pytest.raises(PassError, match='page 1 was cut off at max_tokens'):
        pipeline.transcribe(pdf, backend, Ledger('m'), 'm', 'low', 100, mode='pages', read_pages=lambda path: PAGES,
                            log=lambda text: None)
    assert len(backend.requests) == 1                            # low already: no second try


def test_unreadable_pages_stop_the_run(pdf):  # noqa: F811
    def broken(path):
        raise PagesError('transcribing from pages needs poppler (pdftoppm not found)')
    with pytest.raises(PassError, match='transcribe: transcribing from pages needs poppler'):
        pipeline.transcribe(pdf, ScriptedBackend(None), Ledger('m'), 'm', 'low', 100, mode='pages',
                            read_pages=broken, log=lambda text: None)


def test_transcripts_are_kept_by_mode(pdf, tmp_path):  # noqa: F811
    backend = ScriptedBackend(paged_claude())
    first = pipeline.transcribe(pdf, backend, Ledger('m'), 'm', 'low', 100, cache_dir=tmp_path, mode='pages',
                                read_pages=lambda path: PAGES, log=lambda text: None)
    assert (tmp_path / f'{pipeline.paper_hash(pdf)}.pages-3.md').read_text(encoding='utf-8') == first
    again = pipeline.transcribe(pdf, backend, Ledger('m'), 'm', 'low', 100, cache_dir=tmp_path, mode='pages',
                                read_pages=lambda path: PAGES, log=lambda text: None)
    assert again == first and len(backend.requests) == 2


@pytest.mark.skipif(not all(shutil.which(tool) for tool in pages.TOOLS), reason='poppler is not installed')
def test_the_pages_of_a_real_pdf(tmp_path):
    def page(text):
        stream = f'BT /F1 12 Tf 50 750 Td ({text}) Tj ET'.encode()
        return stream
    streams = [page('First page: logistic growth'), page('Second page: carrying capacity')]
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>']
    for number in (5, 6):
        objects.append(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R '
                       b'/Resources << /Font << /F1 7 0 R >> >> >>' % number)
    objects += [b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream' for stream in streams]
    objects.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    data, offsets = b'%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    start = len(data)
    data += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    data += b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
    data += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start)
    path = tmp_path / 'two.pdf'
    path.write_bytes(data)
    found = pages.read(path, resolution=30)
    assert [page.number for page in found] == [1, 2]
    assert all(len(page.images) == pages.PARTS for page in found)
    sizes = [struct.unpack('>II', image[16:24]) for image in found[0].images]
    assert all(image.startswith(b'\x89PNG') for page in found for image in page.images)
    # 612 x 792 points at 30 dpi: a third of the height each, with the overlap (the first and last at one side only)
    assert [width for width, _ in sizes] == [255] * 3 and [height for _, height in sizes] == [123, 136, 123]
    assert 'logistic growth' in found[0].text and 'carrying capacity' in found[1].text


# Inputs checked here, not by the endpoint

def test_a_call_that_breaks_its_schema_is_sent_back_and_nothing_runs():
    services = fakes.Services()
    toolbox = Toolbox(services, fakes.CATALOG)
    bad = {'items': [{'ref': 'm1', 'section': 'Algorithm', 'name': 'x', 'description': 'y', 'decision': 'z',
                      'evidence': []}], 'not_items': [], 'system': ''}
    good = {'items': [{**bad['items'][0], 'section': 'mathematical-model'}], 'not_items': [], 'system': ''}
    answers = [[fakes.tool_use(1, 'search', {'section': 'quantity'}), fakes.tool_use(2, 'submit_inventory', bad)],
               [fakes.tool_use(3, 'submit_inventory', good)]]
    backend = ScriptedBackend(lambda request, number: fakes.response(*answers[number - 1]))
    request = {'tools': all_tools(fakes.SCHEMA), 'messages': [{'role': 'user', 'content': [fakes.text('Go.')]}]}
    result, problems, __ = run_pass('inventory', request, backend, toolbox, Ledger('m'), 'submit_inventory')
    assert result == good and problems == []
    search, submit = backend.requests[1]['messages'][-1]['content']
    assert search['is_error'] and search['content'] == (
        "The input of search does not match its schema: 'text' is a required property (at the input). Nothing was "
        'done; call search again with a valid input.')
    assert submit['is_error'] and "'Algorithm' is not one of" in submit['content']
    assert 'items/0/section' in submit['content']
    assert toolbox.calls == [{'tool': 'search', 'input': 'rejected: does not match the schema'},
                             {'tool': 'submit_inventory', 'input': 'rejected: does not match the schema'}]


def test_put_items_leaves_the_items_to_the_draft_but_checks_the_claims():
    check = validators(all_tools(fakes.SCHEMA))['put_items']
    assert check({'items': [{'any': 'thing'}], 'claims': []}) is None      # the draft checks the items
    problem = check({'items': [], 'claims': [{'item': 'm1', 'key': 'name', 'basis': 'guessed', 'evidence': None,
                                              'reason': None}]})
    assert "'guessed' is not one of" in problem and 'claims/0/basis' in problem
    assert validators(all_tools(fakes.SCHEMA))['finish_document']({}) is None


# A pass whose answer is cut off at max_tokens

GOOD = {'items': [{'ref': 'm1', 'section': 'mathematical-model', 'name': 'x', 'description': 'y', 'decision': 'z',
                   'evidence': []}], 'not_items': [], 'system': ''}


def _inventory(backend, effort, log=None):
    request = {'output_config': {'effort': effort}, 'tools': all_tools(fakes.SCHEMA),
               'messages': [{'role': 'user', 'content': [fakes.text('Go.')]}]}
    ledger = Ledger('m')
    result, __, __ = run_pass('inventory', request, backend, Toolbox(fakes.Services(), fakes.CATALOG), ledger,
                              'submit_inventory', log=log)
    return result, ledger


def test_a_pass_cut_off_is_asked_again_one_effort_lower():
    cut = {'high', 'medium'}
    backend = ScriptedBackend(lambda request, number: (
        fakes.response(stop='max_tokens') if request['output_config']['effort'] in cut
        else fakes.response(fakes.tool_use(number, 'submit_inventory', GOOD))))
    told = []
    result, ledger = _inventory(backend, 'high', told.append)
    assert result == GOOD
    assert [request['output_config']['effort'] for request in backend.requests] == ['high', 'medium', 'low']
    assert told == ['inventory: the answer was cut off at max_tokens, asked again with effort medium',
                    'inventory: the answer was cut off at max_tokens, asked again with effort low']
    assert ledger.as_dict()['passes']['inventory']['requests'] == 3          # every attempt is booked
    assert len(backend.requests[2]['messages']) == 1                         # the cut answers are not kept


def test_only_the_request_cut_off_is_lowered():
    answers = [fakes.response(stop='max_tokens'),
               fakes.response(fakes.tool_use(2, 'search', {'section': 'quantity', 'text': 'time'})),
               fakes.response(fakes.tool_use(3, 'submit_inventory', GOOD))]
    backend = ScriptedBackend(lambda request, number: answers[number - 1])
    _inventory(backend, 'high')
    assert [request['output_config']['effort'] for request in backend.requests] == ['high', 'medium', 'high']


def test_a_pass_cut_off_at_low_effort_stops_the_run():
    backend = ScriptedBackend(lambda request, number: fakes.response(stop='max_tokens'))
    with pytest.raises(PassError, match='inventory: the answer was cut off at max_tokens'):
        _inventory(backend, 'medium')
    assert [request['output_config']['effort'] for request in backend.requests] == ['medium', 'low']


# A stream that breaks off

class Message:
    def to_dict(self):
        return fakes.response(fakes.text('Done.'), stop='end_turn')


class Stream:
    def __init__(self, outcome):
        self.outcome = outcome

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Client:
    '''A client whose streams end as *outcomes* says, one after the other.'''
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0
        self.messages = self

    def stream(self, **request):
        self.calls += 1
        return Stream(self.outcomes.pop(0))


def _errors():
    import anthropic
    try:
        import httpx2 as httpx  # the HTTP library of the SDK from 2.22 on
    except ImportError:
        import httpx
    request = httpx.Request('POST', 'https://llm.example.org/v1/messages')
    broken = anthropic.APIConnectionError(message='peer closed connection', request=request)
    overloaded = anthropic.APIStatusError(       # an error event in a running stream: status 200
        'overloaded', response=httpx.Response(200, request=request),
        body={'type': 'error', 'error': {'type': 'overloaded_error', 'message': 'Overloaded'}})
    refused = anthropic.BadRequestError(
        'bad', response=httpx.Response(400, request=request),
        body={'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'bad'}})
    return broken, overloaded, refused


def test_a_broken_stream_is_sent_again(monkeypatch):
    waited = []
    monkeypatch.setattr(backends.time, 'sleep', waited.append)
    broken, overloaded, __ = _errors()
    client = Client(broken, overloaded, Message())
    response = backends.AnthropicBackend(client=client, waits=(1, 2, 3)).send({'model': 'm'})
    assert response['stop_reason'] == 'end_turn' and client.calls == 3 and waited == [1, 2]


def test_a_stream_that_keeps_breaking_and_a_refusal_are_raised(monkeypatch):
    import anthropic
    monkeypatch.setattr(backends.time, 'sleep', lambda seconds: None)
    broken, __, refused = _errors()
    client = Client(broken, broken, broken)
    with pytest.raises(anthropic.APIConnectionError):
        backends.AnthropicBackend(client=client, waits=(1, 2)).send({'model': 'm'})
    assert client.calls == 3
    client = Client(refused)
    with pytest.raises(anthropic.BadRequestError):
        backends.AnthropicBackend(client=client, waits=(1, 2)).send({'model': 'm'})
    assert client.calls == 1                                    # not passing: not sent again
