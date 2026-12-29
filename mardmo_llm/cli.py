'''What the management commands share: the choice of backend.'''
from pathlib import Path

from .backends import AnthropicBackend, RecordingBackend, ReplayBackend
from .config import settings


def add_backend_arguments(parser):
    parser.add_argument('--model', help='a model the site allows (MARDMO_LLM["models"])')
    parser.add_argument('--effort', help='low, medium, high, xhigh or max')
    parser.add_argument('--replay', metavar='DIR',
                        help='answer from the recordings in DIR instead of the API (no key needed)')
    parser.add_argument('--record', metavar='DIR', help='record every request and response to DIR')


def backend(options, name):
    '''The backend for the run *name* (its recording is ``<name>.json``).'''
    if options.get('replay'):
        return ReplayBackend(Path(options['replay']) / f'{name}.json')
    config = settings()
    api = AnthropicBackend(base_url=config.base_url, api_key_env=config.api_key_env, proxy=config.proxy)
    if options.get('record'):
        return RecordingBackend(api, Path(options['record']) / f'{name}.json')
    return api
