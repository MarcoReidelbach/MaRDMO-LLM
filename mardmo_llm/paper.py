'''The paper's publication: named by the user with its identifier, looked up, and compared with the PDF.

The user gives the identifier of the paper with the PDF (a DOI, an arXiv
ID, a zbMATH number or a Zenodo record, with its prefix as in MaRDMO's
publication question).  :func:`look_up` finds the publication (the item of
the MaRDI Portal or Wikidata, else a new publication) and its title;
:func:`compare` says whether the PDF is that paper: the identifier is
printed on its first page, or its title is.  Where neither is, the user
confirms the paper before the start.  No language model takes part.

The model gets the publication as it is and only links it to the models;
:func:`with_publication` makes sure of it in the finished result.
'''
import html
import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from .pages import PagesError, text_of
from .provenance import normal
from .refs import with_ids

logger = logging.getLogger(__name__)

SECTION = 'publication'

IDENTIFIER, TITLE = 'identifier', 'title'
'''What of the publication the PDF's first page shows.'''
DIFFERS, NO_TEXT, NO_TITLE = 'differs', 'no-text', 'no-title'
'''Why the PDF could not be recognised as the publication: the user confirms it.'''

SIMILAR = 0.8
'''The part of the title's words that must stand together on the first page.'''


# The identifier

def clean(text):
    '''``(scheme, identifier)`` of what the user typed, as MaRDMO writes it (a Zenodo record is its DOI).

    With its prefix (``doi:``, ``arxiv:``, ``zbmath:``, ``zenodo:``); without
    one only what clearly is an identifier by itself (a DOI, a link).

    Raises:
        ValidationError: with MaRDMO's message of what is wrong.
    '''
    from MaRDMO.components.validators import identifier_problem, other_identifier
    from MaRDMO.core.ids import publication_identifier
    typed = publication_identifier(text) or other_identifier(None, text)
    if typed is None:
        raise ValidationError(_('Enter the identifier with its prefix (doi:, arxiv:, zbmath: or zenodo:).'))
    problem = identifier_problem(*typed)
    if problem:
        raise ValidationError(problem)
    return typed


def text(publication):
    '''The identifier of *publication* as the user types it: ``arxiv:2301.01234``.'''
    return f'{publication["scheme"]}:{publication["identifier"]}'


# The publication

def look_up(scheme, identifier, services, catalog):
    '''The publication with the identifier: its item, or a new publication, and its title.

    Returns:
        ``{'scheme', 'identifier', 'id', 'title', 'source', 'failed'}``:
        *id* as MaRDMO's search gives it (``mardi:Q…``, ``wikidata:Q…``,
        ``new:<scheme>:…``), *title* ``''`` if none is known, *source* the
        prefix of the ID, *failed* the sources that did not answer: the
        publication may be there although it is new here
        (:func:`with_publication` asks them again).
    '''
    publication = {'scheme': scheme, 'identifier': identifier}
    option, failed = _search(publication, services, catalog)
    title = option.get('label') or ''
    if option['source'] == 'new' or re.fullmatch(r'Q\d+', title):
        title = title_of(scheme, identifier)
    return {**publication, 'id': option['id'], 'title': title, 'source': option['source'], 'failed': failed}


def _search(publication, services, catalog):
    new = {'id': f'new:{text(publication)}', 'label': '', 'source': 'new'}
    try:
        found = services.search(catalog, SECTION, text(publication))
    except requests.RequestException:
        logger.warning('mardmo_llm: no answer to the search of a publication', exc_info=True)
        return new, ['mardi', 'wikidata']
    return (found['items'] or [new])[0], found['failed']


def title_of(scheme, identifier):
    '''The title of a publication the portal and Wikidata do not have, from Crossref, DataCite or zbMATH, or ``''``.

    The title only: MaRDMO's whole citation (authors, journal) takes up to
    half a minute and is looked up when the result is imported.
    '''
    from MaRDMO.core.ids import arxiv_doi
    from MaRDMO.sources import citations
    if scheme == 'arxiv':
        requested = [(citations.get_datacite_data, arxiv_doi(identifier))]
    elif scheme == 'zbmath':
        requested = [(citations.get_zbmath_document, identifier)]
    else:
        requested = [(citations.get_crossref_data, identifier), (citations.get_datacite_data, identifier),
                     (citations.get_zbmath_data, identifier)]
    with ThreadPoolExecutor(len(requested)) as pool:
        answers = list(pool.map(lambda request: request[0](request[1]), requested))
    return next((title for title in map(_title, answers) if title), '')


def _title(answer):
    '''The title in the answer of Crossref, DataCite or zbMATH, or ``''`` (also for a failed request).'''
    if getattr(answer, 'status_code', None) != 200:
        return ''
    try:
        data = answer.json()
        if 'message' in data:                               # Crossref
            title = (data['message'].get('title') or [''])[0]
        elif 'data' in data:                                # DataCite
            title = (data['data']['attributes'].get('titles') or [{}])[0].get('title')
        else:                                               # zbMATH: a document, or the list of a search
            found = data.get('result') or {}
            found = found[0] if isinstance(found, list) else found
            title = (found.get('title') or {}).get('title')
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return ''
    title = ' '.join(html.unescape(re.sub(r'<[^>]+>', '', title or '')).split())
    return '' if title.startswith('zbMATH Open Web Interface contents unavailable') else title


# The PDF

def compare(pdf, publication):
    '''Whether the first page of *pdf* shows it is *publication*: one of the constants above.

    A printed identifier is enough; another one says nothing (the journal's
    version and the preprint have different ones), then the title decides.
    '''
    try:
        page = text_of(pdf, 1)
    except (PagesError, OSError):                           # a broken PDF; poppler is not installed
        page = ''
    if not normal(page):
        return NO_TEXT
    if printed(publication['scheme'], publication['identifier'], page):
        return IDENTIFIER
    if not publication['title']:
        return NO_TITLE
    return TITLE if has_title(publication['title'], page) else DIFFERS


def recognised(check):
    return check in (IDENTIFIER, TITLE)


def printed(scheme, identifier, page):
    '''Whether the identifier stands in the text *page*, whole (not as the beginning of a longer one).

    It may run over a line break; an arXiv ID may have its version.
    '''
    pattern = r'\s*'.join(re.escape(character) for character in identifier)
    version = r'(?:v\d+)?' if scheme == 'arxiv' else ''
    return re.search(rf'(?<![\w.]){pattern}{version}(?!\w|[-./()_:;]\w)', page, re.IGNORECASE) is not None


def _words(text):
    return [word for word in map(normal, re.split(r'[\s\-‐-―/]+', text)) if word]


def has_title(title, page):
    '''Whether *title* stands in the text *page*, nearly word for word (formulas and misprints may differ).'''
    if not normal(title):
        return False
    if normal(title) in normal(page):
        return True
    wanted, words = Counter(_words(title)), _words(page)
    size = sum(wanted.values())
    return any((wanted & Counter(words[start:start + size])).total() >= SIMILAR * size
               for start in range(max(1, len(words) - size + 1)))


# The result

def links_only(result, identifier):
    '''*result* without the answers the model wrote for the publication *identifier*, and without their claims.

    Its links stay.  MaRDMO fills in the rest, so the model is not asked to
    take the answers out.
    '''
    items, kept = [], None
    for item in result['document'].get('items', []):
        if item.get('id') == identifier and item.get('section') == SECTION and 'answers' in item:
            item, kept = {key: value for key, value in item.items() if key != 'answers'}, item.get('blocks') or {}
        items.append(item)
    if kept is None:
        return result
    claims = [claim for claim in result['claims']
              if claim.get('item') != identifier or (claim.get('key') or '').split(' #')[0] in kept]
    return {**result, 'document': {**result['document'], 'items': items}, 'claims': claims}


def with_publication(result, publication, services, catalog):
    '''*result* of the pipeline with the user's *publication* and no other.

    The relations to the models stay; the answers the model wrote for
    another publication go, with their claims, so that MaRDMO fills in the
    right ones.  If a source did not answer when the user named the paper,
    it is asked again.  Another publication is removed.
    '''
    identifier = publication['id']
    if publication.get('failed'):
        identifier = _search(publication, services, catalog)[0]['id']
    items = result['document'].get('items', [])
    found = [item for item in items if item.get('section') == SECTION]
    own = next((item for item in found if item['id'] in (identifier, publication['id'])), None)
    others = [item for item in found if item is not (own or found[0])]
    if others:
        gone = {item['id'] for item in others}
        items = [item for item in items if not any(item is other for other in others)]
        result = {**result, 'document': {**result['document'], 'items': items},
                  'claims': [claim for claim in result['claims'] if claim.get('item') not in gone]}
    if own and own['id'] == identifier:
        return result
    if not found:
        return {**result, 'document': {**result['document'], 'items': [*items, {'id': identifier, 'section': SECTION}]},
                'unresolved': [*result['unresolved'], 'The publication is not linked to the models of the paper.']}
    old = own or found[0]
    blocks = old.get('blocks') or {}
    logger.info('mardmo_llm: the publication %s is replaced by the one of the user', old['id'])
    replaced = {key: value for key, value in old.items() if key != 'answers'}
    items = with_ids([replaced if item is old else item for item in items], {old['id']: identifier})
    claims = [claim for claim in result['claims']
              if claim.get('item') != old['id'] or (claim.get('key') or '').split(' #')[0] in blocks]
    claims = [{**claim, 'item': identifier} if claim.get('item') == old['id'] else claim for claim in claims]
    return {**result, 'document': {**result['document'], 'items': items}, 'claims': claims}
