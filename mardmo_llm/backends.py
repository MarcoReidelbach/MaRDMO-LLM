'''Where a request goes: the Claude API, or a recording of it.

A backend takes one Messages API request (a dict of the parameters of
``client.messages.stream``) and returns the response as a plain dict
(``content``, ``stop_reason``, ``usage``, ``model``).  The pipeline only
sees these dicts, so a run can be recorded once and replayed without an
API key (:class:`ReplayBackend`), as MaRDMO's tests replay the portal.
'''
import base64
import hashlib
import json
import time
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


class AnthropicBackend:
    '''The Claude API, by the Anthropic SDK; the key comes from the environment.

    Every request is streamed (long outputs, no HTTP timeout) and the final
    message is returned.
    '''

    def __init__(self, client=None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client = client

    def send(self, request):
        start = time.monotonic()
        with self.client.messages.stream(**request) as stream:
            message = stream.get_final_message()
        response = message.to_dict()
        response['seconds'] = time.monotonic() - start
        return response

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
