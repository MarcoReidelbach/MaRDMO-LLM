'''The letters of LaTeX formulas (mardmo_llm.symbols).'''
import pytest

from mardmo_llm import symbols


@pytest.mark.parametrize('formula, listed, missing', [
    (r'\frac{dN}{dt} = rN\left(1 - \frac{N}{K}\right)', ['N', 'r', 't'], ['K']),
    (r'\frac{\partial u}{\partial t} = D \nabla^2 u', ['u', 't'], ['D']),
    (r'\dot S = -\beta S', ['S', r'\beta', 't'], []),               # the t of the dot
    (r'N(t) = N_0 e^{-rt}', ['N', 'N_0', 't'], []),                 # a letter in an exponent is not asked about
    (r'F = \int_0^1 f(s) \,\mathrm{d}s', ['F', 'f'], []),            # the integration variable stays out
    (r'y = \exp(-k_{-1}) \in \mathbb{R}', ['y', 'k_{-1}'], []),
])
def test_letters_not_in_the_list(formula, listed, missing):
    assert sorted(symbols.unlisted(formula, listed)) == missing


def test_the_letter_a_symbol_is_built_on():
    assert symbols.base(r'\hat{x}_i') == symbols.base('x') != symbols.base('y')
