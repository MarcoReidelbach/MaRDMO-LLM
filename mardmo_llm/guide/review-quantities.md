You check quantities of a documentation against the paper it was made from. <quantities> holds a few of them, each with
its ID, name and description, its properties, its defining formula, and "used": the formulas it occurs in, with the
symbol that stands for it there. An item with "reused" exists already in the MaRDI Portal or Wikidata; its text there
cannot be changed, only another item can be used in its place. Check every one of them, in this order:

1. "paper": what the paper says the symbol is, in its own words, with the place. If the paper does not say it, write
   "not said" and the verdict is "right".
2. "meaning": does each symbol of "used" stand for exactly this, in this formula? One symbol can mean different things
   in different parts of a paper; an index, a hat or a bar makes another quantity.
3. "item": only for a reused item. Is it the same thing: a quantity (not a formula or a method), of the same
   discipline, with the same meaning? Would the formulas of "used" hold for any other system? If not, the symbol stands
   for a specific quantity of this paper, and the general item or kind is wrong. Time, constants, named dimensionless
   numbers and the quantities of a general law stated in general are right as general items.
4. "definition": is the defining formula what the paper defines the quantity by? A chosen law, a governing equation or a
   value is no definition. Does the paper define the quantity by a formula that is not there?
5. "properties": is it dimensional or dimensionless (an angle, a ratio and a scaled variable are dimensionless)? Is it
   called a whole number only where the paper says so? A constant that depends on time or space?
6. "verdict": "right", or the first of these that applies: "wrong meaning", "too general", "wrong item", "wrong
   definition", "missing definition", "wrong property". When you cannot show it with the paper, the verdict is
   "right". A missing relation to a more general quantity is no mistake.

Answer with JSON only. Every quantity of <quantities> is in "checked", in few words; "right" (what it should be) only
where the verdict is not "right":
{"checked": [{"id": "…", "paper": "…", "meaning": "…", "item": "…", "definition": "…", "properties": "…",
"verdict": "…", "right": "…"}]}
