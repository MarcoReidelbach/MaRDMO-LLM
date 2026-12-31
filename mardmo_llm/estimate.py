'''What a run will cost, estimated before it runs, without the API.

A rough estimate from the size of the PDF and of the prompts; the first
benchmark runs replace these assumptions by measured numbers (the usage
of every pass is recorded).  With a key, ``count_tokens`` gives the exact
input of a request instead (:meth:`~mardmo_llm.backends.AnthropicBackend.count_tokens`).
'''
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import prompts
from .config import PRICES
from .review import requests_of
from .tools import all_tools

CHARS_PER_TOKEN = 3.5
'''Characters per token of English text, JSON and LaTeX (a rough mean).'''

PDF_PAGE_TOKENS = 2500
'''Input tokens of one PDF page: its text and its image.'''

TRANSCRIPT_PAGE_TOKENS = 900
'''Output tokens of one transcribed page (Markdown with LaTeX).'''

THINKING_FACTOR = {'low': 0.3, 'medium': 0.6, 'high': 1.0, 'xhigh': 1.6, 'max': 2.5}
'''Thinking tokens per output token, by effort (assumed).'''

TOOL_CALLS_PER_ITEM = 3
TOOL_RESULT_TOKENS = 1200
REQUESTS_PER_PASS = {'inventory': 1, 'match': 12, 'relate': 6}


def tokens(text):
    return int(len(text) / CHARS_PER_TOKEN) + 1


def pdf_pages(pdf):
    '''The pages of a PDF, counted in its bytes (``/Type /Page`` objects).'''
    return max(1, len(re.findall(rb'/Type\s*/Page(?![s\w])', Path(pdf).read_bytes())))


@dataclass
class Estimate:
    pages: int
    items: int
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    prompt_tokens: int = 0
    '''The prompt of a typical request; it decides the price tier of models that charge more for long prompts.'''

    def cost(self, model, price=None):
        '''US dollars with *price* (default: the list price of *model*); ``None`` if *model* has no price.'''
        price = price or PRICES.get(model)
        if price is None:
            return None
        price = price.tier(self.prompt_tokens)
        return (self.input_tokens * price.input + self.cached_tokens * price.cache_read
                + self.output_tokens * price.output) / 1e6


REVIEW_OUTPUT = 4000
'''Output tokens of a request of the review, without thinking (measured: 4,900 to 12,000 with it).'''


def estimate(pdf, schema, effort='high', example=None, items=None, review_passes=0):
    '''The tokens of a run on *pdf*: uncached input, cached input and output (with thinking).

    *items* is the number of items the paper documents (the five test
    documentations have 13 to 70); without it, five per page are assumed.
    *review_passes* is how often the documentation is reviewed (0: not).
    '''
    pages = pdf_pages(pdf)
    items = items or 5 * pages
    thinking = 1 + THINKING_FACTOR[effort]
    transcript = pages * TRANSCRIPT_PAGE_TOKENS
    system = ''.join(block['text'] for block in prompts.system_blocks(example))
    prefix = tokens(json.dumps(all_tools(schema))) + tokens(system) + transcript
    document = items * 350                      # an item of the exchange format with its claims
    match_context = items * TOOL_CALLS_PER_ITEM * TOOL_RESULT_TOKENS

    input_tokens = pages * PDF_PAGE_TOKENS          # the transcription reads the PDF once
    output_tokens = transcript * (1 + 0.2 * THINKING_FACTOR[effort])
    cached = 0
    for name, requests in REQUESTS_PER_PASS.items():
        # the prefix is written once per pass and read by every further request
        input_tokens += prefix if name == 'inventory' else 0
        cached += prefix * requests
    input_tokens += match_context + 3 * document        # tool results; the parts and repair rounds read the draft
    cached += match_context * REQUESTS_PER_PASS['match'] // 2
    # the document is written once, in parts; the repair rounds put about a third of it again (1.3 report: whole
    # resubmissions cost 15% of a run before)
    output_tokens += (items * 120 + items * TOOL_CALLS_PER_ITEM * 60 + 1.3 * document) * thinking
    if review_passes:
        # a quarter of the items are formulas, half of them quantities; each request reads the transcript
        requests = requests_of(items // 4, items // 2, review_passes)
        input_tokens += requests * (transcript + 8000) + review_passes * 3 * document
        output_tokens += requests * REVIEW_OUTPUT * thinking
    prompt = prefix + match_context // 2
    return Estimate(pages, items, int(input_tokens), int(cached), int(output_tokens), int(prompt))
