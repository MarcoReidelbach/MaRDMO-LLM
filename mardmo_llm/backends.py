'''Where a request goes: the Claude API (or another endpoint of the Messages API), or a recording of it.

A backend takes one Messages API request (a dict of the parameters of
``client.messages.stream``) and returns the response as a plain dict
(``content``, ``stop_reason``, ``usage``, ``model``).  The pipeline only
sees these dicts, so a run can be recorded once and replayed without an
API key (:class:`ReplayBackend`), as MaRDMO's tests replay the portal.
'''
import base64
import hashlib
import json
import os
import time
from concurrent import futures
from pathlib import Path


class BackendError(RuntimeError):
    '''A request that has no answer (not recorded, refused by the API, …).'''


def digest(request):
    '''A stable fingerprint of *request*: the large binary parts (a PDF) count by their hash.'''
    def shrink(value):
        if isinstance(value, dict):
            if value.get('type') == 'base64' and isinstance(value.get('data'), str):
                return {**value, 'data': hashlib.sha256(value['data'].encode()).hexdigest()}
            return {key: shrink(item) for key, item in value.items()}
        if isinstance(value, list):
            return [shrink(item) for item in value]
        return value
    text = json.dumps(shrink(request), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def make_client(base_url=None, api_key_env=None, proxy=None):
    '''An Anthropic SDK client: of the Claude API, or of the endpoint *base_url* with the key in *api_key_env*.

    Its requests go through *proxy*, if given, whatever the environment
    says; else through the environment's proxy (``HTTPS_PROXY``), if any.

    A gateway such as LiteLLM takes the key as a bearer token, so it is sent
    that way too.  The key is read from the environment, never from a setting.
    '''
    import anthropic

    options = {}
    if proxy is not None:
        try:
            options['http_client'] = anthropic.DefaultHttpxClient(proxy=proxy)
        except ImportError as error:
            raise BackendError("MARDMO_LLM['proxy'] is a SOCKS proxy: install socksio (pip install socksio)") from error
    if base_url is None and api_key_env is None:
        return anthropic.Anthropic(**options)
    variable = api_key_env or 'ANTHROPIC_API_KEY'
    key = os.environ.get(variable)
    if not key:
        raise BackendError(f'the environment variable {variable} with the key of {base_url or "the Claude API"} '
                           'is not set')
    return anthropic.Anthropic(base_url=base_url, api_key=key, default_headers={'Authorization': f'Bearer {key}'},
                               **options)


def finished(send, requests, workers):
    '''Send *requests* with at most *workers* at the same time: ``(number, response)`` as each is answered.

    Only *send* runs in other threads: the caller's code between two answers
    (and :func:`next` on *requests*, before each of them is sent) runs in its
    own.  An error is raised after the answers that were under way.
    '''
    waiting, running, error = enumerate(requests), {}, None
    with futures.ThreadPoolExecutor(max(1, workers)) as pool:
        while True:
            while error is None and len(running) < max(1, workers):
                try:
                    number, request = next(waiting)
                except StopIteration:
                    break
                except Exception as stop:           # noqa: BLE001 (raised below, after the answers under way)
                    error = stop
                    break
                running[pool.submit(send, request)] = number
            if not running:
                break
            for future in futures.wait(running, return_when=futures.FIRST_COMPLETED).done:
                number = running.pop(future)
                if future.exception() is None:
                    yield number, future.result()
                else:
                    error = error or future.exception()
    if error is not None:
        raise error


def send_all(backend, requests, workers=1):
    '''The responses to *requests*, in their order; at most *workers* are sent at the same time.

    A backend with a ``send_all`` of its own does it its way; one without
    (a recording, a script) answers them one after the other.
    '''
    own = getattr(backend, 'send_all', None)
    return own(requests, workers) if own else [backend.send(request) for request in requests]


PASSING = ('overloaded_error', 'api_error')


def _passing(error):
    '''Whether *error* of the SDK passes by itself: a lost connection, an overloaded or failing server.'''
    import anthropic

    if isinstance(error, anthropic.APIConnectionError):         # also a timeout
        return True
    if isinstance(error, anthropic.APIStatusError):
        detail = error.body.get('error') if isinstance(error.body, dict) else None
        kind = detail.get('type') if isinstance(detail, dict) else None
        return error.status_code >= 500 or kind in PASSING
    return False


class AnthropicBackend:
    '''The Messages API, by the Anthropic SDK: the Claude API, or the endpoint *base_url* (a gateway).

    Every request is streamed (long outputs, no HTTP timeout) and the final
    message is returned.  The SDK retries refused requests (rate limits,
    a gateway's limit of parallel requests) with backoff, but not a stream
    that breaks off once it runs: a lost connection or a passing error of
    the server (overloaded, 5xx, also as an error event in the stream) is
    sent again here after each wait of *waits* (seconds).  The usage of a
    broken attempt is not known and not booked.
    '''

    def __init__(self, client=None, base_url=None, api_key_env=None, waits=(10, 30, 90), proxy=None):
        self.client = client if client is not None else make_client(base_url, api_key_env, proxy)
        self.waits = tuple(waits)

    def send(self, request):
        for wait in (*self.waits, None):
            start = time.monotonic()
            try:
                with self.client.messages.stream(**request) as stream:
                    message = stream.get_final_message()
            except Exception as error:
                if wait is None or not _passing(error):
                    raise
                time.sleep(wait)
                continue
            response = message.to_dict()
            response['seconds'] = time.monotonic() - start
            return response

    def send_all(self, requests, workers=1):
        responses = dict(finished(self.send, requests, workers))
        return [responses[number] for number in range(len(requests))]

    def count_tokens(self, request):
        '''The input tokens of *request* (``messages.count_tokens``; free, but needs the key).'''
        fields = {key: request[key] for key in ('model', 'messages', 'system', 'tools', 'thinking') if key in request}
        return self.client.messages.count_tokens(**fields).input_tokens


class RecordingBackend:
    '''Sends through *inner* and writes every request and response to *path* (JSON).'''

    def __init__(self, inner, path):
        self.inner = inner
        self.path = Path(path)
        self.entries = []

    def send(self, request):
        response = self.inner.send(request)
        self.entries.append({'request': digest(request), 'response': response})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=1, ensure_ascii=False), encoding='utf-8')
        return response

    def send_all(self, requests, workers=1):
        responses = send_all(self.inner, requests, workers)
        self.entries += [{'request': digest(request), 'response': response}
                         for request, response in zip(requests, responses, strict=True)]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=1, ensure_ascii=False), encoding='utf-8')
        return responses


class ReplayBackend:
    '''Answers from a recording of :class:`RecordingBackend`; a request it does not hold is a BackendError.'''

    def __init__(self, path):
        self.responses = {}
        for entry in json.loads(Path(path).read_text(encoding='utf-8')):
            self.responses.setdefault(entry['request'], []).append(entry['response'])

    def send(self, request):
        key = digest(request)
        if not self.responses.get(key):
            raise BackendError('this request is not in the recording (the prompt, the guide or a tool changed?)')
        return self.responses[key].pop(0)


class Cancelled(RuntimeError):
    '''The run was cancelled: raised in place of the next request.'''


class ResumingBackend:
    '''Continues a run: answers from its recording while the requests are the same, then sends through *inner*.

    *store* keeps the recording between attempts (``load()`` gives its
    entries, ``save(entries)`` writes them) and says whether the run was
    cancelled (``cancelled()``), which is asked before every request.  The
    requests of a run come in a fixed order, so the recording is followed
    in that order; at the first request that differs (a portal search gave
    other results, the guide changed) the rest of the recording is dropped
    and every further request is sent and recorded.  A replayed answer is
    not paid again; its usage still counts in the run's ledger, as the
    run's cost.
    '''

    def __init__(self, inner, store):
        self.inner = inner
        self.store = store
        self.entries = list(store.load())
        self.position = 0
        self.live = False
        self.replayed = 0

    def send(self, request):
        if self.store.cancelled():
            raise Cancelled('the run was cancelled')
        key = digest(request)
        if not self.live and self.position < len(self.entries) and self.entries[self.position]['request'] == key:
            response = self.entries[self.position]['response']
            self.position += 1
            self.replayed += 1
            return response
        if not self.live:
            del self.entries[self.position:]
            self.live = True
        response = self.inner.send(request)
        self.entries.append({'request': key, 'response': response})
        self.store.save(self.entries)
        return response

    def send_all(self, requests, workers=1):
        '''The responses to *requests*, sent through *inner* at most *workers* at a time.

        Their answers are recorded as they come, so an interrupted batch
        goes on with the requests that have none (in any order: the same
        request may be in a batch several times).  The store is used by the
        calling thread only.
        '''
        keys, responses = [digest(request) for request in requests], {}
        while not self.live and self.position < len(self.entries) and len(responses) < len(keys):
            entry = self.entries[self.position]
            number = next((n for n, key in enumerate(keys) if n not in responses and key == entry['request']), None)
            if number is None:
                break
            responses[number] = entry['response']
            self.position += 1
            self.replayed += 1
        left = [number for number in range(len(keys)) if number not in responses]
        if left and not self.live:
            del self.entries[self.position:]
            self.live = True

        def asked():
            for number in left:
                if self.store.cancelled():
                    raise Cancelled('the run was cancelled')
                yield requests[number]

        for index, response in finished(self.inner.send, asked(), workers):
            responses[left[index]] = response
            self.entries.append({'request': keys[left[index]], 'response': response})
            self.store.save(self.entries)
        return [responses[number] for number in range(len(keys))]


class ScriptedBackend:
    '''Answers with *script*, a function of the request (and the number of the request), for tests.'''

    def __init__(self, script):
        self.script = script
        self.requests = []

    def send(self, request):
        self.requests.append(json.loads(json.dumps(request)))
        return self.script(request, len(self.requests))


def pdf_block(path):
    '''A document block of the PDF at *path* (sent as base64).'''
    data = base64.standard_b64encode(Path(path).read_bytes()).decode('ascii')
    return {'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': data}}
