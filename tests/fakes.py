'''Stand-ins for MaRDMO's services and for Claude, so that the pipeline runs without RDMO and without a key.'''
import json

CATALOG = 'mardmo-model-catalog'

SCHEMA = {
    'type': 'object',
    'properties': {
        'format': {'const': 'mardmo-documentation/1'},
        'catalog': {'const': CATALOG},
        'items': {'type': 'array', 'items': {'oneOf': [
            {'type': 'object',
             'properties': {'id': {'type': ['string', 'null']}, 'section': {'const': section},
                            'answers': {'type': 'object'}, 'blocks': {'type': 'object'}},
             'required': ['id', 'section'], 'additionalProperties': False}
            for section in ('Mathematical Model', 'Mathematical Formulation', 'Quantity', 'Publication')
        ]}},
    },
    'required': ['format', 'catalog', 'items'],
    'additionalProperties': False,
}

TRANSCRIPT = (
    '<!-- page 1 -->\n# Logistic growth\nWe study the logistic model of population growth.\n'
    '<!-- page 2 -->\nThe population grows as\n$$\\frac{dN}{dt} = rN\\left(1 - \\frac{N}{K}\\right) \\tag{1}$$\n'
    'where N is the population size and K the carrying capacity.\n'
)

TIME = 'mardi:Q6534304'

PUBLICATION = {'scheme': 'doi', 'identifier': '10.1000/xyz', 'id': 'new:doi:10.1000/xyz', 'title': 'Logistic growth',
               'source': 'new', 'failed': []}
'''The paper as the user named it (``paper.look_up``).'''

SYMBOLS = {'N': 'q1', 'r': 'q2', 'K': 'q3'}


class Services:
    '''The functions of ``MaRDMO.services`` the pipeline uses, with fixed answers.'''

    def __init__(self, problems=None, duplicates=None):
        self.checked = []
        self.problems = problems or (lambda document: [])
        self.duplicates = duplicates or (lambda document: [])

    def schema(self, catalog):
        return SCHEMA

    def search(self, catalog, section, text):
        if section == 'Publication' and text.startswith('doi:'):
            return {'items': [{'id': f'new:{text}', 'label': 'A paper', 'description': '', 'source': 'new'}],
                    'failed': []}
        if section == 'Quantity' and 'time' in text:
            return {'items': [{'id': TIME, 'label': 'time', 'description': 'physical quantity', 'source': 'mardi'}],
                    'failed': []}
        return {'items': [], 'failed': []}

    def item(self, catalog, section, identifier):
        if identifier != TIME:
            raise ValueError(f'{identifier!r} is no item of the MaRDI Portal or Wikidata')
        return {'format': 'mardmo-documentation/1', 'catalog': catalog,
                'items': [{'id': TIME, 'section': 'Quantity', 'answers': {'Name': 'time'}}]}

    def check(self, document):
        self.checked.append(document)
        return {'problems': self.problems(document), 'hints': [], 'duplicates': self.duplicates(document),
                'unreachable': None}


def text(value):
    return {'type': 'text', 'text': value}


def tool_use(number, name, arguments):
    return {'type': 'tool_use', 'id': f'toolu_{number:03d}', 'name': name, 'input': arguments}


def response(*content, stop='tool_use', usage=None):
    return {'content': list(content), 'stop_reason': stop, 'model': 'claude-opus-5-5',
            'usage': usage or {'input_tokens': 100, 'output_tokens': 50, 'cache_creation_input_tokens': 0,
                               'cache_read_input_tokens': 900}}


def document(quantity_id=TIME, publication=PUBLICATION['id']):
    return {
        'format': 'mardmo-documentation/1', 'catalog': CATALOG,
        'items': [
            {'id': 'm1', 'section': 'Mathematical Model',
             'answers': {'Name': 'logistic growth model'},
             'blocks': {'model-to-formulation': [{'MM2MF': 'contains-governing-equation', 'MFRelatant': ['f1']}]}},
            {'id': 'f1', 'section': 'Mathematical Formulation',
             'answers': {'Name': 'logistic equation', 'Formula': ['\\frac{dN}{dt} = rN(1-\\frac{N}{K})']},
             'blocks': {'element': [{'Element Symbol': symbol, 'Element Quantity': {'id': identifier}}
                                    for symbol, identifier in (('t', quantity_id), *SYMBOLS.items())]}},
            {'id': quantity_id, 'section': 'Quantity'},
            *({'id': identifier, 'section': 'Quantity', 'answers': {'Name': f'quantity {symbol}'}}
              for symbol, identifier in SYMBOLS.items()),
            {'id': publication, 'section': 'Publication', 'blocks': {'publication-to-entity': [
                {'P2ME': 'invents', 'ModelEntityRelatant': [{'id': 'm1'}]}]}},
        ],
    }


CLAIMS = [
    {'item': 'f1', 'key': 'Formula', 'basis': 'stated', 'reason': None,
     'evidence': {'page': 2, 'locator': 'Eq. (1)',
                  'quote': 'where N is the population size and K the carrying capacity'}},
    {'item': 'm1', 'key': 'Name', 'basis': 'inferred', 'evidence': None,
     'reason': 'The paper calls it the logistic model.'},
]


def pass_of(request):
    '''Which pass a request belongs to, from the instruction after the transcript.'''
    first = request['messages'][0]['content']
    if first[0].get('type') in ('document', 'image'):
        return 'transcribe'
    return first[1]['text'].split('"')[1]


def publication_of(request):
    '''The ID of the publication the relate pass is given.'''
    given = request['messages'][0]['content'][1]['text'].split('Publication:\n', 1)[1]
    return json.JSONDecoder().raw_decode(given)[0]['id']


USER_IDS = {'m1': 'user:m1', 'f1': 'user:11111111-0000-4000-8000-000000000001'}


def with_user_ids(value):
    '''*value* with made-up ``user:`` IDs in place of the refs m1 and f1, as a model may write them.'''
    if isinstance(value, dict):
        return {key: with_user_ids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [with_user_ids(item) for item in value]
    return USER_IDS.get(value, value) if isinstance(value, str) else value


def claude(foreign_first=False, refuse=None, silent=None, user_ids=False):
    '''A scripted Claude: transcribes, inventories, searches, relates (first with an invented ID if asked).

    With *user_ids* it writes its own items with made-up ``user:`` IDs.
    '''
    def script(request, number):
        name = pass_of(request)
        turn = len(request['messages'])
        if name == refuse:
            return {**response(stop='refusal'), 'stop_details': {'category': 'cyber'}}
        if name == 'transcribe':
            return response(text(TRANSCRIPT), stop='end_turn')
        if name == silent and turn == 1:
            return response(text('Here is what I found.'), stop='end_turn')
        if name == 'inventory':
            return response(tool_use(1, 'submit_inventory', {'items': [
                {'ref': 'm1', 'section': 'Mathematical Model', 'name': 'logistic growth model',
                 'description': 'population model', 'decision': 'own model of the paper',
                 'evidence': [CLAIMS[0]['evidence']]},
                {'ref': 'q1', 'section': 'Quantity', 'name': 'time', 'description': 'time',
                 'decision': 'symbol t of the model', 'evidence': []},
            ], 'not_items': [{'name': 'equilibrium N = K', 'reason': 'analysis', 'evidence': []}],
                'system': 'a growing population'}))
        if name == 'match':
            if turn == 1:
                return response(tool_use(2, 'search', {'section': 'Quantity', 'text': 'time'}))
            return response(tool_use(3, 'submit_matches', {'matches': [
                {'ref': 'm1', 'status': 'new', 'id': None, 'candidates': [], 'reason': 'not on the portal'},
                {'ref': 'q1', 'status': 'matched', 'id': TIME, 'candidates': [], 'reason': 'same quantity'},
            ]}))
        if name == 'relate':
            paper = publication_of(request)
            if turn == 1:
                # the whole documentation in two parts, then finished
                identifier = 'mardi:Q999999' if foreign_first else TIME
                items, claims = document(identifier, paper)['items'], CLAIMS
                if user_ids:
                    items, claims = with_user_ids(items), with_user_ids(claims)
                return response(tool_use(5, 'put_items', {'items': items[:1], 'claims': []}),
                                tool_use(6, 'put_items', {'items': items[1:], 'claims': claims}),
                                tool_use(7, 'finish_document', {}))
            if foreign_first == 'always':
                return response(tool_use(5 + turn, 'finish_document', {}))
            # a repair: only the items that change, and the invented one removed
            uses = [tool_use(5 + turn, 'put_items', {'items': document(publication=paper)['items'][1:], 'claims': []})]
            if foreign_first:
                uses.append(tool_use(6 + turn, 'remove_items', {'ids': ['mardi:Q999999']}))
            return response(*uses, tool_use(7 + turn, 'finish_document', {}))
        raise AssertionError(f'unexpected request {name} {turn}')
    return script


def pdf(*pages):
    '''A small PDF whose pages have the text lines given (a string with line breaks each), readable by poppler.'''
    objects = ['<< /Type /Catalog /Pages 2 0 R >>', '', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    kids = []
    for page in pages:
        lines = ''.join(f'({line}) Tj 0 -14 Td ' for line in page.replace('(', r'\(').replace(')', r'\)').splitlines())
        stream = f'BT /F1 10 Tf 40 780 Td {lines}ET'
        kids.append(f'{len(objects) + 1} 0 R')
        objects.append('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> '
                       f'/Contents {len(objects) + 2} 0 R >>')
        objects.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
    objects[1] = f'<< /Type /Pages /Kids [{" ".join(kids)}] /Count {len(kids)} >>'
    data, offsets = b'%PDF-1.4\n', []
    for number, content in enumerate(objects, 1):
        offsets.append(len(data))
        data += f'{number} 0 obj\n{content}\nendobj\n'.encode('latin-1')
    table = ''.join(f'{offset:010d} 00000 n \n' for offset in offsets)
    return data + (f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n'
                   f'<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF\n').encode()
