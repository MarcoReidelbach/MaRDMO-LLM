'''The documentation of the relate pass, written in parts.

The model does not hand in the documentation as one answer: it puts items
into a draft (``put_items``), as many calls as it likes, removes items
(``remove_items``), and ends the pass with ``finish_document``.  A repair
round then sends only the items that change.  This keeps every single
answer small (a large paper no longer runs into ``max_tokens``) and a
repair cheap (the document is not written again).

Every call is checked at once against the schema of the item's section,
and it is taken whole or not at all.
'''
import jsonschema


class Draft:
    '''The items and claims of a documentation of *schema* (``services.schema``), by item ID.'''

    def __init__(self, schema):
        properties = schema['properties']
        self.head = {key: value['const'] for key, value in properties.items() if 'const' in value}
        self.variants = {variant['properties']['section']['const']: variant
                         for variant in properties['items']['items']['oneOf']}
        self.items = {}
        self.claims = {}

    def _item_problem(self, number, item):
        if not isinstance(item, dict):
            return f'item {number}: an item is an object.'
        identifier = item.get('id')
        if not isinstance(identifier, str) or not identifier:
            return f'item {number}: give every item its ID (the portal or Wikidata ID, or a ref of yours).'
        variant = self.variants.get(item.get('section'))
        if variant is None:
            return f'{identifier}: {item.get("section")!r} is no section; the sections are {", ".join(self.variants)}.'
        try:
            jsonschema.validate(item, variant)
        except jsonschema.ValidationError as error:
            where = '/'.join(map(str, error.absolute_path)) or 'the item'
            return f'{identifier}: {error.message} (at {where}).'
        return None

    def put(self, arguments):
        '''Add the items and claims of *arguments*, or replace those with the same ID: ``(text, is_error)``.'''
        items = arguments.get('items') or []
        claims = arguments.get('claims') or []
        problems = [problem for number, item in enumerate(items, 1)
                    if (problem := self._item_problem(number, item))]
        known = set(self.items) | {item.get('id') for item in items if isinstance(item, dict)}
        for number, claim in enumerate(claims, 1):
            if not isinstance(claim, dict) or not isinstance(claim.get('key'), str):
                problems.append(f'claim {number}: a claim is an object with item, key, basis, evidence and reason.')
            elif claim.get('item') not in known:
                problems.append(f'claim {number}: {claim.get("item")!r} is no item of the draft or of this call.')
        if problems:
            return 'Nothing was put into the draft:\n' + '\n'.join(f'- {problem}' for problem in problems), True
        replaced = sum(1 for item in items if item['id'] in self.items)
        for item in items:
            self.items[item['id']] = item
        for claim in claims:
            self.claims[(claim['item'], claim['key'])] = claim
        return (f'{len(items)} items put ({replaced} of them replaced), {len(claims)} claims. The draft has '
                f'{len(self.items)} items. Call finish_document when it is complete.'), False

    def remove(self, arguments):
        '''Remove the items of *arguments* (``ids``) and their claims: ``(text, is_error)``.'''
        ids = arguments.get('ids') or []
        gone = [identifier for identifier in ids if self.items.pop(identifier, None) is not None]
        self.claims = {key: claim for key, claim in self.claims.items() if key[0] not in gone}
        unknown = [identifier for identifier in ids if identifier not in gone]
        text = f'{len(gone)} items removed. The draft has {len(self.items)} items.'
        if unknown:
            text += f' Not in the draft: {", ".join(unknown)}.'
        return text, False

    def result(self):
        '''The documentation and its claims: ``{'document', 'claims'}``.'''
        return {'document': {**self.head, 'items': list(self.items.values())},
                'claims': list(self.claims.values())}
