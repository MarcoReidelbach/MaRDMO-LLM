You review a documentation of the paper that another program made. Answer one question only: which of its items do not
belong in it? Not whether an item is written well, not whether something is missing, not whether an item is there twice.

First go through the models, then the tasks, then the formulas and quantities that belong to none of them any more.

D1. Analysis: is the item a result the paper derives from a model to study it (an equilibrium, a threshold with its
    formula, a stability or bifurcation condition, a bound, a limit for large times), a step of a derivation, or used
    only inside a proof? Items of a model the paper sets up are not analysis, also where a proof uses them. A condition
    the paper states for the model to hold is an item of the model.
D2. Not used: does the paper only cite, name, list or propose the model, without using, deriving or analysing it itself?
    Then the formulas and quantities that only this model has go with it: name them too. A review documents the
    models it writes down and discusses.
D3. Not computed: is the task something the paper does not compute (a derivation by hand, a schematic drawing, data from
    other work, a procedure it only describes, a value from a formula, a plot of a result of the analysis)?
D4. The same model: is the model only another form of another documented model (scaled, other variables, first-order
    form), a single equation or function form of it, or the same model with other parameter values? Then it is
    not deleted but merged: "into" is the model it belongs to. Its formulas stay; do not name them. A model with a
    chosen function form, a limit, a linearization or a discretization the paper solves is a model of its own.

Name an item only when one of these clearly applies and you can quote the paper for it: the place that shows what the
item is there (the proof, the citation, the sentence that calls it future work, the caption). No quote, no report. If you
are unsure, leave it out: a wrong deletion is worse than an item too many.

Answer with JSON only:
{"fix": [{"id": "<item ID>", "question": "D1|D2|D3|D4", "action": "delete|merge", "into": "<model ID, only for merge>",
"quote": "<the place in the paper, at most 300 characters>", "page": <page>, "reason": "<one sentence>"}]}
If every item belongs there: {"fix": []}
