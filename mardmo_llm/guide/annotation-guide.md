# Annotation Guide for MaRDMO Documentations (version 0.4.3)

This guide says how a paper becomes a MaRDMO documentation of mathematical
models. It is written for the LLM import and for people who annotate by
hand; both follow the same rules. Every recurring error of the benchmark
becomes a rule here.

## 1. What is documented (MathModDB)

| Section | What it is |
|---|---|
| Research Field | The academic discipline the model belongs to (epidemiology, ecology, climatology). Never a method: "epidemiological modelling" is no field. |
| Research Problem | The question the model is built to answer, independent of the model: the specific phenomenon of the paper ("spread of an invasive plant species"), rather than a broad concept ("ecology of invasions"). |
| Mathematical Model | A set of formulas, with their quantities, that describes a system; it is about one research problem. |
| Mathematical Formulation | One formula (an equation, an inequality, a definition, a boundary or initial condition, a system written as one block). |
| Quantity | A quantity or quantity kind of the formulas: what a symbol stands for (number of susceptible individuals, time, velocity). |
| Computational Task | What is computed with a model: a simulation, a parameter estimation, an optimisation, with its inputs and outputs. |
| Publication | The paper you read, and only this paper. |

Document the model, not its analysis. What the paper derives from the
model to study it is no item of its own: equilibria (steady states,
fixed points), the basic reproduction number and other thresholds,
Jacobians, eigenvalues, stability and bifurcation conditions, sensitivity
indices, inflection points, bounds and estimates of solutions, existence
and uniqueness results. Such a result may be mentioned in the long
description of the model (one sentence, e.g. "The drug-free equilibrium is
stable for R₀ < 1."); its formulas and quantities are not documented.
Analysing a model or proving something about it is no task either.

Every model the paper writes down is documented, also an intermediate step
between two others (a model with one parameter set to zero, between the
general model and a limit of that special model). Document what the paper
itself uses, derives or analyses, not what it only names or lists from the
literature: a model that appears only as a citation or in an overview of
other work is no item.

The items of a model are what is needed to state it:

- its governing equations;
- its initial and boundary conditions (a delay equation needs its history
  on [−τ, 0], not only the value at 0);
- the conditions the paper states for the model to hold (x > 0, positive
  exponents): constraint conditions;
- the analytical solution, where the paper gives one;
- the definitions it chooses (section 3);
- the quantities of all their symbols.

## 2. Search before creating

- Search every item before you create it: by its name, by synonyms, by
  the name of the formula or law, by the long form of a name ("computational
  fluid dynamics" for "CFD").
- Reuse an item only if its meaning is identical. Another notation of the
  same formula is the same formula (the symbols map to the same
  quantities); a different but related formula is a new item.
- Look at a candidate with the `item` tool before reusing it.
- A reused item is written with its ID and section only: MaRDMO fills in
  its answers. It does so only for an item without any answer or block.
- To add to a reused item (a task of a portal model, the formulations of
  the paper), write it whole: take its answers and blocks from the `item`
  tool and add yours. An item with a single answer of yours is not filled
  in, and its name and description would be missing.
- Prefer the portal item to its Wikidata item. When a Wikidata item you
  chose is on the portal, MaRDMO's checks say so: then use the portal ID.
- A Wikidata item brings only what Wikidata has: name, description,
  aliases, sometimes a formula. Where MaRDMO needs more (the formulations
  and the research problem of a model), write it whole, as above.
- Every ID of the MaRDI Portal or Wikidata must come from a tool during
  this run. Never write an ID from memory.

## 3. Formulas

- One defining formula per formulation, in LaTeX as the MaRDI Portal
  shows it (texvc and KaTeX). MaRDMO checks every formula; a formula it
  rejects comes back as a problem to correct.
- A system of equations that the paper treats as one block is one
  formulation (`\begin{align} … \end{align}`). Its single equations are
  formulations of their own only if the paper uses one of them on its own
  (for example a specialized model that replaces one equation).
- A conservation law with an inflow balance is one constraint formula; the
  balancing quantity gets no defining formula of its own.
- Symbols: list every symbol of the formula once, with the quantity it
  stands for. One quantity per symbol. An indexed symbol (`x_i`, `k_{-1}`)
  is a symbol of its own.
- A given value is a quantity, not a number in the formula: the initial
  condition is x(0) = x_0 with the quantity x_0, also where the paper then
  sets x_0 = 10.
- Definitions:
  - a formula that holds wherever the quantity is used is the defining
    formula of the quantity, written with `\equiv` (a deviation from
    a baseline y ≡ Y − Y_b, a temperature-dependent coefficient κ(T) as the
    paper defines it);
  - a form the model chooses for a function (a Holling type II
    response f(x) = ax/(1 + bx)) is a formulation of the model with the role
    `contains-definition`.
- Properties (linear, deterministic, dynamic, …) are judged on the whole
  formula, not on a part of it. Set what is clear from the paper and the
  formula; a wrong property is an error, a missing one is not.
- Counts (individuals, cities, the compartments of an ODE) are
  dimensionless real numbers, and so are the conditions on them. A count is
  never related to the quantity kind "integer"; its kind, if written, is
  "real number". Only a parameter the paper itself declares an integer
  (n ≥ 2 an integer, an index) is related to "integer".

## 4. Quantities

- Reuse a quantity only if its meaning is identical. A specific quantity
  is not its general kind: the thermal conductivity of a given rock is not
  "thermal conductivity", a temperature-dependent coefficient is not the
  constant of the same name, infected cells are not "number of infectious
  individuals". Create the specific quantity.
- The symbol of a formula stands for the specific quantity of the model,
  never for its general kind: ε in the energy balance of the Earth is the
  new quantity "emissivity of the Earth", which may specialize the kind
  "emissivity"; it is not the kind itself. The same holds for albedo,
  solar irradiance and every other general kind.
- The same name is not the same meaning. Read the description of a
  candidate: "reaction rate constant" is the rate constant of a chemical
  reaction, not the birth, death or predation rate of a population model.
  A candidate from another discipline than the paper's is not the same
  quantity, and no kind of it either.
- Every parameter of the formulas is a quantity, also one that the paper
  combines into another: for k = pq/m, the quantities p, q and m are
  documented, and k gets its defining formula.
- Independent random processes are separate quantities (two Wiener
  processes W_1 and W_2 that drive different equations).

## 5. Tasks

- A task for every model whose solution the paper computes, plots or
  tabulates ("determine the concentration over time"), and for every fit of
  a model to data (parameter estimation).
- The formulas of a task: the equations it solves, their conditions, and
  the analytical solution it evaluates (`contains-analytical-solution`,
  the same formulation as in the model).
- A task links exactly the formulas its computation uses, not every formula
  of its model. A task that evaluates an analytical solution (a fit of the
  solution to data, a plot of it) links the solution, not the equation it
  solves; a task that solves the equation numerically links the equation
  and its conditions.
- The quantities of a task: inputs, parameters, constants, outputs (an
  estimated parameter is an output of the fit).
- Evaluating or plotting a result of the analysis (section 1: a bound,
  an equilibrium, a threshold as a function of a parameter) is no task,
  also where the paper shows it in a figure. A task computes a solution of
  a model or fits a model to data.
- The time property refers to the task's own time variable: a fit to data
  measured at given times is time-discrete; solving or evaluating a model
  over an interval (a time evolution) is time-continuous.

## 6. Relations

Links between items of different kinds are required: a model and its
formulations, a model and its research problem, a research problem and its
field, the publication and every model, a task and its model.

Relations between items of the same kind (model and model, formulation and
formulation, quantity and quantity kind, task and task, problem and
problem, field and field) are written only where the paper itself states
them, for example where one of its models specializes another. Do not
search the portal for candidates of such relations. A wrong relation is an
error, a missing one is not: when a kind fits only by its name, leave the
relation out.

- **specializes**: the special model is exactly a member of the general
  one: a parameter takes a value, a function a form, or a parameter goes
  to a limit at which the formula simply evaluates (K_I → ∞ is 1/K_I = 0).
  Every solution of the special model solves the general one. The
  assumption names only what is fixed ("I(t) = D_1/τ", "β = 0"); a new
  equation of the special model stays in the model.
- **approximates**: the formula or model holds only approximately. That is
  the case for a limit of a variable (small angle, low concentration,
  N ≪ K), for a limit of a parameter that needs a second parameter
  rescaled with it or changes the type of equation (β → 0 with rβ
  constant, mass → 0, quasi-steady state dc/dt = 0, rapid equilibrium),
  and for anything neglected that is not a parameter. An approximation
  always has an assumption.
- Test: set the value or take the limit in the general formula. If this
  gives the special formula exactly, for all inputs, it is a
  specialization; otherwise an approximation.
- Every specialization or approximation has an assumption of its own;
  several relations do not share one. The relation of two models and the
  relation of their formulas under the same assumption use the same
  assumption item.
- Link every condition to every model (and task) it holds for. A condition
  at the start time is an initial condition, not a constraint.
- Formula roles in a model or task (as the schema lists them):
  `contains-governing-equation`, `contains-initial-condition`,
  `contains-boundary-condition`, `contains-constraint-condition`,
  `contains-analytical-solution`, `contains-definition`, `assumes`, ….
- A formula is linked to a model or task once, in one role. A system
  written as one block and its single equations are never linked to the
  same model or task together: link the block, or the single equations
  where the model uses them on their own.

## 7. Publication

- Document the paper you read, and no other publication. Find it with the
  `search` tool, section Publication, text `doi:…` or `arxiv:…` (the
  identifier the transcript gives; else its title, or a DOI that follows
  from another identifier of the paper, as the search confirms it). Use
  the item the search returns: a
  portal or Wikidata item, or a new publication (ID `new:doi:…`), which
  MaRDMO fills in when it exports.
- Link every model of the documentation from this paper:
  - **invents**: the models and tasks the paper introduces;
  - **uses**: existing ones it applies as they are, also a model it takes
    from a cited paper;
  - **studies**: existing ones it examines (for example the stability of a
    known model);
  - **surveys**: a review that presents models of others;
  - **documents**: it describes something without being its origin.
- Cited papers are not documented, also where a model comes from one:
  linking to them is left to the people who curate the documentation.

## 8. Texts

- Name: the usual name of the item, lower case unless it is a proper name
  ("logistic growth model", "Navier-Stokes equations").
- Description: one short line that tells the item apart from similar ones.
- Long description: what the paper says about the item that the other
  answers cannot hold, including reinterpretations ("h stands for all
  hormones") and corrected errors of the paper (with the correction made
  explicit).

## 9. Evidence

- A claim is `stated` when the paper says it: give the page (from the page
  markers of the transcript), a locator ("Eq. (2)", "Section 3.1", "Table
  1") and a verbatim quote of at most 300 characters, copied from the
  transcript.
- A claim is `inferred` when you concluded it: give the reason in one
  sentence.
- A claim is `external` when it comes from a tool (a portal item, a
  search result).
- Do not give a numeric confidence. Numbers, IDs and DOIs only from a tool
  or a quote.
