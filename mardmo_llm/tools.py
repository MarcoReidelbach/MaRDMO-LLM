'''The tools Claude is given: MaRDMO's services, one submit tool per pass, and the draft's tools.

The services (``MaRDMO.services`` or a stand-in with the same functions)
search the MaRDI Portal and Wikidata and fill in an item (not publications:
the user names the paper).  :class:`Toolbox` runs them and keeps
every item ID they returned: an ID in the result that no tool returned is
rejected (:func:`mardmo_llm.provenance.foreign_ids`), so the model cannot
invent one.

Every pass gets the same tools in the same order, so that the prefix of
the requests (tools, guide, schema, transcript) stays cached from pass
to pass; each pass is told which submit tool ends it.
'''
import copy
import json

import jsonschema

PORTAL_PREFIXES = ('mardi:', 'wikidata:')
PUBLICATION = 'publication'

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
    section = {'type': 'string', 'enum': [name for name in sections if name != PUBLICATION]}
    return [
        _strict('item', 'What MaRDMO fills in for an item of the MaRDI Portal or Wikidata (mardi:Q…, '
                'wikidata:Q…): its answers and the items it refers to, as a document. Use it to compare '
                'a candidate with the paper before reusing it, and to write a reused item whole when you add '
                'to it.',
                {'section': section, 'id': {'type': 'string'}}),
        _strict('search', 'The options MaRDMO offers for a section for a search text (the MaRDI Portal '
                'and Wikidata), with ID, label, description. Search before creating an item; search '
                'with the name and with synonyms.',
                {'section': section, 'text': {'type': 'string'}}),
    ]


def submit_tools(document_schema):
    '''The tools that end a pass, with its result, and those of the draft of the relate pass.'''
    sections = [name for name in sections_of(document_schema) if name != PUBLICATION]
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
            'name': 'finish_document',
            'description': 'Ends the relate pass (and each repair round): the draft is complete. MaRDMO\'s '
                           'checks then run on it; their problems come back as the result of this call.',
            'input_schema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        },
        {
            'name': 'put_items',
            'description': 'Puts items of the documentation (MaRDMO\'s exchange format) and the provenance of '
                           'their claims into the draft of the relate pass. Write the documentation in parts, '
                           'for example one model with its formulations, quantities and tasks per call, then the '
                           'research problems, fields and the publication. An item whose ID is in the draft '
                           'already replaces it: to correct an item, put it again whole. A call with a problem '
                           'is not taken at all.',
            'input_schema': {
                'type': 'object',
                'properties': {
                    'items': document_schema['properties']['items'],
                    'claims': {'type': 'array', 'items': claim},
                },
                'required': ['items', 'claims'],
                'additionalProperties': False,
            },
        },
        _strict('remove_items', 'Removes items, with their claims, from the draft of the relate pass.',
                {'ids': {'type': 'array', 'items': {'type': 'string'}}}),
        _strict('submit_inventory', 'Ends the inventory pass: every item the paper documents, by section, and '
                'what the paper has that is no item.', {
            'system': {'type': 'string', 'description': 'What the models describe, in a few words: the real system or '
                       'what a machine learning or statistical model computes; empty if the paper has no model.'},
            'items': {'type': 'array', 'items': {
                'type': 'object',
                'properties': {
                    'ref': {'type': 'string', 'description': 'A short name of your own, unique in the run.'},
                    'section': {'type': 'string', 'enum': sections},
                    'name': {'type': 'string'},
                    'description': {'type': 'string'},
                    'decision': {'type': 'string', 'description': 'One sentence why it is this item: for a model, '
                                 'own model, other form of which model, or specialized model of which model '
                                 'with which form; for a task, which figure or table.'},
                    'evidence': {'type': 'array', 'items': EVIDENCE},
                },
                'required': ['ref', 'section', 'name', 'description', 'decision', 'evidence'],
                'additionalProperties': False,
            }},
            'not_items': {'type': 'array', 'description': 'What the paper has that is no item (guide, section 1).',
                          'items': {
                'type': 'object',
                'properties': {
                    'name': {'type': 'string'},
                    'reason': {'type': 'string', 'enum': ['analysis', 'cited', 'other form', 'only proposed']},
                    'evidence': {'type': 'array', 'items': EVIDENCE},
                },
                'required': ['name', 'reason', 'evidence'],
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


def validators(tools):
    '''For every tool of *tools*, a function of a call's input that says what is wrong with it (``None``: valid).

    ``strict`` makes the Claude API keep to the schemas, but a gateway in
    front of another model may pass it on without effect: the input is
    checked here before a tool runs, so every endpoint gets the same
    guarantee.  The items of ``put_items`` are left to the draft, which
    checks each against the schema of its section with clearer messages.
    '''
    checks = {}
    for tool in tools:
        schema = copy.deepcopy(tool.get('input_schema') or {'type': 'object'})
        if tool['name'] == 'put_items':
            schema['properties']['items'] = {'type': 'array'}
        validator = jsonschema.Draft202012Validator(schema)

        def check(arguments, validator=validator):
            error = jsonschema.exceptions.best_match(validator.iter_errors(arguments))
            if error is None:
                return None
            where = '/'.join(map(str, error.absolute_path)) or 'the input'
            return f'{error.message} (at {where})'
        checks[tool['name']] = check
    return checks


SUBMIT_TOOLS = ('finish_document', 'submit_inventory', 'submit_matches')
DRAFT_TOOLS = ('put_items', 'remove_items')


class Toolbox:
    '''Runs the service tools for one documentation of *catalog*, and keeps the item IDs they returned.'''

    def __init__(self, services, catalog):
        self.services = services
        self.catalog = catalog
        self.seen = set()
        self.sections = {}
        self.calls = []

    def _found_as(self, items, section=None):
        '''Keep in which sections the tools gave an ID (the sections of :func:`wrong_sections`).'''
        for item in items or ():
            if isinstance(item, dict) and item.get('id') and (section or item.get('section')):
                self.sections.setdefault(item['id'], set()).add(section or item['section'])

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

    def wrong_sections(self, document):
        '''The portal and Wikidata items of *document* the tools gave for other sections only.

        Returns:
            ``[(id, section in the document, [sections the tools gave it for])]``.
        '''
        return [(item['id'], item['section'], sorted(self.sections[item['id']])) for item in document.get('items') or []
                if str(item.get('id')).startswith(PORTAL_PREFIXES)
                and item.get('section') not in self.sections.get(item['id'], {item.get('section')})]

    def run(self, name, arguments):
        '''The result of the tool *name* as text, and whether it is an error.'''
        self.calls.append({'tool': name, 'input': arguments})
        try:
            if name == 'search':
                result = self.services.search(self.catalog, arguments['section'], arguments['text'])
                self._found_as(result.get('items'), arguments['section'])
            elif name == 'item':
                result = self.services.item(self.catalog, arguments['section'], arguments['id'])
                self._found_as(result.get('items'))
            else:
                return f'There is no tool {name!r}.', True
        except (ValueError, KeyError) as error:
            return f'Error: {error}', True
        self._note(result)
        return json.dumps(result, ensure_ascii=False, sort_keys=True), False
