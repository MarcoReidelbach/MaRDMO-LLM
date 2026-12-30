'''The benchmark: papers × models × effort levels, each run scored against its ground truth.

A ground truth is a documentation of the paper in the exchange format,
documented by hand (the five test documentations of MaRDMO).  Every run
keeps its whole result (``<paper>.<model>.<effort>.<run>.json``) and a
row of the table (``benchmark.csv``): the scores of
``MaRDMO.services.score``, tokens, cost and time.  A MaRDMO without
``score`` (before 0.9.0) still runs the benchmark: the results are kept
unscored, and :func:`rescore` (``mardmo_llm_score``) scores them later.
With a directory of neutral lists (:mod:`mardmo_llm.neutral`), the
content of a paper that its truth leaves out is set aside before scoring.
'''
import csv
import json
import re
from importlib import resources
from pathlib import Path

from . import neutral
from .refs import own_refs

COLUMNS = [
    'paper', 'model', 'effort', 'run',
    'items_f1', 'items_precision', 'items_recall', 'facts_f1', 'facts_precision', 'facts_recall',
    'symbols_f1', 'texts', 'reused', 'created_anew', 'missing_portal',
    'claims', 'stated', 'stated_verified', 'unresolved',
    'input_tokens', 'cached_tokens', 'output_tokens', 'cost_usd', 'seconds', 'commit', 'error',
]


def run_name(paper, model, effort, number):
    '''The name of a run's result and recording: ``<paper>.<model>.<effort>.<run>``.

    A gateway's model names hold slashes and dots (``zib/konrad-1.3``), which
    would make folders or extra parts of the name: they become ``_``
    (``zib_konrad-1_3``).  The names of the Claude models stay as they are.
    '''
    return f'{paper}.{re.sub(r"[^A-Za-z0-9-]+", "_", model)}.{effort}.{number}'


def papers(papers_dir, truth_dir):
    '''The papers with a PDF in *papers_dir* and a ground truth (``<name>.json``) in *truth_dir*.

    Returns:
        ``{name: (pdf, truth)}``.
    '''
    found = {}
    for truth in sorted(Path(truth_dir).glob('*.json')):
        pdf = Path(papers_dir) / f'{truth.stem}.pdf'
        if pdf.exists():
            found[truth.stem] = (pdf, truth)
    return found


def row(paper, model, effort, number, result=None, score=None, error=None):
    '''The table row of one run.'''
    values = dict.fromkeys(COLUMNS, '')
    values.update(paper=paper, model=model, effort=effort, run=number, error=error or '')
    if score:
        for part in ('items', 'facts'):
            total = score[part]['total']
            values.update({f'{part}_f1': total['f1'], f'{part}_precision': total['precision'],
                           f'{part}_recall': total['recall']})
        reuse = score['reuse']
        values.update(symbols_f1=score['symbols']['f1'], texts=score['texts']['similarity'],
                      reused=reuse['reused'], created_anew=reuse['created'], missing_portal=reuse['missing'])
    if result:
        claims = result['claims']
        stated = [claim for claim in claims if claim.get('basis') == 'stated']
        usage = result['usage']['total']
        values.update(claims=len(claims), stated=len(stated),
                      stated_verified=sum(1 for claim in stated if claim.get('verified')),
                      unresolved=len(result['unresolved']), input_tokens=usage['input_tokens'],
                      cached_tokens=usage['cache_read_input_tokens'], output_tokens=usage['output_tokens'],
                      cost_usd=round(usage['cost'], 4) if usage['cost'] is not None else '',
                      seconds=round(result['seconds'], 1))
        made = result.get('code') or {}
        if made.get('commit'):
            values['commit'] = made['commit'][:12] + ('+' if made.get('modified') else '')
    return values


def scored(result, paper, truth_path, score, neutral_dir=None):
    '''The score of *result* against the truth at *truth_path*; the IDs set aside go to ``result['set_aside']``.'''
    document, removed = neutral.set_aside(result['document'], neutral.load(neutral_dir, paper))
    result.pop('set_aside', None)
    if removed:
        result['set_aside'] = removed
    return score(document, json.loads(Path(truth_path).read_text(encoding='utf-8')))


def run_benchmark(cases, extract, score, out_dir, log=print, neutral_dir=None):
    '''Run every case and write the results and the table to *out_dir*.

    Args:
        cases:   ``[(paper, pdf, truth_path, model, effort, number)]``.
        extract: A function ``(pdf, model, effort, paper, number) -> result`` (the pipeline).
        score:   A function ``(extraction, truth) -> score`` (``MaRDMO.services.score``),
                 or None: the results are kept unscored (:func:`rescore`).
        neutral_dir: The neutral lists (``<paper>.json``), or None.

    Returns:
        The rows of the table.
    '''
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for paper, pdf, truth_path, model, effort, number in cases:
        log(f'{paper} · {model} · {effort} · run {number}')
        try:
            result = extract(pdf, model, effort, paper, number)
            if score is not None:
                result['score'] = scored(result, paper, truth_path, score, neutral_dir)
            (out_dir / f'{run_name(paper, model, effort, number)}.json').write_text(
                json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
            rows.append(row(paper, model, effort, number, result, result.get('score')))
        except Exception as error:  # noqa: BLE001 - one failed run must not end the benchmark
            log(f'  failed: {error}')
            rows.append(row(paper, model, effort, number, error=f'{type(error).__name__}: {error}'))
        write_table(out_dir, rows)
    return rows


def write_table(out_dir, rows):
    with open(Path(out_dir) / 'benchmark.csv', 'w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def rescore(out_dir, truth_dir, score, log=print, neutral_dir=None):
    '''Score the kept results in *out_dir* again and write the table anew.

    Every ``<paper>.<model>.<effort>.<run>.json`` is scored against
    ``<truth_dir>/<paper>.json`` and keeps its new score; the failed runs
    of the old table stay in it.

    Returns:
        The rows of the table.
    '''
    out_dir = Path(out_dir)
    rows = []
    for path in sorted(out_dir.glob('*.json')):
        parts = path.stem.split('.')
        if len(parts) != 4:
            continue
        paper, __, effort, number = parts
        truth_path = Path(truth_dir) / f'{paper}.json'
        if not truth_path.exists():
            log(f'{path.name}: no ground truth, skipped')
            continue
        result = json.loads(path.read_text(encoding='utf-8'))
        result['score'] = scored(result, paper, truth_path, score, neutral_dir)
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
        # the model's own name is in the result (the file name has it made safe)
        rows.append(row(paper, result.get('model') or parts[1], effort, int(number), result, result['score']))
        log(f'{path.name}: items F1 {result["score"]["items"]["total"]["f1"]:.2f}')
    table = out_dir / 'benchmark.csv'
    if table.exists():
        with open(table, newline='', encoding='utf-8') as file:
            rows += [old for old in csv.DictReader(file) if old['error']]
    write_table(out_dir, rows)
    return rows


def as_example(document):
    '''*document* as the model should write it: items of the MaRDI Portal and Wikidata with ID and section only,
    items of the user's own with short refs (``m1``, ``q1``, …) in place of their ``user:`` IDs.'''
    document, __ = own_refs(document)
    items = []
    for item in document['items']:
        if str(item.get('id', '')).startswith(('mardi:', 'wikidata:')):
            items.append({'id': item['id'], 'section': item['section']})
        else:
            items.append(item)
    return {**document, 'items': items}


#: The worked example of the guide: a constructed paper (since guide 0.5.0), written as the model should write it.
BUILTIN_EXAMPLE = 'examples/harvested_fish_stock.json'


def builtin_example():
    '''The worked example of the guide, as it is (it already has short refs and reused items written as the guide
    says, so it does not go through :func:`as_example`).'''
    return json.loads(resources.files('mardmo_llm').joinpath(BUILTIN_EXAMPLE).read_text(encoding='utf-8'))
