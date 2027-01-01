# Annotation Guide for MaRDMO Documentations (version 0.5.2)

This guide says how a paper becomes a MaRDMO documentation of mathematical
models. It is written for the LLM import and for people who annotate by
hand; both follow the same rules.

## 1. What is documented (MathModDB)

| Section | What it is |
|---|---|
| Research Field | The academic discipline the model belongs to (epidemiology, ecology, climatology). Never a method: "epidemiological modelling" is no field. |
| Research Problem | The question the model is built to answer, independent of the model: the specific phenomenon of the paper ("spread of an invasive plant species"), rather than a broad concept ("ecology of invasions"), a method or a test. Never a question about the models ("how are the growth models related"). |
| Mathematical Model | A set of formulas, with their quantities, that describes a system; it is about one research problem. |
| Mathematical Formulation | One formula of a model or task: an equation, an inequality, a boundary or initial condition, a system written as one block. |
| Quantity | What a symbol stands for (number of susceptible individuals, time, velocity), with its defining formula where the paper defines it. |
| Computational Task | What is computed with a model: a simulation, a parameter estimation, an optimisation, with its inputs and outputs. |
| Publication | The paper you read, and only this paper; the import names it. |

### Not an item

Document the model, not its analysis. What the paper derives from a model
to study it is no item of its own, also where it has a number, a name or a
figure:

- equilibria (steady states, fixed points) and the conditions for them;
- thresholds written with their formula (the basic reproduction number, a
  critical value of a parameter);
- Jacobians, eigenvalues, stability and bifurcation conditions, sensitivity
  indices, inflection points;
- bounds and estimates of solutions, existence and uniqueness results;
- the limits of a solution for large times;
- a change of variables, an approximation scheme or a framework from cited
  work that the paper uses only inside a proof or for its analysis;
- a step of a derivation: a formula that only leads from one documented form
  to the next, an integration constant, a general solution before the
  conditions are put in (an approximation made on the way is an assumption);
- a curve fitted to results of the analysis (a stability boundary as a
  function of a parameter);
- the value of a parameter computed from a formula;
- a fast or slow subsystem used only to reduce the model, unless the paper
  computes with it.

Such a result may be mentioned in the long description of the model (one
sentence, e.g. "The disease-free equilibrium is stable for R₀ < 1."). A
threshold that appears as a symbol in a documented formula (a condition
R₀ > 1 of the model) is a quantity, without its defining formula.

An asymptotic or approximate solution is documented where the paper compares
it with data or with a numerical solution; otherwise it is analysis.

Document what the paper itself uses, derives or analyses, not what it only
names, lists or proposes: a model that appears only as a citation, in an
overview of other work, in the discussion or as future work is no item, also
where its equation is written down. A cited model that the paper writes down
and computes with is documented. A review documents the models it writes
down and discusses as its subject.

### Which models

Every model the paper writes down is documented, also an intermediate step
between two others (a model with one parameter set to zero, between the
general model and a limit of that special model).

**What a model describes does not matter.** A machine learning or
statistical model that the paper introduces or studies and writes down as
formulas (a diffusion model with its stochastic differential equations, a
regression model) is a model like any other. The equations of the systems it
is applied to are models beside it, not in its place.

**One model, several forms.** Another form of the same equations is no
model of its own: a nondimensionalized system, a rescaled time, a
first-order form of a higher-order equation, the same system written in
other variables. Where the paper computes with such a form, it is a
formulation of the same model, in the same role as the original form
(both are governing equations). A nondimensionalized formulation
`nondimensionalizes` the original one, and each scaled variable is a
quantity that `nondimensionalizes` the original quantity, with its defining
formula (x̃ ≡ x/K). Other forms get no relation.

**Chosen function forms.** A model may leave a function open (a harvest
rate h(N), an incidence function g(S, I)) and the paper then chooses a form
for it (h(N) = qEN):

- If the paper fixes the form once and uses it throughout, there is one
  model. The form (a Monod law, a temperature law κ(T) = κ_0 e^{−E/(RT)}, a
  Holling response) is a formulation of its own, and every equation that
  uses it `contains` it; the function symbol (μ(S), κ(T)) is a quantity
  without defining formula. Where the paper writes the form straight into
  the equations, there is no function symbol and nothing more to document.
- If the paper states or analyses the model with the open function (results
  that hold for every h), the model with the open function is documented,
  with h as a quantity without defining formula, and every chosen form
  makes a specialized model. The chosen form is the
  assumption of `specializes`; the specialized model's equations have the
  form put in. Forms chosen together (two functions of one example) make
  one specialized model whose assumption has both formulas.
- A form chosen only for the simulations also makes a specialized model;
  the simulation task belongs to it.
- Only a function form makes a new model, never parameter values: several
  simulations with other values are tasks of the same model.

**Laws for a parameter.** An empirical correlation or law that only gives the
value of a parameter (a mass transfer coefficient from a correlation of
dimensionless numbers) is a formulation of the model that uses it, no model.

**Other relations between models.** A linearization or discretization that
the paper solves is a model that `linearizes` or `discretizes` the original
one; a linearization used only for a stability analysis is analysis. A
model made of coupled submodels that the paper also uses on their own
`contains` them.

### The items of a model

- its governing equations;
- its initial and boundary conditions (the initial condition of a delay
  equation is a function on the whole delay interval, not only a value), each
  a formulation of its own, not a line of the governing block;
- the conditions the paper states for the model to hold: constraint
  conditions (x > 0, "all parameters are positive", 0 ≤ p ≤ 1);
- the analytical solution, where the paper gives one;
- the assumptions the model rests on: an approximation it is derived under
  (quasi-steady state, small angle), a modelling assumption (a continuum, a
  white noise), linked with the role `assumes`; never a chosen function form.
  An assumption the paper states only in words ("homogeneous mixing") is no
  item: it goes into the long description of the model. Never make up a
  formula for it;
- the quantities of all their symbols, with the defining formulas the paper
  gives for them (section 3).

## 2. Search before creating

- Search every item before you create it: by its name, by synonyms, by
  the name of the formula or law, by the long form of a name ("computational
  fluid dynamics" for "CFD").
- Reuse an item only if its meaning is identical (for quantities, see the
  test in section 4). Another notation of the same formula is the same
  formula (the symbols map to the same quantities); a different but related
  formula is a new item.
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
- An item keeps its section: a quantity of the portal is no formulation, also
  where it has the name of the law.
- Every ID of the MaRDI Portal or Wikidata must come from a tool during
  this run. Never write an ID from memory.

## 3. Formulas

- Copy a formula sign by sign: every factor, prime, hat, index and every
  condition beside it. k' and k are different symbols.
- Before you write a formula, check it against the text and the
  neighbouring equations: the signs, the units of the terms, the indices.
  Where the paper has a misprint (a missing factor, a wrong index, a sign
  that contradicts another equation), write the corrected formula and say so
  in the long description ("Eq. (7) in the paper lacks the factor K;
  corrected here."). A note beside the misprinted formula is not enough.
  Correct only what the paper's own equations or numbers show to be wrong.
- One formula per formulation, in LaTeX as the MaRDI Portal shows it
  (texvc and KaTeX). MaRDMO checks every formula; a formula it rejects
  comes back as a problem to correct.
- A system of equations that the paper treats as one block is one
  formulation (`\begin{align} … \end{align}`). Its single equations are
  formulations of their own only if the paper uses one of them on its own
  (for example a specialized model that replaces one equation).
- A conservation law (the total population stays constant) is one
  constraint formula; the balancing quantity gets no defining formula of
  its own.
- Symbols: list every symbol of the formula once, with the quantity it
  stands for, also in a defining formula:
  - listed: variables, also time t, position x and the domain Ω of an
    integral; parameters; functions the paper leaves open or defines; index
    sets;
  - not listed: running indices, integration variables, standard functions,
    operators and number sets (exp, δ, ∇, ℝ).

  Different symbols stand for different quantities (A and a are two); only
  the members of an indexed family (u_e and u_i of u_a, x_i and x_{i+1}) may
  share one. An indexed symbol with a meaning of its own (`k_{-1}`) is a
  symbol of its own. A product of symbols stays a product: in ρgh there are
  three symbols, and no quantity for the product.
- A given value is a quantity, not a number in the formula: the initial
  condition is x(0) = x_0 with the quantity x_0, also where the paper then
  sets x_0 = 10.
- Definitions: a formula that only says what a quantity is (a deviation
  y ≡ Y − Y_b, a combined rate σ ≡ μ + γ, a scaled variable x̃ ≡ x/K, a
  density ρ ≡ m/V) is the defining formula of that quantity: written with
  `\equiv`, as the formula of the quantity, with its own symbols. It is not
  linked to a model or task as a formulation; the model reaches it through
  the symbol.
- Definition or law? Ask: **could the paper have chosen another formula for
  this symbol?** If not, it is a definition. If so, it is a law or a chosen
  form (Monod, Arrhenius, Holling), also where the paper writes it with ≡: a
  formulation that the equations using it contain, or, for a function the
  paper leaves open, the assumption of a specialization (section 1). A
  defining formula never carries more than the definition of its quantity.
- Properties are judged on the whole formula, not on a part of it. Set what
  is clear from the paper and the formula; a wrong property is an error, a
  missing one is not. Linear means linear in the unknowns. A formula with a
  random term is stochastic, not deterministic. A formula with a time
  derivative is dynamic, a condition at one time is not. The numerical method
  does not make an equation discrete.
- Dimensions are judged per quantity:

  | Dimensionless | Dimensional |
  |---|---|
  | counts (individuals, cells, firms, goods in pieces) | concentrations, densities, masses |
  | fractions and proportions, probabilities | money, capital, output, prices |
  | scaled variables (x̃ ≡ x/K), named dimensionless numbers | lengths, times, temperatures |
  | ratios of two quantities of the same kind, angles, what stands in exp, ln or sin | rates and rate constants (per time) |

  A formula has the dimension of its terms: a sum of counts is dimensionless,
  a condition on dimensional quantities is dimensional, also where it
  compares them with zero.
- A count is related neither to "integer" nor to "real number", in any kind of
  model. Only a quantity the paper declares to take whole-number values (the
  state of a stochastic or agent-based model, an order n ≥ 2, an index)
  specializes "integer", with a stated claim that quotes the declaration.

## 4. Quantities

- Ask: **would the formula hold for any other system?**
  - Yes: a general law stated in general (Fick's law about "a
    concentration", Newton's second law), time, physical and mathematical
    constants, named dimensionless numbers. Then the symbol stands for the
    general quantity or kind, which may be reused.
  - No: the formula describes the system of the paper (the substrate in
    this reactor, the prey of this ecosystem, the capital of this economy).
    Then the symbol stands for the specific quantity of the model ("substrate
    concentration in the chemostat"), never for its general kind.
- A model with two quantities of one kind (two flow rates, the rest and the
  reversal potential) has a specific quantity for each, never the general item
  for one of them.
- Reuse a specific quantity only if its meaning is identical, also across
  models of the same discipline (the susceptible individuals of any SIR-type
  model). A candidate from another discipline is not the same quantity:
  "reaction rate constant" is the rate constant of a chemical reaction, not
  the birth or death rate of a population.
- A specific quantity may specialize its kind (the substrate concentration
  specializes "concentration"). Write this relation only where it is clear;
  a missing one is not an error, a wrong one is.
- Every parameter of the formulas is a quantity, also one that the paper
  combines into another: for k = pq/m, the quantities p, q and m are
  documented, and k gets its defining formula. The scaled parameters of a
  scaled equation are quantities of their own.
- Independent random processes are separate quantities (two Wiener
  processes W_1 and W_2 that drive different equations).
- A mathematical function (the beta function, the Dirac delta, the
  exponential) is no quantity and no item.

## 5. Tasks

- Go through every figure and table of the paper and ask what it shows: a
  solution of a model computed, plotted or tabulated, or a fit of a model to
  data. Each is a task (or part of one), also a fit shown only in a figure.
- A task for every model whose solution the paper computes, plots or
  tabulates ("determine the concentration over time"), and for every fit of
  a model to data (parameter estimation). A simulation that uses a chosen
  function form belongs to the specialized model of that form (section 1).
- The formulas of a task: the equations it solves, their conditions, and
  the analytical solution it evaluates (`contains-analytical-solution`,
  the same formulation as in the model).
- A task links exactly the formulas its computation uses, not every formula
  of its model. Where one formula needs the result of another (a conductivity
  from collision frequencies from cross sections), link the whole chain down
  to the given values. A task that evaluates an analytical solution (a fit of the
  solution to data, a plot of it) links the solution, not the equation it
  solves; a task that solves the equation numerically links the equation
  and its conditions.
- The quantities of a task: inputs, parameters, constants, outputs (an
  estimated parameter is an output of the fit).
- Not a task: evaluating or plotting a result of the analysis (a bound, an
  equilibrium, a threshold as a function of a parameter), fitting a curve to
  results of the analysis, computing a parameter value from a formula,
  converting units, a derivation by hand, a schematic drawing, data taken from
  other work, a procedure the paper describes but does not carry out. A task
  computes a solution of a model or fits a model to data.
- The time property refers to the task's own time variable: a fit to data
  measured at given times is time-discrete; solving or evaluating a model
  over an interval (a time evolution) is time-continuous.

## 6. Relations

Links between items of different kinds are required: a model and its
formulations, a model and its research problem (every problem has a model), a research problem and its
field, the publication and every model, a task and its model.

Relations between items of the same kind (model and model, formulation and
formulation, quantity and quantity or kind, task and task, problem and
problem, field and field) are written only where the paper itself states
them or where a rule of this guide asks for them (sections 1 and 4). Do not
search the portal for candidates of such relations. A wrong relation is an
error, a missing one is not. An item is never related to itself.

- **specializes**: the special model is exactly a member of the general
  one: a parameter takes a value, a function a form, or a parameter goes
  to a limit at which the formula simply evaluates (a handling time
  T_h → 0 turns ax/(1 + aT_h x) into ax). Every solution of the special model solves
  the general one. The assumption names only what is fixed ("h(N) = qEN",
  "β = 0"), not what both models already share; a new equation of the
  special model stays in the model. An equation without its noise term
  specializes the one with it, not the reverse.
- **approximates**: the formula or model holds only approximately. That is
  the case for a limit of a variable (small angle, low concentration,
  N ≪ K), for a limit of a parameter that needs a second parameter
  rescaled with it or changes the type of equation (β → 0 with rβ
  constant, mass → 0, quasi-steady state dc/dt = 0, rapid equilibrium),
  and for anything neglected that is not a parameter. An approximation
  always has an assumption.
- Test: set the value or take the limit in the general formula. If this
  gives the special formula exactly, for all inputs, it is a
  specialization; otherwise an approximation. A rescaling or
  nondimensionalization is neither: it is another form of the same model
  (section 1). A form that is both rescaled and specialized gets no relation
  to the original.
- Every specialization or approximation has an assumption. One assumption may
  hold several formulas, and several relations may use the same one where
  exactly the same is fixed (the relation of two models and that of their
  formulas).
- **nondimensionalizes** (formulation and formulation, quantity and
  quantity), **linearizes**, **discretizes**, **contains** (model and model):
  as section 1 says. `discretizes` names the equation that was discretized.
- **contains** (formulation and formulation): an equation contains the law
  or the fixed function form it uses (section 1), and a system the paper
  writes as one block (a vector form, a numbered system) contains its single
  equations. It does not contain a form that is already put in, a definition
  or its solution.
- The model that holds under an approximation also links its assumption
  with the role `assumes`. The condition under which it holds belongs to this
  assumption, not to the general model.
- Link every condition to every model (and task) it holds for, and only
  there: its symbols occur in the formulas of that model. A specialized model
  keeps the conditions of the general model that still hold for it; a
  condition on a parameter it no longer has goes. The hypothesis of a theorem
  or of the evaluation of an integral is no condition of the model. A
  condition at the start time is an initial condition, not a constraint.
- Optimisation models: the objective is the governing equation; everything it
  is subject to (limits, balances, non-negativity) is a constraint condition.
- Formula roles in a model or task: `contains-governing-equation`,
  `contains-initial-condition`, `contains-boundary-condition`,
  `contains-constraint-condition`, `contains-coupling-condition`,
  `contains-final-condition`, `contains-analytical-solution`,
  `contains-computational-domain`, and for a model `assumes` (an assumption
  it rests on, section 1; never a chosen function form). Plain `contains`
  only for a formula that has none of these roles. Do not use
  `contains-definition`: a definition belongs to its quantity (section 3).
- A formula is linked to a model or task once, in one role. The main
  equations are linked with `contains-governing-equation`. Where the paper
  writes the system as one block, the model links the block as governing
  equation and not its single equations again; a model or task that uses
  one single equation on its own links that equation. Where the paper only
  lists the equations, there is no block: each equation is a governing
  equation.

## 7. Publication

- The import names the publication with its ID: use this ID, do not search for
  it, and write the item with its links only; MaRDMO fills in the rest.
- Link every model of the documentation from this paper:
  - **invents**: the models and tasks the paper introduces; never a model for
    which it cites a source;
  - **uses**: existing ones it applies as they are, also a model, law or
    empirical correlation it takes from cited work (the Arrhenius law, a
    standard model of the field);
  - **studies**: existing ones it examines (for example the stability of a
    known model);
  - **surveys**: a review that presents models of others;
  - **documents**: it describes something without being its origin.
- No other publication is documented, also where a model comes from one:
  linking to cited papers is left to the people who curate the documentation.

## 8. Texts

- Name: the usual name of the item, lower case unless it is a proper name
  ("logistic growth model", "Navier-Stokes equations").
- Description: one short line that tells the item apart from similar ones.
- Long description: what the paper says about the item that the other
  answers cannot hold, including reinterpretations ("h stands for all
  hormones"), results of the analysis in one sentence (section 1), and
  corrected misprints (section 3).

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
