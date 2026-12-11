'''The benchmark: papers × models × effort levels, each run scored against its ground truth.

A ground truth is a documentation of the paper in the exchange format,
documented by hand (the five test documentations of MaRDMO).  Every run
keeps its whole result (``<paper>.<model>.<effort>.<run>.json``) and a
row of the table (``benchmark.csv``): the scores of
``MaRDMO.services.score``, tokens, cost and time.  A MaRDMO without
``score`` (before 0.9.0) still runs the benchmark: the results are kept
unscored, and :func:`rescore` (``mardmo_llm_score``) scores them later.
'''
import csv
import json
from pathlib import Path

COLUMNS = [
    'paper', 'model', 'effort', 'run',
    'items_f1', 'items_precision', 'items_recall', 'facts_f1', 'facts_precision', 'facts_recall',
    'symbols_f1', 'texts', 'reused', 'created_anew', 'missing_portal',
    'claims', 'stated', 'stated_verified', 'unresolved',
    'input_tokens', 'cached_tokens', 'output_tokens', 'cost_usd', 'seconds', 'commit', 'error',
]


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


def run_benchmark(cases, extract, score, out_dir, log=print):
    '''Run every case and write the results and the table to *out_dir*.

    Args:
        cases:   ``[(paper, pdf, truth_path, model, effort, number)]``.
        extract: A function ``(pdf, model, effort, paper, number) -> result`` (the pipeline).
        score:   A function ``(extraction, truth) -> score`` (``MaRDMO.services.score``),
                 or None: the results are kept unscored (:func:`rescore`).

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
            scored = None
            if score is not None:
                truth = json.loads(Path(truth_path).read_text(encoding='utf-8'))
                scored = score(result['document'], truth)
                result['score'] = scored
            (out_dir / f'{paper}.{model}.{effort}.{number}.json').write_text(
                json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
            rows.append(row(paper, model, effort, number, result, scored))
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


def rescore(out_dir, truth_dir, score, log=print):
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
        paper, model, effort, number = parts
        truth_path = Path(truth_dir) / f'{paper}.json'
        if not truth_path.exists():
            log(f'{path.name}: no ground truth, skipped')
            continue
        result = json.loads(path.read_text(encoding='utf-8'))
        result['score'] = score(result['document'], json.loads(truth_path.read_text(encoding='utf-8')))
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
        rows.append(row(paper, model, effort, int(number), result, result['score']))
        log(f'{path.name}: items F1 {result["score"]["items"]["total"]["f1"]:.2f}')
    table = out_dir / 'benchmark.csv'
    if table.exists():
        with open(table, newline='', encoding='utf-8') as file:
            rows += [old for old in csv.DictReader(file) if old['error']]
    write_table(out_dir, rows)
    return rows


def as_example(document):
    '''*document* as the model should write it: items of the MaRDI Portal and Wikidata with ID and section only.'''
    items = []
    for item in document['items']:
        if str(item.get('id', '')).startswith(('mardi:', 'wikidata:')):
            items.append({'id': item['id'], 'section': item['section']})
        else:
            items.append(item)
    return {**document, 'items': items}


def example_for(paper, truth_dir):
    '''The worked example for *paper*: the smallest other ground truth (never the paper's own).'''
    others = [path for path in Path(truth_dir).glob('*.json') if path.stem != paper]
    if not others:
        return None
    smallest = min(others, key=lambda path: path.stat().st_size)
    return as_example(json.loads(smallest.read_text(encoding='utf-8')))
