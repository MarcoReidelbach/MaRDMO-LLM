# Annotation Guide for MaRDMO Documentations (version 0.3)

This guide says how a paper becomes a MaRDMO documentation of mathematical
models. It is written for the LLM import and for people who annotate by
hand; both follow the same rules. Every recurring error of the benchmark
becomes a rule here.

## 1. What is documented (MathModDB)

| Section | What it is |
|---|---|
| Research Field | The academic discipline the model belongs to (e.g. epidemiology). |
| Research Problem | The question the model is built to answer, independent of the model (e.g. "spread of an infectious disease"). |
| Mathematical Model | A set of formulas, with their quantities, that describes a system; it is about one research problem. |
| Mathematical Formulation | One formula (an equation, an inequality, a definition, a boundary or initial condition, a system written as one block). |
| Quantity | A quantity or quantity kind of the formulas: what a symbol stands for (number of susceptible individuals, time, velocity). |
| Computational Task | What is computed with the model: a simulation, a parameter estimation, an optimisation, with its inputs and outputs. |
| Publication | The paper itself and the papers the documentation refers to. |

Document the model, not its analysis. What the paper derives from the
model to study it is no item of its own: equilibria (steady states,
fixed points), the basic reproduction number and other thresholds,
Jacobians, eigenvalues, stability and bifurcation conditions, sensitivity
indices, inflection points, existence and uniqueness results. Such a
result may be mentioned in the long description of the model (one
sentence, e.g. "The drug-free equilibrium is stable for R₀ < 1."); its
formulas and quantities are not documented. Analysing a model is no task
either. An analytical solution belongs to the task that uses it (for
example a fitting task).

The items of a model are what is needed to state it: its governing
equations, constraints (conservation laws), initial and boundary
conditions, the definitions it relies on, and the quantities of their
symbols.

## 2. Search before creating

- Search every item before you create it: by its name, by synonyms, by
  the name of the formula or law.
- Reuse an item only if its meaning is identical. Another notation of the
  same formula is the same formula (the symbols map to the same
  quantities); a different but related formula is a new item.
- Reuse a quantity only if its meaning is identical: "insulin" and
  "effective hormone" are different quantities.
- Look at a candidate with the `item` tool before reusing it.
- Every ID of the MaRDI Portal or Wikidata must come from a tool during
  this run. Never write an ID from memory.

## 3. Formulas

- One defining formula per formulation, in LaTeX that the TeX check
  accepts (check every formula with `check_tex`).
- A system of equations that the paper treats as one block may be one
  formulation (`\begin{align} … \end{align}`).
- A conservation law with an inflow balance is one constraint formula; the
  balancing quantity gets no defining formula of its own.
- Symbols: list every symbol of the formula once, with the quantity it
  stands for. One quantity per symbol. An indexed symbol (`x_i`, `k_{-1}`)
  is a symbol of its own.
- Properties (linear, deterministic, dynamic, …) are judged on the whole
  formula, not on a part of it.
- Counts (individuals, cities) are dimensionless real numbers.

## 4. Relations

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
  several relations do not share one.
- Formula roles in a model or task: governing equation, initial condition,
  boundary condition, constraint, definition, analytical solution,
  parameter, input, output, … (as the schema lists them).

## 5. Publications

- The paper itself is always documented (found with the `publication`
  tool) and linked to what it contributes:
  - **invents**: the models, tasks or algorithms the paper introduces;
  - **uses**: existing ones it applies as they are;
  - **studies** or **analyzes**: existing ones it examines (for example
    the stability of a known model);
  - **surveys**: a review that presents models of others;
  - **documents**: it describes something without being its origin.
- Every model of the documentation is linked from a publication: from the
  paper itself, or, for a model the paper takes from a cited paper, from
  that cited paper (then documented as well, found with the
  `publication` tool).
- A cited paper that no item of the documentation refers to is not
  documented.

## 6. Texts

- Name: the usual name of the item, lower case unless it is a proper name
  ("logistic growth model", "Navier-Stokes equations").
- Description: one short line that tells the item apart from similar ones.
- Long description: what the paper says about the item that the other
  answers cannot hold, including reinterpretations ("h stands for all
  hormones") and corrected errors of the paper (with the correction made
  explicit).

## 7. Evidence

- A claim is `stated` when the paper says it: give the page (from the page
  markers of the transcript), a locator ("Eq. (2)", "Section 3.1", "Table
  1") and a verbatim quote of at most 300 characters, copied from the
  transcript.
- A claim is `inferred` when you concluded it: give the reason in one
  sentence.
- A claim is `external` when it comes from a tool (a portal item, a
  citation).
- Do not give a numeric confidence. Numbers, IDs and DOIs only from a tool
  or a quote.
