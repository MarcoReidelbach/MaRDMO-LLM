r'''The symbols of a LaTeX formula, for the checks of :mod:`mardmo_llm.lint`.

Not a parser of LaTeX: a formula is cut into its commands and letters, and
only the letter a symbol is built on counts (``k`` for ``k_{-1}``, ``x`` for
``\hat{x}_i``).  That is enough to see that a letter of the formula is not
in its list of symbols; what the checks find are questions, not errors.
'''
import re

_ACCENTS = set('bar bm boldsymbol breve check ddot dot hat mathbf mathit mathrm mathsf overleftarrow overline '
               'overrightarrow rm tilde underline vec widehat widetilde'.split())
#: Commands that are no symbol of a quantity: operators, relations, functions, layout.
_COMMANDS = set('''
approx arccos arcsin arctan arg ast because Big big bigcap bigcup Bigg bigg Biggl biggl Biggr biggr Bigl bigl Bigr
bigr bigvee bigwedge bullet cap cdot cdots circ colon cong cos cosh cot coth cup dagger ddots Delta delta det dfrac
displaystyle div dots downarrow ell equiv erf erfc exists exp forall frac ge geq geqslant gets gg gtrsim hline iff
iiint iint Im implies in inf infty int int_ land langle lceil ldots le left Leftarrow leftarrow leftharpoonup
Leftrightarrow leftrightarrow leq leqslant lesssim lfloor lim liminf limits limsup ll ln log Longrightarrow
longrightarrow lor lVert lvert mapsto max mid min mp nabla ne neg neq ni nonumber notin odot oint ominus oplus otimes
overbrace overset parallel partial perp pi pm Pr prime prod propto qquad quad rangle rceil Re rfloor right Rightarrow
rightarrow rightharpoonup rightleftharpoons rVert rvert sec setminus sgn sim simeq sin sinh sqrt stackrel star subset
subseteq substack sum sup supset supseteq tag tan tanh textstyle tfrac therefore Theta times to top tr triangle
triangleq underbrace underset uparrow varnothing vdots vee Vert vert wedge xleftarrow xleftrightarrow xrightarrow
xrightleftharpoons
'''.split())
#: Letters that are mostly running indices, differentials or constants.
_INDICES = set('deijklmn')
_TEXT = re.compile(r'\\(?:text|textrm|textit|mbox|operatorname\*?|label|tag)\s*\{[^{}]*\}')
_LAYOUT = re.compile(r'\\(?:begin|end)\s*\{[a-z*]+\}(?:\{[lcr|@{} ]*\})?|\\\\(?:\[[^\]]*\])?')
# number sets, the normal distribution, expectation and probability, function spaces
_SETS = re.compile(r'\\(?:mathbb|mathcal|mathscr)\s*(?:\{\s*[A-Z]{1,2}\s*\}|[A-Z])(?![a-zA-Z])|\\in\s*(?:BV|C|L)\b')
_WORDS = re.compile(r'\\(?:mathrm|rm)\s*\{\s*([A-Za-z]{2,})\s*\}')
_TOKEN = re.compile(r'\\[a-zA-Z]+|\\.|[A-Za-z]|[{}_^]')
_ARGUMENT = re.compile(r'\((?:[^()]|\([^()]*\))*\)\s*$')
_DIFFERENTIAL = re.compile(r'(?<![{a-zA-Z\\])(?:d|\\mathrm\s*\{\s*d\s*\})\s*(\\?[A-Za-z]+)')
_DOMAIN = re.compile(r'\\int_\{?\s*\\([A-Z][a-z]+)')


def letters(formula):
    '''The letters the symbols of *formula* are built on, without their sub- and superscripts, as a set.'''
    text = _SETS.sub(' ', _WORDS.sub(' ', _TEXT.sub(' ', _LAYOUT.sub(' ', formula))))
    tokens, found, depth, skip = _TOKEN.findall(text), set(), 0, None
    for position, token in enumerate(tokens):
        if token == '{':
            depth += 1
        elif token == '}':
            depth -= 1
            if skip == depth:
                skip = None
        elif skip is None:
            if token in '_^':
                if tokens[position + 1:position + 2] == ['{']:
                    skip = depth
                continue
            single_script = position and tokens[position - 1] in ('_', '^')
            name = token.lstrip('\\')
            if not single_script and name.isalpha() and (token[0] != '\\' or name not in _COMMANDS | _ACCENTS):
                found.add(name)
    return found


def base(symbol):
    '''The letters a listed *symbol* is built on: ``{'k'}`` for ``k_{-1}(t)``, the argument left out.'''
    return letters(_ARGUMENT.sub('', symbol) or symbol)


def bound(formula):
    '''The integration variables of *formula*.'''
    if r'\int' not in formula:
        return set()
    return {name.lstrip('\\') for name in _DIFFERENTIAL.findall(formula)}


def unlisted(formula, symbols):
    '''The letters of *formula* that no symbol of the list *symbols* is built on, sorted.

    Running indices and integration variables are left out; the domain of
    an integral counts.
    '''
    listed = set().union(*(letters(symbol) if symbol.count('(') == 0 else base(symbol) for symbol in symbols)) \
        if symbols else set()
    # words such as "Re" are cut into letters in a formula and in a list alike
    listed |= {letter for symbol in symbols for letter in re.findall('[A-Za-z]', _ARGUMENT.sub('', symbol) or symbol)}
    found = letters(formula) | set(_DOMAIN.findall(formula))
    return sorted(found - listed - _INDICES - bound(formula))


def foreign(formula, symbols):
    '''The symbols of the list whose letters occur nowhere in *formula*, also not in an exponent or an index.'''
    found = {name.lstrip('\\') for name in re.findall(r'\\[a-zA-Z]+|[A-Za-z]', formula)}
    if r'\dot' in formula or r'\ddot' in formula or "'" in formula:      # a derivative by a variable not written
        found |= {'t', 'x'}
    return [symbol for symbol in symbols if base(symbol) and not base(symbol) & found]


def different(symbols):
    '''The *symbols* that are built on different letters, one per letter.

    Running indices do not count, and x and X (t and T) are the same: a
    point and the point integrated over.
    '''
    found = {}
    for symbol in symbols:
        own = frozenset(name.lower() if name.lower() in ('x', 'y', 'z', 't') else name for name in base(symbol))
        if own and not own <= _INDICES:
            found.setdefault(own, symbol)
    return list(found.values())
