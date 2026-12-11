# Annotation Guide for MaRDMO Documentations (version 0.1)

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

Analysing a model (stability, existence of solutions) is a property of the
model and its formulas, not a task. An analytical solution belongs to the
task that uses it (for example a fitting task).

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

- **specializes**: the special model fixes a free input of the general one
  (a parameter takes a value, a function a form). The assumption names
  only what is fixed ("I(t) = D_1/τ"); a new equation of the special model
  stays in the model.
- **approximates**: the formula or model holds only approximately, because
  something is neglected or a limit is taken (quasi-steady state, small
  angle, low concentration, N ≪ K). An approximation always has an
  assumption.
- Every specialization or approximation has an assumption of its own;
  several relations do not share one.
- Formula roles in a model or task: governing equation, initial condition,
  boundary condition, constraint, definition, analytical solution,
  parameter, input, output, … (as the schema lists them).

## 5. Texts

- Name: the usual name of the item, lower case unless it is a proper name
  ("logistic growth model", "Navier-Stokes equations").
- Description: one short line that tells the item apart from similar ones.
- Long description: what the paper says about the item that the other
  answers cannot hold, including reinterpretations ("h stands for all
  hormones") and corrected errors of the paper (with the correction made
  explicit).

## 6. Evidence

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
