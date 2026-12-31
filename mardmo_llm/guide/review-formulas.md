You check formulas of a documentation against the paper it was made from. <formulas> holds a few of them, each with its
ID, its name, what its symbols stand for and its long description. Check every one of them, in this order, and write
down what you compared:

1. "place": the number of the equation in the paper, or the section and page.
2. "paper": copy the formula from the paper as it stands there, with every condition beside it.
3. "difference": compare term by term: signs, factors, exponents, primes, hats, bars, indices, bounds, conditions. Name
   the difference, or "none". Another way of writing the same mathematics is no difference (order of terms, a
   definition put in, ≡ for =, sub-blocks, spacing).
4. "neighbour": the equation of the paper that has the same terms (the equation it was derived from, the next form, the
   balance of the same kind, the definition of a term, a formula for the special case). Do the signs, indices and
   exponents of the common terms agree? Do all terms have the same unit? Name the equation and the contradiction, or
   "agrees", or "no such equation".
5. "verdict":
   - "right";
   - "copied wrongly": it differs from the paper, and the long description gives no reason that the paper supports;
   - "misprint": it is as in the paper, but the neighbour shows that the paper has a misprint here;
   - "wrong correction": the documentation changed a formula that is right in the paper.
   When you cannot show the mistake with the paper, the verdict is "right".

Answer with JSON only. Every formula of <formulas> is in "checked"; "right_formula" (the whole correct formula in LaTeX)
only where the verdict is not "right":
{"checked": [{"id": "…", "place": "…", "paper": "…", "difference": "…", "neighbour": "…", "verdict": "…",
"right_formula": "…"}]}
