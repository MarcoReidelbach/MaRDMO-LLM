'''Tokens, cost and time of a run, per pass.'''
from dataclasses import asdict, dataclass, field

from .config import PRICES

USAGE_KEYS = ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')

LIST_PRICE = object()
'''The default of :class:`Ledger`'s price: the list price of its model (:data:`~mardmo_llm.config.PRICES`).'''


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    requests: int = 0
    seconds: float = 0.0
    dollars: float | None = 0.0
    '''The cost, priced response by response (a long prompt can cost more); ``None`` once a response had no price.'''

    def add(self, usage, seconds=0.0, price=None):
        '''Add the ``usage`` of one response (a dict as the API returns it), priced by *price* (``None``: unknown).'''
        for key in USAGE_KEYS:
            setattr(self, key, getattr(self, key) + int((usage or {}).get(key) or 0))
        self.requests += 1
        self.seconds += seconds
        self.dollars = None if price is None or self.dollars is None else self.dollars + price.request(usage)

    def cost(self):
        '''US dollars at the list price; ``None`` if a response was of a model without a price.'''
        return self.dollars


@dataclass
class Ledger:
    '''The usage of a run, by pass, priced by *price* (a site's price, see ``Settings.price``).'''

    model: str
    price: object = LIST_PRICE
    passes: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.price is LIST_PRICE:
            self.price = PRICES.get(self.model)

    def record(self, name, usage, seconds=0.0):
        self.passes.setdefault(name, Usage()).add(usage, seconds, self.price)

    def total(self):
        total = Usage()
        for usage in self.passes.values():
            for key in (*USAGE_KEYS, 'requests', 'seconds'):
                setattr(total, key, getattr(total, key) + getattr(usage, key))
            total.dollars = None if None in (total.dollars, usage.dollars) else total.dollars + usage.dollars
        return total

    def as_dict(self):
        rows = {name: {**asdict(usage), 'cost': usage.cost()} for name, usage in self.passes.items()}
        total = self.total()
        return {'model': self.model, 'passes': rows, 'total': {**asdict(total), 'cost': total.cost()}}
