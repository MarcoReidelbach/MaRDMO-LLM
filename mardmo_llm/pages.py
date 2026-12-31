'''The pages of a PDF as images and text, for models that cannot read PDFs.

Every page is rendered to PNGs (``pdftoppm``) and its text layer is
extracted (``pdftotext``), both from poppler, which most systems have
(Debian/Ubuntu: ``poppler-utils``).  The model reads the formulas from the
images; the text layer helps with words and numbers.

A page is cut into parts from top to bottom, an image each: a model scales
an image to a fixed size, and on a whole page small marks are lost then
(the prime of ``k'_B``), whatever the resolution.
'''
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

RESOLUTION = 150
'''Dots per inch of the page images: formulas stay legible, an A4 page stays under ~2 MB.'''

PARTS = 3
'''Images per page.'''

OVERLAP = 0.04
'''How far a part reaches into its neighbours, of the page's height: a line cut in one is whole in the other.'''

TOOLS = ('pdftoppm', 'pdftotext', 'pdfinfo')


class PagesError(RuntimeError):
    '''The pages of a PDF cannot be read (poppler missing, a broken PDF).'''


@dataclass(frozen=True)
class Page:
    number: int
    '''From 1, as in the PDF.'''
    images: tuple
    '''PNGs of its parts from top to bottom (:data:`PARTS`).'''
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


def _render(pdf, number, resolution, prefix, *crop):
    _run('pdftoppm', '-r', str(resolution), '-png', '-singlefile', '-f', str(number), '-l', str(number), *crop,
         str(pdf), str(prefix))
    return prefix.with_suffix('.png').read_bytes()


def _parts(pdf, number, resolution, folder):
    '''The images of the page *number*, from top to bottom.'''
    whole = _render(pdf, number, resolution, folder / f'page-{number}')
    width, height = struct.unpack('>II', whole[16:24])          # the header of a PNG; as it is shown (rotated or not)
    images = []
    for part in range(PARTS):
        top = max(0, round((part / PARTS - OVERLAP) * height))
        bottom = min(height, round(((part + 1) / PARTS + OVERLAP) * height))
        images.append(_render(pdf, number, resolution, folder / f'page-{number}-{part}',
                              '-x', '0', '-y', str(top), '-W', str(width), '-H', str(bottom - top)))
    return tuple(images)


def images_of(pdf, number, resolution=RESOLUTION):
    '''The images of the page *number* of *pdf* alone, from top to bottom.'''
    with tempfile.TemporaryDirectory() as folder:
        return _parts(Path(pdf), number, resolution, Path(folder))


def available():
    '''Whether poppler is installed.'''
    return all(shutil.which(tool) for tool in TOOLS)


def read(pdf, resolution=RESOLUTION):
    '''The pages of *pdf*: a :class:`Page` each, in order.'''
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        raise PagesError(f'transcribing from pages needs poppler ({", ".join(missing)} not found)')
    pdf = Path(pdf)
    pages = []
    with tempfile.TemporaryDirectory() as folder:
        for number in range(1, count(pdf) + 1):
            text = _run('pdftotext', '-layout', '-f', str(number), '-l', str(number), str(pdf), '-')
            pages.append(Page(number, _parts(pdf, number, resolution, Path(folder)), text.decode(errors='replace')))
    return pages
