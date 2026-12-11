'''The tools Claude is given: MaRDMO's services, and one submit tool per pass.

The services (``MaRDMO.services`` or a stand-in with the same functions)
search the MaRDI Portal and Wikidata, fill in an item, look up a
publication and check a formula.  :class:`Toolbox` runs them and keeps
every item ID they returned: an ID in the result that no tool returned is
rejected (:func:`mardmo_llm.provenance.foreign_ids`), so the model cannot
invent one.

Every pass gets the same tools in the same order, so that the prefix of
the requests (tools, guide, schema, transcript) stays cached from pass
to pass; each pass is told which submit tool ends it.
'''
import json

PORTAL_PREFIXES = ('mardi:', 'wikidata:')

EVIDENCE = {
    'type': 'object',
    'description': 'Where the paper states it: the page (from the page markers), a locator such as '
                   '"Eq. (2)" or "Section 3.1", and a verbatim quote of at most 300 characters.',
    'properties': {
        'page': {'type': 'integer'},
        'locator': {'type': 'string'},
        'quote': {'type': 'string'},
    },
    'required': ['page', 'locator', 'quote'],
    'additionalProperties': False,
}


def sections_of(schema):
    '''The section titles of a document schema of MaRDMO (``services.schema``).'''
    variants = schema['properties']['items']['items']['oneOf']
    return [variant['properties']['section']['const'] for variant in variants]


def _strict(name, description, properties, required=None):
    return {
        'name': name,
        'description': description,
        'strict': True,
        'input_schema': {'type': 'object', 'properties': properties,
                         'required': list(required if required is not None else properties),
                         'additionalProperties': False},
    }


def service_tools(sections):
    '''The tools of MaRDMO's services.'''
    section = {'type': 'string', 'enum': list(sections)}
    return [
        _strict('check_tex', 'The TeX check of the MaRDI Portal for a formula: valid, invalid (with the '
                'message) or unverified. Use it for every formula before submitting it.',
                {'latex': {'type': 'string'}}),
        _strict('item', 'What MaRDMO fills in for an item of the MaRDI Portal or Wikidata (mardi:Q…, '
                'wikidata:Q…): its answers and the items it refers to, as a document. Use it to compare '
                'a candidate with the paper before reusing it.',
                {'section': section, 'id': {'type': 'string'}}),
        _strict('publication', 'A publication by its identifier with prefix: doi:10.…, arxiv:…, zbmath:…, '
                'zenodo:…. Returns the portal item, or a new publication (ID new:…) with its citation.',
                {'identifier': {'type': 'string'}}),
        _strict('search', 'The options MaRDMO offers for a section for a search text (the MaRDI Portal '
                'and Wikidata), with ID, label, description. Search before creating an item; search '
                'with the name and with synonyms.',
                {'section': section, 'text': {'type': 'string'}}),
    ]


def submit_tools(document_schema):
    '''The tools that end a pass, with its result.'''
    sections = sections_of(document_schema)
    candidate = {'type': 'object', 'properties': {'id': {'type': 'string'}, 'label': {'type': 'string'}},
                 'required': ['id', 'label'], 'additionalProperties': False}
    claim = {
        'type': 'object',
        'description': 'One claim of the document: an answer (key: its question title) or a row of a '
                       'block (key: the block name and the row number, "element #3") of an item.',
        'properties': {
            'item': {'type': 'string', 'description': 'The item ID as in the document.'},
            'key': {'type': 'string'},
            'basis': {'type': 'string', 'enum': ['stated', 'inferred', 'external']},
            'evidence': {'anyOf': [EVIDENCE, {'type': 'null'}]},
            'reason': {'type': ['string', 'null'], 'description': 'Why, for an inferred claim.'},
        },
        'required': ['item', 'key', 'basis', 'evidence', 'reason'],
        'additionalProperties': False,
    }
    return [
        {
            'name': 'submit_document',
            'description': 'Ends the relate pass (and each repair round): the documentation in MaRDMO\'s '
                           'exchange format, and the provenance of its claims.',
            'input_schema': {
                'type': 'object',
                'properties': {
                    'document': document_schema,
                    'claims': {'type': 'array', 'items': claim},
                },
                'required': ['document', 'claims'],
                'additionalProperties': False,
            },
        },
        _strict('submit_inventory', 'Ends the inventory pass: every item the paper documents, by section.', {
            'items': {'type': 'array', 'items': {
                'type': 'object',
                'properties': {
                    'ref': {'type': 'string', 'description': 'A short name of your own, unique in the run.'},
                    'section': {'type': 'string', 'enum': sections},
                    'name': {'type': 'string'},
                    'description': {'type': 'string'},
                    'evidence': {'type': 'array', 'items': EVIDENCE},
                },
                'required': ['ref', 'section', 'name', 'description', 'evidence'],
                'additionalProperties': False,
            }},
        }),
        _strict('submit_matches', 'Ends the match pass: for every item of the inventory, the portal or '
                'Wikidata item it is (matched), that it is new, or the candidates it could be (ambiguous).', {
            'matches': {'type': 'array', 'items': {
                'type': 'object',
                'properties': {
                    'ref': {'type': 'string'},
                    'status': {'type': 'string', 'enum': ['matched', 'new', 'ambiguous']},
                    'id': {'type': ['string', 'null']},
                    'candidates': {'type': 'array', 'items': candidate},
                    'reason': {'type': 'string'},
                },
                'required': ['ref', 'status', 'id', 'candidates', 'reason'],
                'additionalProperties': False,
            }},
        }),
    ]


def all_tools(document_schema):
    '''Every tool, sorted by name: the same list in every pass.'''
    tools = service_tools(sections_of(document_schema)) + submit_tools(document_schema)
    return sorted(tools, key=lambda tool: tool['name'])


SUBMIT_TOOLS = ('submit_document', 'submit_inventory', 'submit_matches')


class Toolbox:
    '''Runs the service tools for one documentation of *catalog*, and keeps the item IDs they returned.'''

    def __init__(self, services, catalog):
        self.services = services
        self.catalog = catalog
        self.seen = set()
        self.calls = []

    def _note(self, value):
        '''Keep every portal or Wikidata ID (and new: ID) in *value*.'''
        if isinstance(value, dict):
            for key, item in value.items():
                if key == 'id' and isinstance(item, str):
                    self.seen.add(item)
                else:
                    self._note(item)
        elif isinstance(value, list):
            for item in value:
                self._note(item)

    def run(self, name, arguments):
        '''The result of the tool *name* as text, and whether it is an error.'''
        self.calls.append({'tool': name, 'input': arguments})
        try:
            if name == 'search':
                result = self.services.search(self.catalog, arguments['section'], arguments['text'])
            elif name == 'item':
                result = self.services.item(self.catalog, arguments['section'], arguments['id'])
            elif name == 'publication':
                result = self.services.publication(arguments['identifier'], self.catalog)
            elif name == 'check_tex':
                result = self.services.check_tex(arguments['latex'])
            else:
                return f'There is no tool {name!r}.', True
        except (ValueError, KeyError) as error:
            return f'Error: {error}', True
        self._note(result)
        return json.dumps(result, ensure_ascii=False, sort_keys=True), False
