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
| transcribe | the PDF to Markdown with page markers and LaTeX (kept by the paper's hash); for a model that cannot read PDFs, page by page from images and the text layer of each page | the transcript |
| inventory | the models, formulas, quantities, tasks, … of the paper, with evidence and a one-sentence decision per item (own model, other form, specialized model; which figure or table a task comes from), what is no item (analysis, cited models, models only proposed), and the system the models describe (none: the user is told) | `submit_inventory` |
| match | searches the MaRDI Portal and Wikidata (MaRDMO's `search` and `item`; not for the paper, which the user names) | `submit_matches` |
| relate | the documentation in the exchange format, with the provenance of every claim, written in parts into a draft (`put_items`, `remove_items`) | `finish_document` |
| check and repair | MaRDMO's checks, the JSON Schema, IDs no tool returned, claims without evidence and the guide's own checks (`lint.py`: contains-definition, assumes on a task, self-relations, duplicate formulas, several formulas in one formulation, formulas and tasks nothing links to, symbols without quantity, "integer" without a quoted claim), an item used in another section than it was found for, and a publication that is not the user's or lacks a model go back (3 rounds); the guide's questions (definitions, plain contains, a task with an equation and its own solution, conditions a specialized model lacks or that have no symbol of the model, symbols missing in the list, properties that contradict the quantities, …) are asked once; only the items that change are put again | `finish_document` |
| review (off by default, see [The review](#the-review)) | the model compares the finished documentation with the paper: what does not belong in it, formulas that differ, wrong quantities | the user decides |

- Every request after the transcription starts with the same tools,
  system prompt (role, [annotation guide](mardmo_llm/guide/annotation-guide.md),
  a worked example) and transcript, so this prefix is cached.
- The pipeline, not the model, verifies quotes against the transcript and
  rejects portal or Wikidata IDs that no tool returned.
- Every tool call is checked against its tool's schema before it runs, so a
  model behind an endpoint that does not enforce `strict` schemas gets its
  wrong calls back as errors, and nothing is done with them.
- A pass has at most 40 requests (`tool_turns`). A documentation that was
  handed in before the limit is kept, with the problems still open listed;
  only a pass that handed in nothing fails.
- The usage (tokens, cost at list price, time) is recorded per pass.
- Every result says which code made it: the add-on's version and git
  commit (and whether the checkout had changes), the installed MaRDMO and
  Anthropic SDK, and a fingerprint of the exchange schema.

## The review

With `'review': True` in `MARDMO_LLM` the model checks its own result at the
end (`mardmo_llm/review.py`). Every check is made three times, and what at
least two of them name counts:

| Check | Finds | What happens |
|---|---|---|
| delete | results of the analysis, models only cited, tasks not computed, another form of a documented model | taken out at once; the run's page lists it with the reason and the quote, and every group (same reason, same page) has **"Restore"** |
| formulas | formulas that differ from the paper, or copy a misprint of it | a suggestion, after a second look at the images of the page (which of two versions is printed there, without saying which is the documentation's) |
| quantities | a wrong meaning, item, definition or property | a suggestion |

- What only a removed item used goes with it. A quantity that a formula still
  needs stays, and if no model would be left, nothing is removed.
- A model that is another form of a documented one is merged into that one:
  its formulas and links stay.
- A suggestion changes nothing until the user accepts it. A formula, or a
  property that is clearly named, is then changed (its provenance says so);
  other changes are listed in MaRDMO's import summary, to be made in the
  questionnaire, and so is every suggestion left undecided.
- The result keeps the whole documentation; the page makes the reviewed one
  from it and the user's decisions, so every decision can be taken back until
  the import.
- Measured with KONRAD on 48 documentations of 16 papers it was not developed
  on: 71 of 97 items that do not belong were found, 7 of 14 wrong formulas and
  44 of 115 wrong quantities. Half of the documentations have at most 3 or 4
  findings, the longest list has 29.
- It adds about 25 requests to a typical paper, `review_parallel` of them at
  the same time: 8.5 minutes with KONRAD for a paper that takes 24 to read.
  Raise `timeout` to 5400 seconds where the review is on (and
  `Q_CLUSTER['retry']` above it). `manage.py mardmo_llm_extract` keeps the findings in the
  result (`review`) and changes nothing.

```python
MARDMO_LLM = {
    # …
    'review': True,
    'review_passes': 3,      # how often every check is made
    'review_parallel': 4,    # its requests at the same time; mind the endpoint's limit, 'parallel' runs come on top
}
```

## Commands

The add-on is a Django app: add `'mardmo_llm'` to `INSTALLED_APPS` of an
RDMO 3 instance with MaRDMO 0.9.0 or later (MaRDMO 0.8.x on RDMO 2 is not
supported).

```bash
# What it would cost (no API key needed)
python manage.py mardmo_llm_estimate paper.pdf --truth benchmark/truth

# One paper; --truth scores it, --owner writes it into a new project of that user
python manage.py mardmo_llm_extract white_2006.pdf --identifier doi:10.1016/j.mbs.2006.10.008 \
    --model claude-opus-5-5 --effort high --truth benchmark/truth/white_2006.json \
    --record runs/recordings

# The benchmark: papers × models × efforts, table in runs/benchmark.csv
# (the papers' identifiers are in benchmark/identifiers.json, or in the file of --identifiers)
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

### A proxy for the language model

If the server reaches the language model only through a proxy, but the
MaRDI Portal and Wikidata directly, set the proxy here:

```python
MARDMO_LLM = {
    'proxy': 'http://proxy.example.org:3128',     # or 'socks5h://localhost:1080'
}
```

It is used for the requests to the language model only, and goes before
`HTTPS_PROXY` and `NO_PROXY`. `HTTPS_PROXY` in the environment of
`qcluster` covers MaRDMO's requests too (searches of the portal and
Wikidata, TeX checks, DOIs); use it if the server needs the proxy for
everything. A SOCKS proxy needs `pip install socksio` for the language model
and, in `HTTPS_PROXY`, `pip install PySocks` for MaRDMO's requests:
without PySocks a run ends without an error, but every item comes out as
new. `manage.py check` warns of both. `socks5h` looks up the host names at
the proxy, which an endpoint inside another network needs.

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

- `transcribe: 'pages'` sends every page as three images (its parts from
  top to bottom; a whole page loses small marks) with its text layer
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

## Import in RDMO

In an empty project of the model catalog, "Export / Import" lists
**"Paper (PDF)"**: the user uploads the paper, gives its identifier with
its prefix (`doi:…`, `arxiv:…`, `zbmath:…`, `zenodo:…`; a paper without
one cannot be imported) and chooses the model (if the site allows
several). The next page shows the publication found (on the MaRDI Portal,
on Wikidata, or new), the estimate and the note that the paper goes to
the provider. If the first page of the PDF shows neither the identifier
nor the title (compared as text, with poppler's `pdftotext`; without
poppler always), the user must confirm that it is the right paper; then
the run starts. The language model gets this publication and
only links it to the models; it searches for no other. If the portal or Wikidata did not answer, the
publication is looked up again at the end of the run. A PDF dropped on
RDMO's own upload is not taken. The run is a job: it takes 10–20
minutes, nobody waits for it, and the user gets an email with a link
when it is done or failed. The run's page (from the email, or again from
"Paper (PDF)" under "Export / Import") shows its state, offers cancel,
continue and discard, and, when it is done, **"Show summary"**: the
result goes to MaRDMO's import summary (`MaRDMO.documents.offer`), with
its checks, its job and its page of unfilled items. The summary shows the
items and how they connect (list and graph), and the run's claims at their
items: statements whose quote was not found in the paper's text, and
inferred ones. The claims go with the document as its provenance (who
made it with which model and guide, and on what each answer rests,
MaRDMO#359), so the project keeps them after the import. If the project got answers in the meantime, the
result can go into another empty project of the model catalog; until the
result was handed to the import, "Paper (PDF)" of its project still leads
to the run's page. The add-on writes nothing into a project itself. The
language model is talked to in English whatever the page's language
(that one is the language of the email).

Settings of the instance (besides `MARDMO_LLM` and `Q_CLUSTER` below):

```python
INSTALLED_APPS += ['mardmo_llm', 'django_q']
PROJECT_IMPORTS.update({'mardmo-llm-paper': 'mardmo_llm.imports.PaperImport'})
# config/urls.py: path('mardmo-llm/', include('mardmo_llm.urls')),
```

MaRDMO's JSON import must be enabled too (`mardmo-document` in
`PROJECT_IMPORTS`), since the result is
imported through it. `qcluster` runs as a service (`manage.py qcluster`)
with the same environment as the web server (the API key).

Neither MaRDMO nor the add-on has database tables of its own, but django-q
does: a site that did not use django-q before (for llm-views, for example)
runs `python manage.py migrate` once to create them. Once, when
installing, the admin also creates the nightly clean-up:

```bash
python manage.py mardmo_llm_schedule
```

`manage.py check` reports what a site misses: django-q (an error), the key,
`retry` against `timeout`, `pdftoppm` for `transcribe: 'pages'`, the URLs,
the import in `PROJECT_IMPORTS`; `manage.py check --database default`
also the missing schedule.

- **Where it runs:** in django-q's `qcluster` (installed with the add-on),
  as rdmo-plugins-llm-views runs its calls; `qcluster` is required. An
  instance that runs llm-views already needs nothing new. A run may take
  up to `timeout` seconds (default 3600); django-q hands a task out again
  after `Q_CLUSTER['retry']` seconds, so a run that is still alive is
  not started twice, and a run whose worker died (a restart) goes on
  from its recording.
- **One run per user** at a time (queued or running). At most `parallel`
  runs of the site run at the same time (default: one less than django-q's
  `workers`, at least 1), so that a worker stays free for llm-views, which
  shares them; further runs wait in the add-on's own queue, and the user
  sees their place in it.
- **Files:** each run is a folder in Django's default storage
  (`MEDIA_ROOT`), `mardmo_llm/projects/<project id>/<run id>/`: the PDF,
  the state, the recording of the answers so far (to continue without
  paying again) and the result. The recording and the PDF are deleted when
  the run is done or cancelled; the whole folder when MaRDMO imported the
  result (its signal `document_imported`). No tables.
- **Clean-up:** the django-q schedule `mardmo_llm clean up` (of
  `manage.py mardmo_llm_schedule`, nothing creates it by itself) runs
  every night at 3:00 server time (an admin can move it under "Scheduled
  tasks" in Django's admin). It deletes results and ended runs 7 days
  after they finished, and the runs of deleted projects that are not
  running. A running or queued run of a deleted project stops before its
  next request, at once. No email: an old link to the run says that its
  project was deleted. It works the same when the project is deleted on
  another site of a multisite instance, where the add-on may not run: the
  add-on asks whether the project still exists.
- **Multisite:** the sites share django-q's tables. Give this site's
  `Q_CLUSTER` a `name` of its own: the runs and the clean-up schedule go
  to that name, so the qcluster of another site (without the add-on) does
  not take them.
- **Uninstalling:** delete the schedule `mardmo_llm clean up` ("Scheduled
  tasks" in Django's admin), else the qcluster reports a missing function
  every night, and the folder `mardmo_llm/` in `MEDIA_ROOT`.
- **Email:** with RDMO's email settings; the link needs the add-on's URLs:
  `path('mardmo-llm/', include('mardmo_llm.urls'))` in `config/urls.py`.
  The run's page is only for the user who started it.
- **Worked example:** the model sees a constructed paper written as the guide
  says ("Harvesting a logistic fish stock", `examples/harvested_fish_stock.json`;
  `'example': 'builtin'`, the one the guide is measured with); `example` can
  also be a path to another documentation, or `None`. The benchmark uses the
  builtin example for every paper, and so does `mardmo_llm_extract` unless
  `--example` names a file (or `none`).
- **Replay:** `'replay': '<recording>.json'` (of `--record`) answers every
  run from that recording, without key or costs: for demonstrations and
  the end-to-end test of an instance (it fits only the recorded paper).

```python
MARDMO_LLM = {
    # … endpoint and models as above
    'timeout': 3600,
    'parallel': None,       # runs at the same time; None: Q_CLUSTER['workers'] - 1, at least 1
    'max_size': 20 * 2 ** 20,   # the largest PDF, in bytes
    'charged': True,        # False: the prices of a free endpoint, shown as "estimated, not charged"
}
Q_CLUSTER = {               # shared with llm-views if it runs too
    'name': 'rdmo',         # multisite: a name of this site's own
    'workers': 4,
    'timeout': 300,         # llm-views' own calls; a run sets its own timeout
    'retry': 4000,          # larger than the longest task (MARDMO_LLM['timeout'])
    'orm': 'default',
}
```

### Data and retention

For the instance's privacy statement, what happens to a paper:

- **Sent:** the paper's text and pages go to the endpoint of the settings
  (the Claude API of Anthropic, or another endpoint such as an
  institute's), with the questions of the pipeline. The upload page says
  so, naming the provider, before the run starts; only a paper the user
  may share with it should be imported.
- **Sent as well:** searches of the MaRDI Portal and Wikidata for the
  items the paper names (labels and identifiers, not the paper's text).
- **Stored on the server:** the PDF and the answers so far while the run
  runs (to continue it without paying again); then only the result (the
  documentation and its claims). The result is deleted when it is
  imported, or 7 days after the run ended, or with the run's project.
- **Seen by:** only the user who started the run (not by site managers
  or other members of the project) until the result is imported; then it
  is part of the project like any other answers.
- **Logs and emails:** the run's log names only its steps, the email
  only the counts and the link; the user sees a failure's kind and first
  line. The server log of a failure has its traceback, whose error may
  quote a piece of the model's answer.

## Benchmark data

`benchmark/identifiers.json` names the paper of each truth (`doi:…`,
`arxiv:…`), as the user does in the interview.

`benchmark/truth` holds the five documentations of MaRDMO's tests
(`tests/data/projects`) in the exchange format. The PDFs are not in the
repository. Since guide 0.5.0 no truth is a worked example (they follow guide 0.4).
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

The tests of the front end (`tests/rdmo`) need RDMO 3, MaRDMO 0.9.0 and the
catalog folder of MaRDMO-Questionnaire, which they import as MaRDMO's
own tests do:

```bash
pip install 'rdmo>=3' -e ../MaRDMO-Plugin
QUESTIONNAIRE=../MaRDMO-Questionnaire/catalog pytest --ds=tests.settings_rdmo --no-migrations
```
