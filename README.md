# MaRDMO-LLM

Import of mathematical models from research papers with Claude: an add-on
of [MaRDMO](https://github.com/MaRDI4NFDI/MaRDMO-Plugin) (MaRDI4NFDI/MaRDMO-Plugin#319). It uses
only MaRDMO's public interface, the exchange format and `MaRDMO.services`;
MaRDMO itself knows nothing about LLMs.

Status: step 4 of MaRDI4NFDI/MaRDMO-Plugin#319, the pipeline as management commands and the
benchmark. The review page in the interview (step 5) comes later.

## How a paper is imported

| Pass | Does | Ends with |
|---|---|---|
| transcribe | the PDF to Markdown with page markers and LaTeX (kept by the paper's hash); for a model that cannot read PDFs, page by page from an image and the text layer of each page | the transcript |
| inventory | the models, formulas, quantities, tasks, … of the paper, with evidence | `submit_inventory` |
| match | searches the MaRDI Portal and Wikidata (MaRDMO's `search` and `item`; the paper by its DOI or arXiv ID) | `submit_matches` |
| relate | the documentation in the exchange format, with the provenance of every claim, written in parts into a draft (`put_items`, `remove_items`) | `finish_document` |
| check and repair | MaRDMO's checks, the JSON Schema, IDs no tool returned, claims without evidence go back (3 rounds); only the items that change are put again | `finish_document` |

- Every request after the transcription starts with the same tools,
  system prompt (role, [annotation guide](mardmo_llm/guide/annotation-guide.md),
  a worked example) and transcript, so this prefix is cached.
- The pipeline, not the model, verifies quotes against the transcript and
  rejects portal or Wikidata IDs that no tool returned.
- Every tool call is checked against its tool's schema before it runs, so a
  model behind an endpoint that does not enforce `strict` schemas gets its
  wrong calls back as errors, and nothing is done with them.
- The usage (tokens, cost at list price, time) is recorded per pass.
- Every result says which code made it: the add-on's version and git
  commit (and whether the checkout had changes), the installed MaRDMO and
  Anthropic SDK, and a fingerprint of the exchange schema.

## Commands

The add-on is a Django app: add `'mardmo_llm'` to `INSTALLED_APPS` of an
RDMO instance with MaRDMO.

```bash
# What it would cost (no API key needed)
python manage.py mardmo_llm_estimate paper.pdf --truth benchmark/truth

# One paper; --truth scores it, --owner writes it into a new project of that user
python manage.py mardmo_llm_extract paper.pdf --model claude-opus-5-5 --effort high \
    --truth benchmark/truth/white_2006.json --record runs/recordings

# The benchmark: papers × models × efforts, table in runs/benchmark.csv
python manage.py mardmo_llm_benchmark --papers ~/papers --truth benchmark/truth --neutral benchmark/neutral --out runs \
    --models claude-sonnet-5-5,claude-opus-5-5 --efforts medium,high --record runs/recordings

# Score kept results (again): after a change of the scorer, or results of a MaRDMO before 0.9.0
python manage.py mardmo_llm_score --out runs --truth benchmark/truth --neutral benchmark/neutral
```

Scoring needs MaRDMO 0.9.0 (`services.score`). With an older MaRDMO the
benchmark still runs and keeps its results unscored; `mardmo_llm_score`
scores them later with a newer one.

The API key is read from the environment (`ANTHROPIC_API_KEY`, or the
variable named by `api_key_env`); it is never a setting. `--record DIR` keeps every request and response;
`--replay DIR` runs again from them without the API (as MaRDMO's tests
replay the portal).

A recording holds the full transcript of the paper, so it falls under the
paper's copyright: keep recordings private. The results (documentation,
claims with short quotes, usage) can be published.

## Settings

```python
MARDMO_LLM = {
    'models': ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
    'default': 'claude-opus-5-5',
    'effort': 'high',
    'cache_dir': '/srv/rdmo/mardmo_llm',   # transcripts by the paper's hash
}
```

### Another endpoint

Any endpoint of the Messages API can stand in for the Claude API, for
example a LiteLLM gateway such as Inference @ Science Berlin at ZIB
(reachable from the ZIB network; no fees):

```python
MARDMO_LLM = {
    'base_url': 'https://llm.science-berlin.de',
    'api_key_env': 'KONRAD_API_KEY',
    'models': ['zib/konrad-1x'],
    'default': 'zib/konrad-1x',
    'transcribe': 'pages',          # the model cannot read PDFs
    'prices': {'zib/konrad-1x': {'input': 0, 'output': 0, 'cache_read': 0}},
}
```

- `transcribe: 'pages'` sends every page as an image with its text layer
  and needs poppler (`pdftoppm`, `pdftotext`, `pdfinfo`; Debian:
  `poppler-utils`). A page whose answer runs into `max_tokens` is tried
  once more with the effort `low`; `transcribe_effort` sets the effort of
  the transcription on its own.
- `prices` adds models without a list price (without it, their cost is
  reported as unknown).
- The pipeline sends one request at a time, which keeps within a gateway's
  limit of parallel requests; the SDK retries a refused request with
  backoff. A stream that breaks off (lost connection, overloaded server)
  is sent again after 10, 30 and 90 seconds.
- An answer of a pass that runs into `max_tokens` (thinking too long) is
  asked again one effort level lower, down to `low`; the run log says so.

## Runs in RDMO

A run started in RDMO (the front end follows) is a job: it takes 10–20
minutes, nobody waits for it, and the user gets an email with a link
when it is done or failed.

- **Where it runs:** in django-q's `qcluster` (`pip install
  mardmo-llm[queue]`), as rdmo-plugins-llm-views runs its calls. An
  instance that runs llm-views already needs nothing new. A run may take
  up to `timeout` seconds (default 3600); django-q hands a task out again
  after `Q_CLUSTER['retry']` seconds, so a run that is still alive is
  not started twice, and a run whose worker died (a restart) goes on
  from its recording. Where `qcluster` cannot run, `'runner': 'thread'`
  runs it in a thread of the web process; such a run has to be
  continued by hand after a restart.
- **One run per user** at a time (queued or running). The number of
  parallel runs of the site is django-q's `workers`; further runs wait in
  its queue, and the user sees their place in it.
- **Files:** each run is a folder in Django's default storage
  (`MEDIA_ROOT`), `mardmo_llm/projects/<project id>/<run id>/`: the PDF,
  the state, the recording of the answers so far (to continue without
  paying again) and the result. The recording and the PDF are deleted when
  the run is done or cancelled; the result is kept for 7 days. No tables.
- **Email:** with RDMO's email settings; the link needs the add-on's URLs:
  `path('mardmo-llm/', include('mardmo_llm.urls'))` in `config/urls.py`.
  The run's page is only for the user who started it.
- **Worked example:** the model sees the documentation of white_2006 as
  example (`'example': 'builtin'`, the one the guide was measured with);
  `example` can also be a path to another documentation, or `None`.

```python
MARDMO_LLM = {
    # … endpoint and models as above
    'runner': 'django-q',   # or 'thread'
    'timeout': 3600,
}
Q_CLUSTER = {               # shared with llm-views if it runs too
    'name': 'rdmo',
    'workers': 4,
    'timeout': 300,         # llm-views' own calls; a run sets its own timeout
    'retry': 4000,          # larger than the longest task (MARDMO_LLM['timeout'])
    'orm': 'default',
}
```

## Benchmark data

`benchmark/truth` holds the five documentations of MaRDMO's tests
(`tests/data/projects`) in the exchange format. The PDFs are not in the
repository. A paper's own documentation is never its worked example.
Two truths differ from MaRDMO's test data on purpose (guide 0.4): the LLM
documents only the paper it reads, so the cited publications of
tsoularis_2001 and chowdhury_2020 are left out, and their models are linked
from the paper itself. A task stands for a solution the paper plots or
tabulates, so tsoularis_2001 has no tasks for the Malthusian, Smith,
Gompertz and hyper-Gompertz curves.

`benchmark/neutral` lists, per paper, models the paper contains but its
truth leaves out (tsoularis_2001: the review's seven further growth
models). With `--neutral` they are set aside before scoring, together with
everything only they reach; the result names them (`set_aside`). They count
for nothing: neither as extras nor as missing.

## Tests

```bash
pip install -e .[dev]
pytest
```

The tests need neither RDMO nor a key: MaRDMO's services and Claude are
replaced by stand-ins (`tests/fakes.py`); Django runs with
`tests/settings.py` and django-q in sync mode.
