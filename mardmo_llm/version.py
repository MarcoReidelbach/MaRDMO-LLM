'''Which code produced a result, so that a run can be traced back later.

The add-on's version and git commit (when it runs from a checkout, as in
development and for the benchmark), whether the checkout had changes, the
installed versions of MaRDMO and the Anthropic SDK, and a fingerprint of
the exchange schema the run used (the version string of an installed
MaRDMO does not always tell its state).
'''
import hashlib
import json
import subprocess
from importlib import metadata
from pathlib import Path

from . import __version__

ROOT = Path(__file__).resolve().parent.parent
'''The directory that holds the package: the checkout, or site-packages.'''


def _git(*args):
    '''The output of a git command in :data:`ROOT`; ``None`` without git or outside a checkout.'''
    try:
        done = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, timeout=10,
                              check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def commit():
    '''The commit of the add-on's checkout and whether it has changes: ``(sha, modified)`` or ``(None, None)``.

    Only a checkout of the add-on itself counts: an installed copy can lie
    inside another repository (site-packages of a project under git).
    '''
    top = _git('rev-parse', '--show-toplevel')
    if not top or Path(top).resolve() != ROOT:
        return None, None
    sha = _git('rev-parse', 'HEAD')
    status = _git('status', '--porcelain')
    return sha, (bool(status) if status is not None else None)


def _installed(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def fingerprint(value):
    '''A short hash of a JSON value (the exchange schema).'''
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def code(schema=None):
    '''What produced a run, for its result.'''
    sha, modified = commit()
    return {
        'mardmo_llm': __version__,
        'commit': sha,
        'modified': modified,
        'mardmo': _installed('MaRDMO'),
        'anthropic': _installed('anthropic'),
        'schema': fingerprint(schema) if schema is not None else None,
    }
