'''The add-on's settings: models, effort, prices, where transcripts are kept.

A site sets ``MARDMO_LLM`` in its Django settings; every key is optional::

    MARDMO_LLM = {
        'models': ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
        'default': 'claude-opus-5-5',
        'effort': 'high',
        'cache_dir': '/srv/rdmo/mardmo_llm',
    }

The API key is never a setting: the Anthropic SDK reads it from the
server's environment (``ANTHROPIC_API_KEY``).
'''
from dataclasses import dataclass, field

EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')

DEFAULTS = {
    'models': ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
    'default': 'claude-opus-5-5',
    'effort': 'high',
    'cache_dir': None,
    'max_tokens': 64000,
    'repair_rounds': 3,
    'tool_turns': 40,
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
