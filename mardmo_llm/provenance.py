'''Where the claims of a result come from, checked by the pipeline (not by the model).

- A ``stated`` claim is verified when its quote is in the transcript,
  on its page or the next (a quote may run over the page break); the
  model never sets ``verified`` itself.
- An ID of the MaRDI Portal or Wikidata in the result that no tool
  returned during the run is foreign: the model made it up.
'''
import re
import unicodedata

PAGE_MARKER = re.compile(r'<!--\s*page\s+(\d+)\s*-->')
PORTAL_ID = re.compile(r'^(mardi|wikidata):Q\d+$')
QUOTE_LIMIT = 300
#: Letters and digits a quote needs to be looked for anywhere; a shorter one is compared sign by sign.
LONG_QUOTE = 12
#: Signs a short quote needs; fewer prove nothing.
SHORT_QUOTE = 5
#: The share of new items with a quote below which the repair round asks for quotes, in documentations from this many
#: new items on.
QUOTED = 1 / 3
QUOTES_FROM = 10
#: What does not count when signs are compared: spaces, $ and the spacing and sizing commands of LaTeX.
_NO_SIGN = r'(?:[\s$]|\\[,;:!]|\\q?quad(?![a-zA-Z])|\\(?:left|right)(?![a-zA-Z]))'


def pages(transcript):
    '''The pages of a transcript with page markers (``<!-- page 3 -->``): ``{number: text}``.'''
    found = {}
    parts = PAGE_MARKER.split(transcript)
    # parts: text before the first marker, then number, text, number, text, …
    for number, text in zip(parts[1::2], parts[2::2], strict=True):
        found[int(number)] = found.get(int(number), '') + text
    if not found:
        found[1] = transcript
    return found


def normal(text):
    '''*text* for comparing quotes: letters and digits only, lower case, ligatures and accents resolved.'''
    text = unicodedata.normalize('NFKD', text).casefold()
    return ''.join(character for character in text if character.isalnum())


def has_signs(quote, text):
    '''Whether *quote* stands in *text* sign by sign (``N = S + U_1``), not as a part of a longer number or word.'''
    signs = re.sub(_NO_SIGN, '', quote)
    if len(signs) < SHORT_QUOTE:
        return False
    before = r'(?<![\w\\])' if signs[0].isalnum() else ''
    after = r'(?!\w)' if signs[-1].isalnum() else ''
    pattern = f'{_NO_SIGN}*'.join(re.escape(sign) for sign in signs)
    return re.search(f'{before}{pattern}{after}', text) is not None


def verify(evidence, transcript_pages):
    '''Whether the quote of *evidence* is in the transcript, and on which page: ``(verified, page)``.

    The quote is looked for on its page, then on every page (the page
    number of a quote found elsewhere is wrong, but the quote is the
    paper's), then across a page break.  The page returned is where the
    quote is (where it starts, across a break).  A quote shorter than 12
    characters (after :func:`normal`), often a formula, could be found by
    chance: it is looked for on its page only, with every sign.
    '''
    quote = normal((evidence or {}).get('quote') or '')
    page = (evidence or {}).get('page')
    if len(quote) < LONG_QUOTE:
        found = has_signs(evidence['quote'], transcript_pages.get(page, '')) if quote else False
        return found, page if found else None
    texts = {number: normal(text) for number, text in sorted(transcript_pages.items())}
    if quote in texts.get(page, ''):
        return True, page
    for number, text in texts.items():
        if quote in text:
            return True, number
    numbers = [page] + [number for number in texts if number != page]
    for number in numbers:
        if number in texts and number + 1 in texts and quote in texts[number] + texts[number + 1]:
            return True, number
    return False, None


def check_claims(claims, transcript):
    '''The claims with ``verified`` (and ``page_found``) set by the pipeline, and what is wrong with them.

    Returns:
        ``(claims, problems)``: *problems* are sentences for the repair
        round (a stated claim without evidence, an inferred one without a
        reason, a quote that is too long).
    '''
    transcript_pages = pages(transcript)
    checked, problems = [], []
    for claim in claims:
        claim = dict(claim)
        basis, evidence = claim.get('basis'), claim.get('evidence')
        claim['verified'] = False
        where = f'{claim.get("item")} / {claim.get("key")}'
        if basis == 'stated':
            if not evidence:
                problems.append(f'{where}: a stated claim needs evidence (page, locator, quote).')
            elif len(evidence.get('quote') or '') > QUOTE_LIMIT:
                problems.append(f'{where}: the quote is longer than {QUOTE_LIMIT} characters.')
            else:
                claim['verified'], claim['page_found'] = verify(evidence, transcript_pages)
        elif basis == 'inferred' and not claim.get('reason'):
            problems.append(f'{where}: an inferred claim needs a reason.')
        checked.append(claim)
    return checked, problems


def without_quotes(document, claims):
    '''The question for the repair round when hardly any new item of *document* has a quote, or ``None``.

    The user checks the import with the quotes.  In a long documentation a
    model may call everything inferred (KONRAD did so for a paper of 67 pages);
    in 72 runs before, 44 % of the new items or more had a quote.
    '''
    new = {item['id'] for item in document.get('items', [])
           if not PORTAL_ID.match(item['id']) and item.get('section') != 'Publication'}
    quoted = new & {claim.get('item') for claim in claims if claim.get('basis') == 'stated' and claim.get('evidence')}
    if len(new) < QUOTES_FROM or len(quoted) >= QUOTED * len(new):
        return None
    return (f'Question: only {len(quoted)} of the {len(new)} new items have a claim with a quote of the paper; the '
            'user needs the quotes to check the documentation. Where the paper says an answer or a relation (the '
            'inventory has quotes of its items), give its claim again as stated, with page, locator and a verbatim '
            'quote: put_items with an empty list of items and only these claims, in several calls. What you concluded '
            'yourself stays inferred.')


def references(value):
    '''Every item ID referred to in an answer or block value.'''
    if isinstance(value, dict):
        if 'id' in value and isinstance(value['id'], str):
            yield value['id']
        for key, item in value.items():
            if key != 'id':
                yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)
    elif isinstance(value, str) and PORTAL_ID.match(value):
        yield value


def foreign_ids(document, seen):
    '''The portal and Wikidata IDs of *document* that are not in *seen* (the IDs the tools returned), sorted.'''
    found = set()
    for item in document.get('items', []):
        found.add(item.get('id'))
        found.update(references(item.get('answers') or {}))
        found.update(references(item.get('blocks') or {}))
    return sorted(identifier for identifier in found
                  if isinstance(identifier, str) and PORTAL_ID.match(identifier) and identifier not in seen)
