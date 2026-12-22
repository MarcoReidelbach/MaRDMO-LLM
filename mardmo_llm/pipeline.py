'''The import of a paper: transcribe, inventory, match, relate, check and repair.

:func:`run` takes the PDF of a paper and returns the documentation in
MaRDMO's exchange format with the provenance of its claims and the usage
(tokens, cost, time) per pass.  It writes nothing into RDMO: the caller
decides (the management command writes it into a new project, the review
page will let the user choose).

*services* is ``MaRDMO.services`` (or a stand-in with its functions):
the pipeline uses ``schema``, ``search``, ``item`` and ``check``.
'''
import hashlib
import json
import time
from pathlib import Path

import jsonschema

from . import lint, pages, prompts
from .backends import pdf_block
from .config import settings as load_settings
from .draft import Draft
from .loop import PassError, run_pass
from .provenance import check_claims, foreign_ids
from .refs import own_refs
from .tools import Toolbox, all_tools
from .usage import Ledger
from .version import code


def paper_hash(pdf):
    return hashlib.sha256(Path(pdf).read_bytes()).hexdigest()


def _text(response):
    return '\n'.join(block['text'] for block in response.get('content', []) if block.get('type') == 'text')


def _transcribe_pdf(pdf, backend, ledger, model, effort, max_tokens):
    response = backend.send(prompts.transcribe_request(model, effort, max_tokens, pdf_block(pdf)))
    ledger.record('transcribe', response.get('usage'), response.get('seconds', 0.0))
    if response.get('stop_reason') == 'refusal':
        raise PassError('transcribe: the model declined.')
    if response.get('stop_reason') == 'max_tokens':
        raise PassError('transcribe: the transcript was cut off at max_tokens.')
    return _text(response)


def _transcribe_pages(pdf, backend, ledger, model, effort, max_tokens, read_pages, log):
    """The transcript page by page, each from its image and text layer, with the page markers set here.

    A page whose answer runs into ``max_tokens`` (a model that thinks too long
    on a page full of formulas) is tried once more with the effort ``low``.
    """
    try:
        found = read_pages(pdf)
    except pages.PagesError as error:
        raise PassError(f'transcribe: {error}') from error
    parts = []
    for page in found:
        log(f'transcribe page {page.number} of {len(found)}')
        for level in dict.fromkeys((effort, 'low')):
            response = backend.send(prompts.page_request(model, level, max_tokens, page, len(found)))
            ledger.record('transcribe', response.get('usage'), response.get('seconds', 0.0))
            if response.get('stop_reason') == 'refusal':
                raise PassError(f'transcribe: the model declined page {page.number}.')
            if response.get('stop_reason') != 'max_tokens':
                break
        else:
            raise PassError(f'transcribe: page {page.number} was cut off at max_tokens.')
        parts.append(f'<!-- page {page.number} -->\n{_text(response).strip()}\n')
    return '\n'.join(parts)


def transcribe(pdf, backend, ledger, model, effort, max_tokens, cache_dir=None, mode='pdf', read_pages=None,
               log=print):
    """The Markdown transcript of *pdf*, from *cache_dir* if it was made before (by the paper's hash and *mode*).

    *mode* ``pdf`` sends the PDF (a document block); ``pages`` sends every page
    as an image with its text layer (:mod:`mardmo_llm.pages`), for models that
    cannot read PDFs.
    """
    suffix = '.md' if mode == 'pdf' else f'.{mode}.md'
    cached = Path(cache_dir) / f'{paper_hash(pdf)}{suffix}' if cache_dir else None
    if cached and cached.exists():
        return cached.read_text(encoding='utf-8')
    if mode == 'pages':
        text = _transcribe_pages(pdf, backend, ledger, model, effort, max_tokens, read_pages or pages.read, log)
    else:
        text = _transcribe_pdf(pdf, backend, ledger, model, effort, max_tokens)
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(text, encoding='utf-8')
    return text


def _portal_twins(duplicates, toolbox):
    '''The Wikidata items of the document that are on the MaRDI Portal (MaRDMO's duplicate check), as problems.

    The portal item is the same item with its MathModDB answers (formulas,
    research problem), which MaRDMO fills in; its ID counts as returned by a
    tool.
    '''
    problems = []
    for duplicate in duplicates:
        item, portal = duplicate.get('item') or '', duplicate.get('portal') or ''
        if (duplicate.get('rule') == 'wikidata' and duplicate.get('action') == 'reuse'
                and item.startswith('wikidata:') and portal.startswith('mardi:')):
            toolbox.seen.add(portal)
            problems.append(f'{item} is on the MaRDI Portal as {portal}: use {portal} in its place (look at it '
                            'with the item tool), and change the references to it.')
    return problems


def _document_problems(services, schema, toolbox, transcript):
    '''The judge of the relate pass: what keeps a submitted documentation from being accepted.

    MaRDMO's problems and the errors of :mod:`mardmo_llm.lint` come back until
    they are corrected; each question of :mod:`mardmo_llm.lint` comes back once.
    '''
    asked = set()

    def judge(result):
        document, claims = result.get('document') or {}, result.get('claims') or []
        if not document.get('items'):
            return ['The draft has no items: write the documentation with put_items first.']
        try:
            jsonschema.validate(document, schema)
        except jsonschema.ValidationError as error:
            where = '/'.join(map(str, error.absolute_path))
            return [f'The document does not match the schema: {error.message} (at {where}).']
        problems = [f'{identifier} did not come from a tool in this run: search for the item and use an '
                    'ID the tools return, or create the item new.'
                    for identifier in foreign_ids(document, toolbox.seen)]
        found = services.check(document)
        for problem in found.get('problems', []):
            where = f'item {problem["item"]} ({problem["section"]}, {problem["field"]})' if problem.get('item') \
                else 'the documentation'
            problems.append(f'{where}: {problem["message"]}')
        problems += _portal_twins(found.get('duplicates', []), toolbox)
        problems += lint.errors(document, claims)
        __, claim_problems = check_claims(claims, transcript)
        new = [question for question in lint.questions(document) if question not in asked]
        asked.update(new)
        return problems + claim_problems + new
    return judge


def run(pdf, catalog, services, backend, model=None, effort=None, example=None, overrides=None, log=print,
        read_pages=None):
    '''Import the paper *pdf* as a documentation of *catalog* (``mardmo-model-catalog``).

    Returns:
        A dict: ``document`` (the exchange format), ``claims`` (with
        ``verified`` set by the pipeline), ``unresolved`` (problems left
        after the repair rounds), ``inventory``, ``matches``, ``usage``
        (per pass), ``tool_calls``, ``paper`` (the PDF's hash), ``model``,
        ``effort``, ``guide`` (its version), ``seconds``.
    '''
    config = load_settings(overrides)
    model, effort = config.model(model), config.effort_level(effort)
    start = time.monotonic()
    ledger = Ledger(model, config.price(model))
    schema = services.schema(catalog)
    tools = all_tools(schema)
    toolbox = Toolbox(services, catalog)

    log('transcribe')
    transcript = transcribe(pdf, backend, ledger, model, config.transcribe_effort or effort, config.max_tokens,
                            config.cache_dir, mode=config.transcribe, read_pages=read_pages, log=log)

    def request(name, **context):
        return prompts.pass_request(name, model, effort, config.max_tokens, tools, transcript, example, **context)

    log('inventory')
    inventory, __, __ = run_pass('inventory', request('inventory'), backend, toolbox, ledger,
                                 'submit_inventory', turns=config.tool_turns, log=log)
    log(f'match ({len(inventory.get("items", []))} items)')
    matches, __, __ = run_pass('match', request('match', inventory=inventory), backend, toolbox, ledger,
                               'submit_matches', turns=config.tool_turns, log=log)
    log('relate, check and repair')
    draft = Draft(schema)
    result, unresolved, __ = run_pass(
        'relate', request('relate', inventory=inventory, matches=matches), backend, toolbox, ledger,
        'finish_document', judge=_document_problems(services, schema, toolbox, transcript),
        rounds=config.repair_rounds, turns=config.tool_turns,
        local={'put_items': draft.put, 'remove_items': draft.remove}, collect=lambda _: draft.result(), log=log)
    document, claims = own_refs(result.get('document'), result.get('claims'))
    claims, __ = check_claims(claims, transcript)
    return {
        'document': document,
        'claims': claims,
        'unresolved': unresolved,
        'inventory': inventory,
        'matches': matches,
        'usage': ledger.as_dict(),
        'tool_calls': toolbox.calls,
        'paper': paper_hash(pdf),
        'model': model,
        'effort': effort,
        'endpoint': config.base_url or 'Claude API',
        'transcribed_from': config.transcribe,
        'guide': prompts.GUIDE_VERSION,
        'code': code(schema),
        'seconds': time.monotonic() - start,
    }


def _made_by(code):
    sha = (code.get('commit') or 'no commit')[:12]
    changed = ' with changes' if code.get('modified') else ''
    return (f'mardmo_llm {code.get("mardmo_llm")} ({sha}{changed}), MaRDMO {code.get("mardmo")}, '
            f'schema {code.get("schema")}')


def summary(result):
    '''A few lines on *result* for the command line.'''
    claims = result['claims']
    stated = [claim for claim in claims if claim.get('basis') == 'stated']
    usage = result['usage']['total']
    cost = f'${usage["cost"]:.2f}' if usage['cost'] is not None else 'unknown'
    lines = [
        f'{len(result["document"].get("items", []))} items, {len(claims)} claims '
        f'({len(stated)} stated, {sum(1 for claim in stated if claim["verified"])} of them verified)',
        f'{usage["input_tokens"]} input, {usage["cache_read_input_tokens"]} cached, '
        f'{usage["output_tokens"]} output tokens; {cost}; {result["seconds"]:.0f} s',
        _made_by(result.get('code') or {}),
    ]
    if result['unresolved']:
        first = json.dumps(result['unresolved'][:3], ensure_ascii=False)
        lines.append(f'{len(result["unresolved"])} problems left: {first}')
    return '\n'.join(lines)
