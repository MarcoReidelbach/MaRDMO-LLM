'''The pages of a PDF as images and text, for models that cannot read PDFs.

Every page is rendered to a PNG (``pdftoppm``) and its text layer is
extracted (``pdftotext``), both from poppler, which most systems have
(Debian/Ubuntu: ``poppler-utils``).  The model reads the formulas from the
image; the text layer helps with words and numbers.
'''
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

RESOLUTION = 150
'''Dots per inch of the page images: formulas stay legible, an A4 page stays under ~2 MB.'''

TOOLS = ('pdftoppm', 'pdftotext', 'pdfinfo')


class PagesError(RuntimeError):
    '''The pages of a PDF cannot be read (poppler missing, a broken PDF).'''


@dataclass(frozen=True)
class Page:
    number: int
    '''From 1, as in the PDF.'''
    png: bytes
    text: str
    '''The text layer (may be empty for a scanned page).'''


def _run(*args):
    try:
        return subprocess.run(args, capture_output=True, check=True, timeout=120).stdout
    except subprocess.CalledProcessError as error:
        raise PagesError(f'{args[0]} failed: {error.stderr.decode(errors="replace").strip()}') from error
    except subprocess.TimeoutExpired as error:
        raise PagesError(f'{args[0]} took too long') from error


def count(pdf):
    '''The number of pages of *pdf* (``pdfinfo``).'''
    for line in _run('pdfinfo', str(pdf)).decode(errors='replace').splitlines():
        if line.startswith('Pages:'):
            return int(line.split(':', 1)[1])
    raise PagesError(f'pdfinfo does not say how many pages {pdf} has')


def text_of(pdf, number):
    '''The text layer of the page *number* of *pdf* (empty for a scanned page).'''
    return _run('pdftotext', '-f', str(number), '-l', str(number), str(pdf), '-').decode(errors='replace')


def read(pdf, resolution=RESOLUTION):
    '''The pages of *pdf*: a :class:`Page` each, in order.'''
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        raise PagesError(f'transcribing from pages needs poppler ({", ".join(missing)} not found)')
    pdf = Path(pdf)
    pages = []
    with tempfile.TemporaryDirectory() as folder:
        for number in range(1, count(pdf) + 1):
            prefix = Path(folder) / f'page-{number}'
            _run('pdftoppm', '-r', str(resolution), '-png', '-singlefile', '-f', str(number), '-l', str(number),
                 str(pdf), str(prefix))
            text = _run('pdftotext', '-layout', '-f', str(number), '-l', str(number), str(pdf), '-')
            pages.append(Page(number, prefix.with_suffix('.png').read_bytes(), text.decode(errors='replace')))
    return pages
