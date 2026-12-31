'''The requests of the passes, in the order that keeps them cached.

Every request of a run after the transcription starts the same way:
the tools (the same in every pass), the system prompt (the role, the
annotation guide, a worked example), then the transcript of the paper.
Only what follows differs: the pass's instruction with the results of
the passes before.  The breakpoints sit after the system prompt and after
the transcript, and the growing conversation of a pass is cached
automatically.
'''
import base64
import json
from importlib import resources

GUIDE_VERSION = '0.5.1'

ROLE = (
    'You document mathematical models from research papers in MaRDMO, the research data management '
    'plugin of the MaRDI Portal. You work in passes; each pass ends with its submit tool. Follow the '
    'annotation guide. Use the tools of MaRDMO to search the MaRDI Portal and Wikidata: every portal '
    'or Wikidata ID you write must have come from a tool in this run.'
)

TRANSCRIBE = (
    'Transcribe this paper to Markdown, completely and faithfully, as the basis for documenting its '
    'models. Rules:\n'
    '- Begin every page with a marker on its own line: <!-- page N --> (N = the page of the PDF, from 1).\n'
    '- Formulas in LaTeX: inline $…$, displayed $$…$$; keep the equation numbers of the paper as '
    '\\tag{…}.\n'
    '- Keep headings, tables (as Markdown tables), figure and table captions, footnotes, and the '
    'references list.\n'
    '- Do not summarise, correct or leave out anything; mark unreadable parts as [unreadable].\n'
    'Answer with the transcript only.'
)

TRANSCRIBE_PAGE = (
    'Transcribe page {number} of {pages} of this paper to Markdown, completely and faithfully, as the basis for '
    'documenting its models. The images are the page, in parts from top to bottom; they overlap a little: write what '
    'is in two of them once. In a page with columns, a column runs through all images before the next one starts. '
    'Below them is the text layer extracted from the PDF, which may be garbled (especially formulas) but helps with '
    'words, names and numbers. Rules:\n'
    '- Formulas in LaTeX, read from the images sign by sign, with every prime, hat, bar and index: inline $…$, '
    'displayed $$…$$; keep the equation numbers of the paper as \\tag{{…}}.\n'
    '- Copy a formula as printed, also where it looks wrong or writes a symbol differently from another formula of the '
    'paper: misprints are looked for later, in your transcript.\n'
    '- Keep headings, tables (as Markdown tables), figure and table captions, footnotes, and references.\n'
    '- Do not summarise, correct or leave out anything; mark unreadable parts as [unreadable]. Do not continue '
    'into the next page and do not add a page marker.\n'
    'Answer with the transcript of this page only.\n\n<text_layer>\n{text}\n</text_layer>'
)

PASSES = {
    'inventory': (
        'Pass "inventory". List every item the paper documents, in the sections of the schema, as the '
        'annotation guide says; section 1 of the guide says what is documented and what is not an item. '
        'Do not search yet. Work in this order:\n'
        '1. Models. Go through every system of formulas the paper writes down and decide what it is: a '
        'model of its own; another form of a model you already listed (a nondimensionalized or rescaled '
        'system, the same system in other variables), which is a formulation of that model; a '
        'specialized model, with the function form or the value it fixes; a step of a derivation or a '
        'result of the analysis; a model the paper only cites; or one it only proposes (discussion, future '
        'work). The last three are no items: list them under not_items with the reason.\n'
        '2. Figures and tables. Go through every figure and table and say what it shows: a solution of '
        'which model computed, plotted or tabulated, or a fit of which model to data. Each of these is a '
        'task or part of one. A figure of an analysis result, a schematic drawing or data of others is no task: '
        'list it under not_items.\n'
        '3. The rest. For every model: its formulas (governing equations, initial and boundary '
        'conditions, constraint conditions, also "all parameters are positive", the analytical '
        'solution), the quantities of all symbols with the defining formulas the paper gives for them, '
        'its research problem and field. The paper itself is no item: the import names the publication.\n'
        'Give each item a short ref of your own (m1, f1, q1, …), its name and description as the guide '
        'says, the decision (one sentence why it is this item: for a model, own model, other form of '
        'which model, or specialized model of which model with which form; for a task, which figure or '
        'table), and evidence for it. Say which real system the models describe (system); leave it empty '
        'if the paper has no model of a system, only a method such as a statistical test or a neural '
        'network. End with submit_inventory.'
    ),
    'match': (
        'Pass "match". For every item of the inventory below, search the MaRDI Portal and Wikidata '
        'with the search tool (by its name and synonyms), look at promising candidates with the item '
        'tool, and decide: matched (the same item, give its ID), new (no candidate has the same '
        'meaning), or ambiguous (give the candidates and say what speaks for each). End with '
        'submit_matches.\n\nInventory:\n{inventory}'
    ),
    'relate': (
        'Pass "relate". Write the documentation in MaRDMO\'s exchange format into the draft with '
        'put_items, in parts (for example one model with its formulations, quantities and tasks per '
        'call, then the rest): every item of the inventory, a matched portal item with its ID and '
        'section only (MaRDMO fills in its answers; to add to it, whole, as the guide says), a new item with '
        'a ref of yours as its ID and all its answers; the symbols of each formula; the relations with '
        'their assumptions; the tasks with their formulas and quantities; the publication. For an '
        'ambiguous item, choose the best candidate or create it new, and say why in a claim. Follow the '
        'guide for other forms of a model (formulations of the same model in the same role), function '
        'forms (a fixed law or form is a formulation that the equations using it contain; a form chosen '
        'for an open function is the assumption of a specialized model), systems (a system written as one '
        'block is the governing equation and contains its single equations), definitions (only as the '
        'defining formula of a quantity; never the role contains-definition) and assumptions (a model '
        'assumes what it rests on, never a function form). The publication is given below: write one item of '
        'the section Publication with its ID and only the block that links it to every model (and the tasks '
        'the paper introduces) with the verb the guide says; no name or other answer, and no other '
        'publication. '
        'Give the provenance of every answer and block row as claims. End with finish_document.\n\n'
        'Publication:\n{publication}\n\nInventory:\n{inventory}\n\nMatches:\n{matches}'
    ),
}

REPAIR = (
    'MaRDMO\'s checks found problems in the documentation. Correct the items concerned with put_items '
    '(each item again whole; only the items that change) or remove_items, then call finish_document '
    'again. A line that begins with "Question:" asks you to look again: change the item if the question '
    'shows a mistake, otherwise leave it as it is; a question is asked only once.\n{problems}'
)

REMIND = 'End this pass with the tool {tool}.'


def guide():
    '''The annotation guide (Markdown).'''
    return resources.files('mardmo_llm').joinpath('guide/annotation-guide.md').read_text(encoding='utf-8')


def question(name):
    '''A question of the review (:mod:`mardmo_llm.review`): delete, formulas, quantities, look.'''
    return resources.files('mardmo_llm').joinpath(f'guide/review-{name}.md').read_text(encoding='utf-8')


def system_blocks(example=None):
    '''The system prompt: the role, the guide and (if given) a worked example, cached after the last.'''
    blocks = [{'type': 'text', 'text': ROLE},
              {'type': 'text', 'text': f'<annotation_guide version="{GUIDE_VERSION}">\n{guide()}\n</annotation_guide>'}]
    if example is not None:
        blocks.append({'type': 'text', 'text': 'A worked example: a documentation of another paper, as it '
                       'should be.\n<example>\n' + json.dumps(example, ensure_ascii=False, sort_keys=True)
                       + '\n</example>'})
    blocks[-1]['cache_control'] = {'type': 'ephemeral'}
    return blocks


def base_request(model, effort, max_tokens):
    return {
        'model': model,
        'max_tokens': max_tokens,
        'thinking': {'type': 'adaptive'},
        'output_config': {'effort': effort},
    }


def transcribe_request(model, effort, max_tokens, pdf):
    '''The transcription: the PDF (a document block) and the instruction.'''
    return {
        **base_request(model, effort, max_tokens),
        'system': [{'type': 'text', 'text': ROLE}],
        'messages': [{'role': 'user', 'content': [pdf, {'type': 'text', 'text': TRANSCRIBE}]}],
    }


def page_request(model, effort, max_tokens, page, pages):
    '''The transcription of one page (:class:`~mardmo_llm.pages.Page`) of *pages*: its images and text layer.'''
    images = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png',
                                           'data': base64.standard_b64encode(png).decode('ascii')}}
              for png in page.images]
    text = TRANSCRIBE_PAGE.format(number=page.number, pages=pages, text=page.text.strip() or '(none)')
    return {
        **base_request(model, effort, max_tokens),
        'system': [{'type': 'text', 'text': ROLE}],
        'messages': [{'role': 'user', 'content': [*images, {'type': 'text', 'text': text}]}],
    }


def pass_request(name, model, effort, max_tokens, tools, transcript, example=None, **context):
    '''The first request of the pass *name*, with *context* (publication, inventory, matches) as JSON.'''
    values = {key: json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) for key, value in context.items()}
    return {
        **base_request(model, effort, max_tokens),
        'cache_control': {'type': 'ephemeral'},
        'tools': tools,
        'system': system_blocks(example),
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': f'<paper>\n{transcript}\n</paper>', 'cache_control': {'type': 'ephemeral'}},
            {'type': 'text', 'text': PASSES[name].format(**values)},
        ]}],
    }
