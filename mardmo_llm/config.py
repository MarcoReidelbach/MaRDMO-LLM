'''The add-on's settings: endpoint, models, effort, prices, where transcripts are kept.

A site sets ``MARDMO_LLM`` in its Django settings; every key is optional::

    MARDMO_LLM = {
        'models': ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
        'default': 'claude-opus-5-5',
        'effort': 'high',
        'cache_dir': '/srv/rdmo/mardmo_llm',
    }

Another endpoint that speaks the Messages API (a LiteLLM gateway, such as
Inference @ Science Berlin at ZIB) is set with ``base_url`` and the name of
the environment variable that holds its key; a model that cannot read
PDFs transcribes the paper from its pages (``transcribe: 'pages'``)::

    MARDMO_LLM = {
        'base_url': 'https://llm.science-berlin.de',
        'api_key_env': 'KONRAD_API_KEY',
        'models': ['zib/konrad-1x'],
        'default': 'zib/konrad-1x',
        'transcribe': 'pages',
        'prices': {'zib/konrad-1x': {'input': 0, 'output': 0, 'cache_read': 0}},
    }

``proxy`` is the proxy of the requests to the language model only
(``'http://proxy.example.org:3128'``, ``'socks5h://localhost:1080'``); it
goes before ``HTTPS_PROXY`` and ``NO_PROXY``.  ``HTTPS_PROXY`` in the
environment covers MaRDMO's requests (portal, Wikidata, DOIs) as well.

The API key is never a setting: it is read from the server's environment
(``ANTHROPIC_API_KEY``, or the variable named by ``api_key_env``).

Runs started in RDMO (:mod:`mardmo_llm.jobs`) go to django-q's ``qcluster``;
``timeout`` is the time a run may take there, ``parallel`` how many run at
the same time (``None``: one less than django-q's workers, at least 1).  ``example`` is the worked example shown to the
model: ``'builtin'`` (the one the guide was measured with), a path to a
documentation (JSON), or ``None``.

The front end in RDMO takes PDFs up to ``max_size`` bytes.  ``charged``
``False`` marks the prices as estimates of a free endpoint (KONRAD's
listed prices): costs show as "estimated, not charged".  ``replay``, a
recording of :class:`~mardmo_llm.backends.RecordingBackend`, answers every
run from it, without a key (tests and demonstrations).

``review`` ``True`` lets the model check its own documentation at the end
(:mod:`mardmo_llm.review`): every check is made ``review_passes`` times, and
what most of them name counts; ``review_parallel`` is how many of its requests
are sent at the same time (mind the endpoint's limit: a site's runs come on
top, see ``parallel``).
'''
from dataclasses import dataclass, field
from urllib.parse import urlsplit

EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
TRANSCRIBE = ('pdf', 'pages')
'''How the paper is transcribed: from the PDF (a document block), or page by page from images and the text
layer of each page (for models that cannot read PDFs).'''
SOCKS = ('socks5', 'socks5h')
PROXIES = ('http', 'https', *SOCKS)
'''The kinds of proxies the client of the language model takes; ``socks5h`` also looks up host names there.'''

DEFAULTS = {
    'models': ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
    'default': 'claude-opus-5-5',
    'effort': 'high',
    'cache_dir': None,
    'max_tokens': 64000,
    'repair_rounds': 3,
    'tool_turns': 40,
    'base_url': None,
    'api_key_env': None,
    'proxy': None,
    'transcribe': 'pdf',
    'transcribe_effort': None,
    'prices': {},
    'timeout': 3600,
    'parallel': None,
    'example': 'builtin',
    'max_size': 20 * 2 ** 20,
    'charged': True,
    'replay': None,
    'review': False,
    'review_passes': 3,
    'review_parallel': 4,
}


@dataclass(frozen=True)
class Price:
    '''US dollars per million tokens.

    Some models charge more for a long prompt: *long* is the price of a
    request whose prompt (input, cache writes and cache reads together)
    has more than *long_from* tokens.
    '''

    input: float
    output: float
    cache_read: float
    cache_write_factor: float = 1.25
    '''A cache write (5 minutes) costs this times the input price.'''
    long: 'Price | None' = None
    long_from: int = 0

    def tier(self, prompt_tokens):
        '''The price of a request with *prompt_tokens* tokens in its prompt.'''
        return self.long if self.long and prompt_tokens > self.long_from else self

    def request(self, usage):
        '''US dollars of one response, from its ``usage`` (a dict as the API returns it).'''
        get = lambda key: int((usage or {}).get(key) or 0)  # noqa: E731
        written, read = get('cache_creation_input_tokens'), get('cache_read_input_tokens')
        price = self.tier(get('input_tokens') + written + read)
        return (get('input_tokens') * price.input + get('output_tokens') * price.output
                + written * price.input * price.cache_write_factor + read * price.cache_read) / 1e6


# Claude API list prices, December 2026 (per million tokens). Fable is not
# among the default models (the most expensive tier); a site may allow it.
PRICES = {
    'claude-opus-5-5': Price(input=4.0, output=20.0, cache_read=0.20),
    'claude-sonnet-5-5': Price(input=2.0, output=10.0, cache_read=0.10),
    # cache reads assumed at the usual 0.1 × input
    'claude-haiku-5-5': Price(input=0.10, output=0.50, cache_read=0.01,
                              long=Price(input=0.50, output=2.50, cache_read=0.05), long_from=100_000),
    'claude-fable-5-2': Price(input=8.0, output=40.0, cache_read=0.20),
}


@dataclass
class Settings:
    models: list = field(default_factory=lambda: list(DEFAULTS['models']))
    default: str = DEFAULTS['default']
    effort: str = DEFAULTS['effort']
    cache_dir: str | None = DEFAULTS['cache_dir']
    max_tokens: int = DEFAULTS['max_tokens']
    repair_rounds: int = DEFAULTS['repair_rounds']
    tool_turns: int = DEFAULTS['tool_turns']
    base_url: str | None = DEFAULTS['base_url']
    '''The endpoint of the Messages API; ``None``: the Claude API.'''
    api_key_env: str | None = DEFAULTS['api_key_env']
    '''The environment variable with the key; ``None``: ``ANTHROPIC_API_KEY``.'''
    proxy: str | None = DEFAULTS['proxy']
    '''The proxy of the requests to the language model, not of MaRDMO's; ``None``: as the environment says.'''
    transcribe: str = DEFAULTS['transcribe']
    transcribe_effort: str | None = DEFAULTS['transcribe_effort']
    '''The effort of the transcription; ``None``: the run's effort.'''
    prices: dict = field(default_factory=dict)
    '''Prices of further models (or other prices): ``{model: {'input': …, 'output': …, 'cache_read': …}}``.'''
    timeout: int = DEFAULTS['timeout']
    '''Seconds a run may take in django-q (its ``Q_CLUSTER['retry']`` must be larger).'''
    parallel: int | None = DEFAULTS['parallel']
    '''Runs at the same time; ``None``: one less than ``Q_CLUSTER['workers']`` (at least 1).'''
    example: str | None = DEFAULTS['example']
    '''The worked example: ``'builtin'``, a path to a documentation (JSON), or ``None``.'''
    max_size: int = DEFAULTS['max_size']
    '''The largest PDF the front end takes, in bytes.'''
    charged: bool = DEFAULTS['charged']
    '''Whether the costs are charged; ``False``: estimates at the site's prices of a free endpoint.'''
    replay: str | None = DEFAULTS['replay']
    '''A recording that answers every run (no key, no costs), for tests and demonstrations.'''
    review: bool = DEFAULTS['review']
    '''Whether the model reviews its documentation (:mod:`mardmo_llm.review`); more requests, off by default.'''
    review_passes: int = DEFAULTS['review_passes']
    '''How often every check of the review is made.'''
    review_parallel: int = DEFAULTS['review_parallel']
    '''Requests of the review at the same time.'''

    def __post_init__(self):
        if self.transcribe not in TRANSCRIBE:
            raise ValueError(f'{self.transcribe!r} is no way to transcribe ({", ".join(TRANSCRIBE)})')
        if self.proxy is not None and (urlsplit(self.proxy).scheme not in PROXIES or not urlsplit(self.proxy).hostname):
            # without the address: it may hold a password
            raise ValueError(f"'proxy' is no address of a proxy ({', '.join(f'{kind}://…' for kind in PROXIES)})")
        for name in ('review_passes', 'review_parallel'):
            if not isinstance(getattr(self, name), int) or getattr(self, name) < 1:
                raise ValueError(f'{name!r} must be a whole number of at least 1')
        if self.transcribe_effort is not None:
            self.effort_level(self.transcribe_effort)

    def price(self, model):
        '''The :class:`Price` of *model*: the site's, else the list price; ``None`` if unknown.'''
        if model in self.prices:
            values = dict(self.prices[model])
            if isinstance(values.get('long'), dict):
                values['long'] = Price(**values['long'])
            return Price(**values)
        return PRICES.get(model)

    def model(self, name=None):
        '''*name*, or the default model; a model the site does not allow is a ValueError.'''
        name = name or self.default
        if name not in self.models:
            raise ValueError(f'{name!r} is not among the allowed models {self.models}')
        return name

    def effort_level(self, level=None):
        level = level or self.effort
        if level not in EFFORTS:
            raise ValueError(f'{level!r} is no effort level ({", ".join(EFFORTS)})')
        return level


def settings(overrides=None):
    '''The settings: the defaults, the site's ``MARDMO_LLM`` (if Django is configured), then *overrides*.'''
    values = dict(DEFAULTS)
    try:
        from django.conf import settings as django_settings
        if django_settings.configured:
            values.update(getattr(django_settings, 'MARDMO_LLM', {}) or {})
    except ImportError:
        pass
    values.update(overrides or {})
    return Settings(**{key: values[key] for key in DEFAULTS})
