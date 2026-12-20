# Forma

**Language specification · Draft 0.1 · 17 December 2026**

Forma is a language for applied mathematics. Define a function once, then differentiate it, draw it, optimize it or use it in a theorem. The expression keeps its meaning as it moves between those tasks. Every approximation and every claim of proof carries its own evidence.

This design is open for review. Examples specify the behavior of a future implementation. Section 02 separates agreed requirements from proposed rules.

## Contents

| Start here | Mathematical work | Implementation |
| --- | --- | --- |
| [01 The box problem](#01-the-box-problem) | [07 Exact and numerical evaluation](#07-exact-and-numerical-evaluation) | [13 Proofs and type checking](#13-proofs-and-type-checking) |
| [02 Design decisions](#02-design-decisions) | [08 Calculus and equations](#08-calculus-and-equations) | [14 Execution and adapters](#14-execution-and-adapters) |
| [03 Source and notation](#03-source-and-notation) | [09 Heat flow](#09-heat-flow) | [15 Grammar](#15-grammar) |
| [04 Types and assumptions](#04-types-and-assumptions) | [10 Optimization models](#10-optimization-models) | [16 Conformance tests](#16-conformance-tests) |
| [05 Collections and linear algebra](#05-collections-and-linear-algebra) | [11 Solvers and results](#11-solvers-and-results) | [17 Implementation plan](#17-implementation-plan) |
| [06 Functions and programs](#06-functions-and-programs) | [12 Graphics](#12-graphics) | [18 Decisions for review](#18-decisions-for-review) |

## 01 The box problem

Cut a square of side `x` from each corner of a 12 by 12 sheet. Fold up the four edges. Which cut gives the largest volume?

The base measures `12 - 2*x` on each side. The height is `x`. The endpoints 0 and 6 represent flat limiting cases, so the search includes both. The derivative, graph and optimization model all use `volume(x) := x * (12 - 2*x)^2`.

```forma
volume(x) := x * (12 - 2*x)^2
symbol x: Real

slope := factor(diff(volume(x), x))
critical := solve(slope = 0, x in interval(0, 6))
curve := plot(volume(x), x in interval(0, 6))

model Box() {
    decision cut: Real
    constraint fits: 0 <= cut <= 6
    maximize capacity: volume(cut)
}

best := solve(Box())
print(slope, critical.values)
display(curve)
if best.hasPoint then do {
    print(best.point.cut, best.objectives.capacity, best.status)
} else print(best.termination)
```

| Expression | Mathematical target | What to look for |
| --- | --- | --- |
| `slope` | `12*(x - 2)*(x - 6)` | Equivalent factorizations are valid. |
| `critical.values` | `set(2, 6)` | Both roots are in the interval. |
| `volume(0)`, `volume(2)`, `volume(6)` | `0`, `128`, `0` | Compare the endpoints too. |
| `best.point.cut` | `2` | The base is 8 by 8 and the height is 2. |
| `best.objectives.capacity` | `128` | Inspect the guarantee before claiming optimality. |

The last two rows give targets for a globally optimal result. The final conditional checks whether there is a point to print. A feasible point may still fall short of the maximum.

There is only one maximizing cut. Subtracting the volume from 128 gives `4*(x - 2)^2*(8 - x)`. Every factor is nonnegative throughout the interval, and the product vanishes only at 2. That identity justifies the global claim even if a numerical optimizer returns only a candidate.

> **The central rule.** An expression, a numerical estimate, a solver report and a checked theorem are different kinds of information. Forma keeps them distinguishable even when they display the same number.

[Section 13](#13-proofs-and-type-checking) turns this argument into a proof obligation. [Section 16](#16-conformance-tests) turns the same example into tests.

## 02 Design decisions

### Requirements from the design conversation

| Requirement | Consequence for Forma |
| --- | --- |
| A simple interface to existing mathematical software | A program uses Forma names and values throughout. Adapters can delegate work to open-source Python and R libraries, computer algebra systems and solvers. |
| Familiar mathematical notation | Function definitions and calls should read naturally to users of Maple or MATLAB's symbolic tools. Multiplication should be explicit. |
| Symbolic computation first | Support functions, multivariable calculus, integrals, ordinary differential equations (ODEs) and partial differential equations (PDEs). Attempt numerical evaluation automatically when an exact answer is unavailable and the input is sufficient. |
| Optional types with strong inference | A new symbol begins generic. Context constrains it. Authors may declare integers, real or imaginary quantities and other domains explicitly. |
| Mathematics-first programming | Combine declarative models, pure functions, composition, recursion, conditionals, loops, standard mathematical collections and user-defined data types. |
| Broad optimization semantics | Use a common modeling language inspired by AMPL. Cover linear, integer, mixed-integer, nonlinear and multi-objective problems. Reuse methods such as gradient descent, batch training and Adam where suitable. |
| Advanced graphics with short defaults | Start with a single expression. Make the layers, mappings, facets and scales associated with ggplot2 available as a figure becomes more complex. |
| Formal mathematics | Forma defines its own semantics. It can call Lean for type checking and proof verification when a faithful translation is available. Ordinary computations do not require proofs. |

### Proposed rules for this draft

The exact spellings, scope rules, type refinements, evaluation limits, return types, solver controls and proof vocabulary below are proposals. The draft also covers finite stochastic and robust models, automatic differentiation, script and notebook behavior, and an optional way to select a solver. These extend the design in directions raised during the conversation.

**How to read the specification.** Within this proposal, “must” defines an observable requirement, “may” allows an implementation choice and “should” states a recommendation. A mathematical target describes the answer to a problem. A solver with weaker capabilities must report the weaker result it obtained. Supporting a model's syntax never promises a terminating algorithm for every instance.

**Reading examples.** Each code block starts in a fresh environment unless its text explicitly refers to an earlier definition. Comments beginning with `#` explain expected results. Printed algebra may differ by a valid identity on the same domain. Diagnostics in the tables are part of the proposed interface.

## 03 Source and notation

### The small vocabulary

| Write | Meaning |
| --- | --- |
| `x := 2` | Bind a name once in this scope. |
| `f(x) := x^2` | Define a pure function. The parameter is local. |
| `f(x) = 4` or `f(x) == 4` | Construct a mathematical equality. A closed equality may reduce to a truth value. |
| `x != 0` | Assert a disequality as a proposition. |
| `symbol x: Real` | Introduce an unknown in a specified domain. |
| `var k := 0`, then `k <- k + 1` | Create and update a local cell inside a block. |
| `numeric(pi, digits: 30)` | Supply a named argument. |
| `a*b`, `2*x`, `(x+1)*(x-1)` | Multiply explicitly. |
| `f(x)`, `v[i]`, `r.point` | Call, index and select a field. |
| `1..6`, `interval(1, 6)` | Enumerate six integers or describe a closed real interval. |

Forma accepts two spellings of mathematical equality, `=` and `==`. They have the same meaning and precedence everywhere, including in comparison chains, symbolic equations and substitutions. Either side can be any expression. Equality never introduces a name or changes a value. When a proposition is decidable it can drive control flow directly.

```forma
square(t) := t^2
symbol x: Real
eq := square(x) = 9
roots := solve(eq, x)
checkNine := square(3) == 9      # true
```

Juxtaposition has no multiplication meaning. `2x` is a syntax error. `xy` is one name. `x(y)` is always a call, so calling a scalar suggests inserting `*`. Spaces can separate tokens. The longest operator wins, so `x<-1` is an update to 1 in a block. Write `x < -1` to compare against negative one.

### Source text and tokens

- Source uses UTF-8. Normalize identifiers to Unicode NFC before lookup. Names are case-sensitive. A name starts with a letter or underscore and continues with letters, combining marks, decimal digits or underscores. Word literals in the grammar are reserved. Library names use the ordinary namespace.
- A line ends at LF or CRLF. Spaces and tabs separate tokens. Outside a string, `#` starts a comment through the end of the line. Indentation is cosmetic.
- A newline or semicolon separates statements. Consecutive separators count as one. Ignore leading and trailing separators. A newline is whitespace when the innermost open delimiter is `(` or `[`. In a brace block, keep it. Put a multiline formula in parentheses.
- Match the longest valid operator. Numbers use ASCII digits 0 through 9, an optional fractional part with digits on both sides of the point, and an optional `e` or `E` exponent with an optional sign and required digits. The leading sign belongs to the expression. Tokenize `1..3` as three tokens.
- Double-quoted strings accept Unicode text and the escapes `\\`, `\"`, `\n`, `\r` and `\t`. Reject raw newlines and unknown escapes. There is no string interpolation in this draft.

### Precedence

From strongest to weakest, repeated binary operations associate to the left unless the table says otherwise.

| Level | Operators | Rule |
| --- | --- | --- |
| 1 | `f(...)` `a[...]` `r.name` | Chain from the left. |
| 2 | `^` `.^` | Right associative. A signed exponent is allowed. |
| 3 | Unary `+` `-` | Apply after a power on the right. |
| 4 | `*` `/` `.*` `./` | Multiplication and division. |
| 5 | `+` `-` | Addition and subtraction. |
| 6 | `..` | One inclusive integer range. |
| 7 | `=` `==` `!=` `<` `<=` `>` `>=` `in` | Compare adjacent operands in a chain. Evaluate each operand at most once. |
| 8–10 | `not`, then `and`, then `or` | Logical operators. |
| 11 | `if … then … else …`, `fn(…) => …` | Extend to the end of the enclosing expression. |

Thus `-2^2` gives −4, `2^-3` gives 1/8 and `2^3^2` gives 512. The chain `0 <= x <= 6` means `0 <= x and x <= 6`. Parenthesize a conditional before using its result as an operand. Definitions and updates are statements outside this precedence table.

### Names and binding

A declaration binds from its definition to the end of its lexical scope. A function may refer to itself. Other forward references, duplicate declarations in one scope and unbound names are errors. An inner binder may shadow an outer name. Qualified module names use field syntax. Function arguments are positional first, followed by unique named arguments. Binding a parameter twice, omitting a required argument or using an unknown option is an error.

A symbol declaration is enough to start algebra. Formula operations such as `diff(e, x)` refer to an existing symbolic variable. Comprehensions, indexed model members, loops and reductions such as `sum(i in I, e)` introduce a fresh index scoped to their body. This avoids creating a new mathematical variable by misspelling an old one.

**Calls with mathematical syntax.** Resolve the callee before evaluating the arguments. A registered special form receives its argument syntax before simplification. For example, `subst(e, x = x)` sees a replacement pair even though an ordinary equality test would return true. Similarly, `solve`, `root`, `ode`, `pde` and `plot` receive the named variable and domain in `x in interval(a, b)`. They restrict an existing symbol. A reduction resolves its domain outside the new binder and its body inside it. The rule follows the resolved declaration through module qualification. A user function shadowing a library name follows ordinary call rules. Special forms cannot be passed as ordinary first-class function values.

## 04 Types and assumptions

### A symbol is an unknown, a parameter is a placeholder

```forma
symbol a, x: Real, k: Int, z: Imaginary
square(t) := t^2

u := square(3)              # 9
v := square(im)             # -1
p := a + 1                  # constrains a to support addition
q := assuming x >= 0 { simplify(sqrt(x^2)) }
r := simplify(sqrt(x^2))    # abs(x)
```

Here only `a` lacks an annotation. The name `a` has one shared unknown type in this scope. The parameter `t` is fresh at each call to `square`. The assumption authorizes the simplification in `q` and remains attached to that result. It gives no permission to simplify `r` in the same way.

### Domains, representations and shapes

| Type or form | Meaning |
| --- | --- |
| `Int`, `Rat`, `Real`, `Complex` | Mathematical integers, rationals, reals and complex numbers. The exact inclusions run from left to right. |
| `Imaginary` | Values of the form `r*im` for real `r`, including zero. The constant `im` satisfies `im^2 = -1`. |
| `Binary` | Integer refinement with values 0 and 1. It is useful for decisions and distinct from logical truth. |
| `Bool`, `Prop` | Decided truth values and mathematical propositions. A Boolean embeds into a proposition. An unresolved proposition cannot supply a Boolean decision. |
| `String`, `Unit` | Immutable text and the single result of an action without a return value. |
| `Vec[n, T]`, `Mat[m, n, T]`, `Tensor[d1, d2, d3, T]` | Rectangular arrays. Source dimensions are nonnegative integer literals or names denoting nonnegative integers. Tensor rank is the number of dimensions. |
| `Seq[T]`, `Set[T]`, `Interval` | Ordered sequence, unordered collection of distinct elements and a continuous real interval. |
| `Function[A, B]` | Pure unary function from `A` to `B`. More input types may precede the final result type. |
| `Approx[T]` | An approximation to a value in `T` with precision and provenance. It cannot be silently reinterpreted as exact. |

The constants `pi` and `e` denote exact real numbers. Integer literals are arbitrary precision. Finite decimal and scientific literals denote exact decimal rationals, so `0.1 + 0.2 = 0.3` is true. `1/2` is rational division. Exact rational results are reduced with a positive denominator. A backend must mark rounded floating-point input as approximate on import. Exact machine integers can be imported losslessly.

Lossless numeric widening is implicit. Narrowing needs a check, for example `asInt(6/3)` succeeds and `asInt(3/2)` fails. A statically known member of a refinement can satisfy its annotation directly. A general complex number has no implicit ordering. Complex equality, magnitude and comparison of real parts are separate operations. The result of `im + 1` is complex.

**Approximations and signatures.** An annotation such as `Real` specifies a mathematical domain. A compatible numerical function may lift its operations to `Approx[Real]` when given approximate data, and its dependent result keeps that qualifier. For a request that can fall back to numerics, the type checker tracks that its value may be approximate. When exactness is essential, check the result kind or require `exact(...)` at the request site. No lifting is permitted for an exact proof, an array index or an integer decision domain.

### Inference procedure

1. Give every unannotated binder a fresh type variable. An annotation is a constraint. Introduce fresh dimension variables for unknown shapes.
2. Collect requirements from uses, including scalar domains, valid operations, dimensions, purity and the expected result. Unify equalities and choose the least lossless common domain where one exists. Keep unresolved requirements on symbolic terms.
3. Generalize variables of a pure function definition that are independent of its environment. Captured symbols and mutable cells keep their original types. A recursive call uses the same parameter types inside its definition.
4. Before a concrete operation, discharge remaining requirements or ask for the smallest missing annotation. Never pick a result-changing overload by backend availability. A shape mismatch known statically is an error. A dynamic mismatch fails before the operation runs.

For example, `f(t) := t*t` can specialize to a scalar product or a square matrix product. Differentiation with respect to an unconstrained variable in the real calculus library imposes a continuous real domain. A declared `Int` cannot meet that requirement by widening the values of its samples. A model's unresolved scalar decision takes the continuous real domain at model elaboration unless it has an explicit discrete domain.

### An inference trace

```forma
symbol x
f(t) := t^2 + 1
expression := f(x)
slope := diff(expression, x)
atThree := subst(slope, x = 3)
```

| Step | What the checker learns |
| --- | --- |
| Declare `x` | Allocate a symbolic identity with an open domain. |
| Define `f` | Keep the requirements for squaring and adding 1 on its parameter. |
| Bind `expression` | Apply those requirements to this particular `x`. Other calls to `f` remain independent. |
| Differentiate | The default real derivative requires `x: Real`. The derivative is `2*x`. |
| Substitute | The integer 3 embeds into the inferred real domain. The exact value is 6. The symbol `x` remains unassigned. |

A solution request for an unannotated variable must preserve domain alternatives if they change the answer. For example, `x^2 = -1` has different solution sets over the reals and the complex numbers. With no domain information, return a conditional description or request a domain. The absence of a real root never authorizes implicit promotion of the problem to a complex one.

### Conditions travel with expressions

A type specifies possible values. A condition records when a particular expression or transformation is valid. Operations accumulate necessary guards, and simplification may discard a guard only when it follows from the remaining context. Substitution must check guards **before** returning a value.

```forma
symbol x: Real
ratio := simplify(x/x)             # 1 with the guard x != 0
domain := conditions(ratio)        # x != 0
good := subst(ratio, x = 5)        # 1
safe := if x = 0 then 0 else x/x
atZero := subst(safe, x = 0)       # 0
```

Substituting zero into `ratio` yields `E_DOMAIN`. The guard on the else branch of `safe` applies only when that branch is selected. `assuming P { expression }` adds a lexical hypothesis. On exit, any dependence on `P` must remain visible as a condition or be independently discharged. Detectable contradictions raise `E_CONFLICT`. An undecided consistency check must be reported as unresolved if the requested operation depends on consistency.

The operational rule for a partial scalar expression is to carry a pair of a term and its validity condition. For `a/b` combine the guards of both operands with `b != 0`. For `if P then a else b`, require a defined predicate, the guard of `a` whenever `P` holds, and the guard of `b` whenever `P` fails. A simplifier must establish equal values on the original domain and preserve that domain. A backend returning a more restrictive formula must supply the omitted cases or report a partial result.

Use the principal nonnegative real square root on nonnegative real inputs. Outside the real domain report a domain failure, unless the caller explicitly selects complex arithmetic, for example `sqrt(complex(-1))`. Complex square root uses the principal branch. `log` on reals requires a positive argument. Division by zero and the scalar expression `0^0` are undefined. Integer powers use repeated multiplication, with reciprocals for negative exponents. A reduced rational exponent with odd denominator uses the real odd root for a negative real base. Other noninteger powers of a negative real require an explicit complex domain. For nonzero complex bases, use the principal logarithm for noninteger powers. Zero raised to a positive real power gives zero. A transformation such as `log(a*b) = log(a) + log(b)` needs valid domain hypotheses.

## 05 Collections and linear algebra

```forma
v := [1, 2, 3]
squares := [j^2 for j in 1..3]
A := [[1, 2, 3], [4, 5, 6]]
b := A * v                       # [14, 32]
corner := A[2, 3]                # 6
norm2 := dot(v, v)               # 14
weights := v ./ 6                # [1/6, 1/3, 1/2]
energy := sum(j in 1..3, v[j]^2) # 14
```

**Indexing.** Positions start at 1. A vector of length `n` has indices `1..n`. A rectangular nested literal has one axis per nesting level, with the outermost axis first. Require one in-bounds integer per axis for scalar indexing. An out-of-bounds read raises `E_INDEX`. A literal with unequal row lengths raises `E_SHAPE`. Use `seq(seq(1), seq(2, 3))` for variable-length members. An empty vector needs its element type from context when an operation depends on that type.

**Iteration.** `a..b` steps by one and is empty if `a > b`. `range(a, b, step: s)` includes the endpoint only if reached and rejects zero step. `interval(a, b)` requires real endpoints with `a <= b`. An interval cannot drive a finite loop. `set(2, 1, 2)` has two elements, and `seq(2, 1, 2)` has three. For sets with undecidable equality, cardinality may remain symbolic. Order-sensitive iteration over a set requires an explicit ordering.

**Reductions.** `sum(i in I, f(i))`, `product(i in I, f(i))` and `mean(i in I, f(i))` bind `i` only in the body. A finite empty sum is zero and an empty product is one in the inferred domain. An empty mean raises `E_DOMAIN`. Reductions over an unordered set require an order-independent mathematical operation. Record the evaluation order when it can affect rounded results.

| Operation | Contract |
| --- | --- |
| `A + B`, `A - B` | Equal shapes and compatible scalar domains. |
| `c*A`, `A*c`, `A/c` | Scalar scaling, with a nonzero divisor for division. |
| `A*B`, `A*v` | Matrix product and matrix times column vector. Inner dimensions agree. |
| `dot(u, v)` | Equal-length vectors. Conjugate the first input for complex scalars. Plain `u*v` between vectors is ambiguous and rejected. |
| `A.*B`, `A./B`, `A.^B` | Elementwise operations on equal shapes or with one scalar. No other automatic broadcasting. |
| `A^n` | Square matrix and integer exponent. Exponent zero gives identity. Negative exponents require invertibility. |
| `transpose(A)`, `adjoint(A)` | Swap matrix axes, with conjugation for the adjoint. |
| `det(A)` | For a square numeric matrix, sum the products selecting one entry per row and column, multiplying each by the sign of its permutation. |
| `permanent(A)` | Sum the same products with coefficient +1 for every permutation. The reference implementation reports `E_LIMIT` above order 12. |
| `linearSolve(A, b)` | Solve a linear system and report a unique solution, an affine family, inconsistency or an unresolved rank test. |

For `A := [[2,3],[5,7]]`, `det(A)` is −1 and `permanent(A)` is 29. Both operations accept symbolic numeric entries and carry all input guards and approximation status through cancellation. For real `x`, both results on `[[1,1/x],[0,1]]` equal 1 where `x != 0`. Reject nonsquare shapes with `E_SHAPE` and nonnumeric entries with `E_TYPE`.

Higher-rank tensors support indexing, elementwise operations, `reshape` with the same element count in last-index-fastest order, and `contract(A, B, axesA, axesB)` over paired equal extents. Remaining axes of `A` precede the remaining axes of `B`. Reject repeated or mismatched contraction axes.

## 06 Functions and programs

### Composition, recursion and records

```forma
record Point {
    x: Real
    y: Real
}

radius(p: Point) := sqrt(p.x^2 + p.y^2)
square(t) := t^2
distance2 := compose(square, radius)
d := distance2(Point(3, 4))                 # 25

shifted := map(fn(t) => t + 1, [1, 2, 3])   # [2, 3, 4]
factorial(n: Int): Int := if n = 0 then 1 else n*factorial(n-1)
six := factorial(3)                         # 6
```

A record introduces a nominal immutable type and a constructor with the declared field order. A constructor accepts positional or named fields under the ordinary call rules. A function closes over lexical bindings. `compose(f, g)(x)` means `f(g(x))`. `map` preserves the input order and shape for a vector of scalars mapped to scalars. Function arguments evaluate once from left to right, except for documented binding and evaluation forms.

The factorial definition deliberately illustrates a partial program. At a negative input the recursion never reaches zero. Pure functions may diverge. A symbolic evaluator should leave a recursive call unevaluated when unfolding would require an unknown branch. Proof translation requires a separate argument for termination and definedness.

### Records with inferred fields

```forma
record Sample {
    time: Real
    value
}

scalar := Sample(0, 21)
pair := Sample(1/2, [18, 17])
reading := pair.value[2]          # 17
```

Each unannotated field introduces an independent type parameter, in declaration order. The constructor infers those parameters afresh. The first value above has type `Sample[Int]` and the second has type `Sample[Vec[2, Int]]`. The annotation on `time` applies to both. In a function parameter, writing `s: Sample` leaves the record's type arguments open to inference. Authors may omit all field annotations.

### Local state

```forma
sumSquares(n: Int) := do {
    var total := 0
    for j in 1..n {
        total <- total + j^2
    }
    total
}

halveCount(n: Real) := do {
    var value := n
    var steps := 0
    while value > 1 {
        value <- value / 2
        steps <- steps + 1
    }
    steps
}

a := sumSquares(4)     # 30
b := halveCount(9)     # 4
```

A block creates a scope and returns its last expression, or `Unit` after a declaration, update or loop. `var` creates a local cell with a stable type. Only `<-` can change that cell. A cell cannot escape or be captured by a nested function. The left side of an update must name a local cell. A loop evaluates its iterable once, gives each iteration a fresh binder and runs in iteration order. A `while` loop tests before each iteration.

### Branches and effects

- A decided `if` evaluates only its selected branch. Check both branch types and use their least compatible common type. Pure symbolic conditions may leave a piecewise expression. Preserve each branch's own domain.
- An unresolved condition cannot choose between effects, control a `while` loop or decide which cell updates occur. Report `E_UNDECIDED`. `and` and `or` short-circuit on a decisive left operand. Keep symbolic logic pure.
- An ordinary function cannot perform I/O, mutate external state, inspect a clock or draw from an implicit random stream. Local computation with isolated mutation is allowed. Reproducible sampling requires an explicit seed.
- A `proc` declares effects. Only a procedure or top-level driver can call an effectful operation such as `show`, `display`, `save` or `print`. The mathematical part of a model, plot or theorem must remain pure.

```forma
proc report(x: Real) {
    print("Input", x)
    print("Square", x^2)
}
report(5)
```

A computation request such as `solve` creates a report for a fixed execution context. Dispatch that observes time limits, changing runtime configuration or nondeterministic behavior is effectful and must stay at top level or inside a procedure. A pure definition may construct the model or request data without running such a method.

## 07 Exact and numerical evaluation

### The default decision

Forma starts with exact meaning. A numerical fallback is a response to a well-posed request for a computable value. A missing boundary condition, a domain error or an unresolved mathematical variable requires a different response.

| Situation | Required behavior in automatic mode |
| --- | --- |
| Exact simplification succeeds | Return the exact value and any remaining conditions. |
| A symbolic operation has unresolved parameters | Keep a symbolic or conditional result. Never assign sample values to the parameters. |
| A value is requested, the exact attempt exhausted its budget, and a suitable numerical method has all required data | Run that method. Mark its result approximate and record why the switch occurred. |
| An operation is invalid on the requested domain | Issue a domain diagnostic. Never repair it by changing domains silently. |
| The algorithm lacks information or a compatible implementation | Identify the missing data or unsupported operation. |
| A theorem or exact check is requested | Keep an unresolved obligation when exact evidence is missing. Numerical fallback is disabled. |

The exact attempt has a finite, configurable work budget. Each implementation publishes the unit and default for this budget and records the amount spent. An explicit numerical method such as `method: "adam"` requests numerical execution directly. It conflicts with an enclosing `exact` request. Its exhaustion says nothing about the existence of a closed form. A valid closed form containing a supported special function counts as exact. An unchanged integral or root request counts as pending. A caller asking for a symbolic description can keep an implicit solution. A caller asking for a number needs an evaluable value.

For optimization, the first step is to construct and simplify the model exactly and identify applicable analytical methods. Automatic selection may proceed to a numerical solver after this bounded analysis. It need not try symbolic elimination of a large mixed-integer program. For a request that can only be met numerically, the trace should identify that decision.

### Controlling a request

```forma
symbol t: Real
a := 1/3 + 1/6                                     # 1/2
b := exact(integrate(t^2, t, 0, 1))                # 1/3
c := numeric(pi, digits: 30)
d := root(t + sin(t) = 1, t in interval(0, 1))
evidence := info(d)
```

- `exact(request)` forbids rounded input and numerical fallback. If the calculation stays open, retain the exact unevaluated expression with status `unresolved`. Applying `exact` to an already approximate value raises `E_INEXACT`.
- `numeric(request, digits: p)` asks for an approximation with a target of `p` significant decimal digits. The default is 16. For a structured request, this mode applies to the mathematical quantities being computed. It preserves discrete keys, logical fields, method names and report structure. The evaluator may simplify exact subexpressions first. `p` is a target, never a guarantee of correct digits. Report insufficient precision or unsupported precision when appropriate.
- These forms set the evaluation context **before** running their argument. They cannot undo a previous rounding step. Explicit nested mode changes inside a conflicting mode raise `E_MODE`.
- Approximate operands propagate their status through dependent calculations. Approximate display uses `≈`. Exact equality with uncertain inputs stays undecided unless evidence settles it. Use `near(a, b, atol: A, rtol: R)` for a numerical test on represented values, defined by `abs(a-b) <= A + R*max(abs(a), abs(b))` with nonnegative tolerances.
- For iterative scalar methods the draft defaults to absolute and relative tolerances of `1e-10` when no accuracy is specified. For an explicit digits request, use method-specific tolerances consistent with that target and record them. A method must identify its stopping test. A residual tolerance alone does not establish the number of correct solution digits.

### Inspecting evidence

`info(value)` exposes a uniform record. It reports `kind` (exact, symbolic, approximate or unresolved), `conditions`, `mode`, `method`, `precision`, `error`, `reason` and a reproducibility record. A field without a meaningful value is marked unavailable. Error information distinguishes a rigorous enclosure, an estimated error and an observed residual. An estimate cannot be printed as a rigorous bound.

For example, the following is one possible trace for `info(d)` in the root example. The values are illustrative. Other algorithms and equivalent exact answers are allowed.

```text
kind         "approximate"
mode         "auto"
reason       "exact budget exhausted"
method       "bisection"
domain       interval(0, 1)
value        ≈ 0.5109734294
error        estimated absolute error below 1e-10
```

The value here is rounded for display. The reported error refers to the stored result. This trace describes the running method's estimate. The separate rational argument in [Section 09](#09-heat-flow) establishes a checkable interval for the true root.

Numerical fallback must preserve the original question. For example, an algorithm finding one zero is suitable for `root`. It cannot silently satisfy a request to enumerate **all** zeros. Sampling a plot is an explicitly numerical rendering operation and leaves its source expression untouched.

## 08 Calculus and equations

### Symbolic calculus

```forma
symbol x: Real, y: Real
f(x, y) := x^2*y + sin(y)
g := grad(f(x, y), [x, y])
H := hessian(f(x, y), [x, y])
J := jacobian([x*y, x + y], [x, y])
mixed := diff(diff(f(x, y), x), y)
area := integrate(integrate(x + y, x, 0, 1), y, 0, 2)
```

| Result | Exact value |
| --- | --- |
| `g` | `[2*x*y, x^2 + cos(y)]` |
| `H` | `[[2*y, 2*x], [2*x, -sin(y)]]` |
| `J` | `[[y, x], [1, 1]]` |
| `mixed` | `2*x` |
| `area` | `3` |

| Operation | Contract |
| --- | --- |
| `diff(e, x)`, `diff(e, x, n)` | Differentiate with respect to the indicated free variable. Other independent symbols remain fixed. Integer order zero returns the input. Negative orders fail. |
| `grad(e, vars)` | Scalar input. Return partial derivatives in the supplied variable order. |
| `jacobian(v, vars)` | Rows correspond to outputs, columns to variables. |
| `hessian(e, vars)` | The Jacobian of the gradient in the same order. Require justification before exchanging mixed derivatives. |
| `integrate(e, x)` | Return one antiderivative on each valid connected domain, up to an additive expression independent of `x`. Display the convention explicitly. |
| `integrate(e, x, a, b)` | Oriented definite integral. Reversed bounds negate the result. Test singularities and convergence before ordinary quadrature. |
| `limit(e, x, a, side: "left")` | One-sided limit. Default `"both"` requires the two sides to agree. |
| `subst(e, x = a, y = b)` | Simultaneous, capture-avoiding substitution of free occurrences, including guards. |
| `simplify(e)`, `factor(e)`, `expand(e)` | Preserve values and definedness under the current assumptions. A rewrite may expose a necessary guard. |

In a definite integral the variable binds occurrences in the integrand, using its declared domain. It does not bind occurrences in the limits. In `subst`, evaluate the right sides in the original environment. Rename bound variables when necessary to prevent capture. Derivative variables must be distinct in a variable list.

Automatic differentiation may evaluate a derivative of a supported pure differentiable program. It must respect the actual branches and domain of the program. At a kink such as `abs(x)` at zero, report a missing derivative or require an explicit generalized derivative convention. A finite difference is a numerical estimate and needs a step policy. A formal derivative and a sampled gradient have different result kinds.

### Equations and systems

```forma
symbol x: Real, y: Real
pair := solve([x + y = 5, x - y = 1], [x, y])
zeros := solve(x^2 = 4, x in interval(0, 3))
one := root(cos(x) = x, x in interval(0, 1))
```

`solve` on equations targets their full solution set in the stated domains. For one variable, `.values` contains scalars. For several, it contains vectors ordered like the unknowns. Here `pair.values` is `set([3, 2])` and `zeros.values` is `set(2)`. Infinite answers may use a parametric family or a predicate. The report’s `.coverage` is `complete`, `partial` or `unknown`. An empty partial result cannot establish absence of solutions.

`root` seeks one admissible scalar. If nonexistence is established in the requested domain, report `E_NO_ROOT`. An unsuccessful search without that evidence is unresolved. In the last example the value is approximately 0.739085133215161. A bracketed numerical method must check its own preconditions, including continuity where required. A returned numerical root preserves any bracket, residual and method in `info`. A sign change across a pole is insufficient evidence.

### Differential equations

`unknown` introduces an uninterpreted function signature. Its formal parameter names are local to the signature. Declare independent variables separately. `ode` and `pde` construct problems. Their arguments are a single equation or vector of equations, the unknown function, independent-variable domains and a vector of initial or boundary conditions.

```forma
symbol t: Real
unknown y(t: Real): Real
decay := ode(diff(y(t), t) = -2*y(t), y,
             t in interval(0, 4), [y(0) = 3])
answer := solve(decay)
```

The exact solution is `3*exp(-2*t)`. Substitution yields a derivative of `-6*exp(-2*t)` and starting value 3. A successful single-function report exposes a callable `.solution`. Thus `answer.solution(0)` returns 3 for the exact solution. An approximate solution records its mesh or step policy, interpolant, error information and valid domain. Reject out-of-domain evaluation by default. Return a conditional family if the symbolic data admit free constants. Request missing data before numerical integration. A failure to find a solution cannot establish nonexistence.

A numerical request may name a time stepper, mesh and error targets explicitly. For example, continuing the decay problem above, `numeric(solve(decay, method: "rk4", step: 1/100))` requests the classical fourth-order Runge–Kutta formula on a fixed grid. The report distinguishes computed nodes from interpolation. A `step` must be positive and the last step shortens to the endpoint if necessary. Fixed step size alone supplies no error certificate.

## 09 Heat flow

Consider a unit rod with cold ends. Let the diffusivity be `k*(1 + cos(t))/pi^2` with positive `k`. Start the rod with a sine-shaped temperature profile. The same equations test a PDE solver, an ODE reduction and a numerical root finder.

### Write the boundary value problem

```forma
symbol x: Real, t: Real, k: Real
unknown u(x: Real, t: Real): Real
D(t, k) := k*(1 + cos(t))/pi^2
rod := assuming k > 0 {
    pde(diff(u(x, t), t) = D(t, k)*diff(u(x, t), x, 2),
        u, [x in interval(0, 1), t in interval(0, 1)],
        [u(0, t) = 0, u(1, t) = 0, u(x, 0) = sin(pi*x)])
}
answer := solve(rod)
```

A solver may return an exact expression, a conditional result or an unsupported request. A numerical solver needs a concrete `k` and a suitable space and time discretization. Automatic mesh selection must report what it used. Changing a boundary condition to accommodate a method is forbidden.

### Derive an independent check

Use the form `u(x, t) = sin(pi*x)*a(t)`. Its second spatial derivative is `-pi^2*u(x, t)`. Matching the sine coefficients leaves `a'(t) = -k*(1 + cos(t))*a(t)` with `a(0) = 1`. Integration gives `a(t) = exp(-k*(t + sin(t)))`. Direct substitution checks the original problem, including the endpoints where division by the sine would fail.

```forma
symbol x: Real, t: Real, k: Real
amplitude(t, k) := exp(-k*(t + sin(t)))
temp(x, t, k) := sin(pi*x)*amplitude(t, k)
u := temp(x, t, k)
D := k*(1 + cos(t))/pi^2

residual := simplify(diff(u, t) - D*diff(u, x, 2))
sensitivity := simplify(diff(u, k))
heat := integrate(u, x, 0, 1)
center := numeric(temp(1/2, 1, 1), digits: 15)
crossing := numeric(root(t + sin(t) = 1, t in interval(0, 1)), digits: 15)
average := numeric(integrate(amplitude(t, 1), t, 0, 1), digits: 15)
```

| Quantity | Reference value |
| --- | --- |
| PDE residual | `0` |
| Sensitivity to `k` | `-(t + sin(t))*u` |
| Total heat at time `t` | `2*amplitude(t, k)/pi` |
| Center temperature at `t = 1`, `k = 1` | ≈ 0.158583979825949 |
| Time when the center first reaches `1/e` for `k = 1` | ≈ 0.510973429388569 |
| Mean center temperature over the unit time interval for `k = 1` | ≈ 0.441348384106590 |

### From a numerical answer to a checkable bound

The function `t + sin(t) - 1` is strictly increasing on the unit interval since its derivative is `1 + cos(t) > 0`. The zero lies strictly between `L = 5109734293885/10^13` and `H = 5109734293886/10^13`.

One way to verify those signs uses only rational endpoint arithmetic after establishing the sine bounds. Let `S11` and `S13` denote the sine Taylor polynomials through degrees 11 and 13. On this interval the alternating series gives `S11(t) <= sin(t) <= S13(t)`. Check `L + S13(L) < 1` and `H + S11(H) > 1`. Continuity and monotonicity then establish a unique crossing in that interval. This is a proof outline. To report a checked bound, Forma would also need checked versions of the analytic facts.

## 10 Optimization models

### A model is a value

A model declaration defines a constructor. Calling it binds data and produces an immutable mathematical problem. `solve` requests a computation. Different methods may inspect the same model without modifying it.

| Model member | Meaning |
| --- | --- |
| Constructor parameter | Fixed input for one model instance. |
| `require P` | Data precondition, checked at instantiation. Failure reports bad input. |
| `name := expr` | A pure derived expression. It may depend on previous decisions. |
| `decision x: Real` | A free real scalar unless constrained. No implicit nonnegativity. |
| `decision x[i in I]: Int` | One integer unknown for each index in the finite set or range. |
| `constraint name: P` | A condition every feasible point must satisfy. |
| `minimize name: expr`, `maximize name: expr` | A named real-valued scalar objective. No objective means feasibility only. |

Members have unique names. Each index ranges over data known at instantiation. Later index domains may depend on earlier indices. A named family expands over all valid tuples, with an empty family contributing no constraints. Index keys are retained in the returned point. The order of a set must never change which key names a decision.

A `require` predicate must depend only on data. If undecided, defer construction or request the missing data. Never turn it into a decision constraint. The guards of all active objective and constraint expressions restrict the feasible domain. For instance, minimizing `x/x` over a closed interval containing zero still excludes zero. Preserve the exclusion through rewriting and dispatch, or report the unsupported feature. A strict inequality must never be replaced by an arbitrary numerical margin.

### From a linear program to an integer program

```forma
model Workshop(hours, material) {
    require hours >= 0 and material >= 0
    decision a
    decision b
    constraint physical: a >= 0 and b >= 0
    constraint labor: 2*a + b <= hours
    constraint stock: a + 2*b <= material
    maximize profit: 3*a + 2*b
}
allocation := solve(Workshop(10, 9))
```

Here both decisions default to continuous real quantities. The optimum is `a = 11/3`, `b = 8/3`, profit `49/3`. A short certificate multiplies the labor inequality by `4/3` and the stock inequality by `1/3`. Adding them gives `3*a + 2*b <= 49/3`, and the proposed allocation attains the bound.

If only whole units can be made, change the declarations to `decision a: Int` and `decision b: Int`. The objective is now integral, so the same upper bound tightens to 16. The feasible point `a = 4`, `b = 2` earns 16. The expression for profit and both resource constraints are identical across the two models.

### An indexed mixed-integer model

Three production lines have start-up costs, capacities and unit costs. Decide which lines to start and how much each should produce. A binary activation and a continuous quantity share a capacity constraint.

```forma
model Supply(demand: Real) {
    require demand >= 0
    lines := 1..3
    cap := [4, 6, 8]
    fixed := [8, 11, 17]
    unit := [3, 2, 1]
    decision use[i in lines]: Binary
    decision q[i in lines]: Real
    constraint nonnegative[i in lines]: q[i] >= 0
    constraint capacity[i in lines]: q[i] <= cap[i]*use[i]
    constraint balance: sum(i in lines, q[i]) = demand
    minimize cost: sum(i in lines, fixed[i]*use[i] + unit[i]*q[i])
}

plan := solve(Supply(19/2))
```

For a report attaining the optimum, `plan.point.use = [1, 0, 1]`, `plan.point.q = [3/2, 0, 8]` and `plan.objectives.cost = 75/2`. A direct check enumerates all eight activation patterns. Zero or one active line cannot meet demand. For each feasible pattern, fill the cheapest open line first.

| Active lines | Quantities | Fixed charge | Variable cost | Total |
| --- | --- | --- | --- | --- |
| 1 and 2 | `[7/2, 6, 0]` | 19 | 45/2 | 83/2 |
| 1 and 3 | `[3/2, 0, 8]` | 25 | 25/2 | **75/2** |
| 2 and 3 | `[0, 3/2, 8]` | 28 | 11 | 39 |
| 1, 2 and 3 | `[0, 3/2, 8]` | 36 | 11 | 47 |

A demand of 19 satisfies the input precondition and is infeasible because total capacity is 18. A demand of −1 violates the precondition before solving. Those two outcomes require different reports.

### Multiple objectives

Insert this member after `minimize cost` in `Supply`. The additional objective charges each line for its emissions.

```text
minimize emissions: sum(i in lines, [1, 3, 5][i]*q[i])
```

A model with two or more objectives needs an explicit policy. The following calls assume the extended version of `Supply`.

```forma
preferred := solve(Supply(11), policy: lex("cost", "emissions"))
blend := solve(Supply(11), policy: weighted(cost: 1, emissions: 1/10))
front := solve(Supply(11), policy: pareto(limit: 20))
```

- **Lexicographic.** List each objective exactly once. Optimize in that order. Preserve each higher-priority optimum before moving to the next. Any allowance for degradation must be explicit and reported. An unproved higher-priority value makes all subsequent conclusions conditional. At demand 11, `[3, 0, 8]` and `[0, 3, 8]` both cost 42. Their emissions are 43 and 49, so the first wins.
- **Weighted.** Convert maximization to minimization by negation, multiply by user-supplied nonnegative weights and sum. Require one weight per objective and at least one positive weight. Authors choose units and scaling.
- **Pareto.** Return candidate points with coverage information. A point dominates another if it is no worse in all objectives and strictly better in at least one, respecting each direction. Samples may be nondominated among returned points only. Report global nondominance and completeness separately, each with its evidence. A cap of 20 bounds the number returned.

### Nonlinear fitting

```forma
model Fit(xs: Vec[4, Real], ys: Vec[4, Real]) {
    decision w: Real
    decision b: Real
    minimize loss: mean(i in 1..4, (w*xs[i] + b - ys[i])^2)
}

data := Fit([0, 1, 2, 3], [1, 3, 5, 7])
direct := solve(data)
trained := solve(data, method: "adam", start: point(w: 0, b: 0),
                 rate: 0.05, batch: 2, steps: 2000, seed: 17)
```

The squared objective is quadratic in the decisions. The exact target is `w = 2`, `b = 1`, loss zero. Two distinct inputs already determine this line, and a sum of squares cannot improve on zero. The training run is an alternative numerical experiment. Its final iterate need not attain the target.

For a nonquadratic fit, replace the residual with `w*exp(b*xs[i]) - ys[i]`. The declaration of the decisions and the solve interface are unchanged. The structure analysis and possible guarantees change.

### Stochastic and robust decisions

Reserve capacity once at price 3. After demand is revealed, buy any shortfall at price 5. Demand is 1 or 3 with equal probability. Sharing `reserve` across scenarios expresses the information available when the first decision is made.

```forma
model Reserve() {
    scenarios := 1..2
    demand := [1, 3]
    decision reserve: Real
    decision extra[s in scenarios]: Real
    constraint initial: reserve >= 0
    constraint recourse[s in scenarios]: extra[s] >= 0
    constraint cover[s in scenarios]: reserve + extra[s] >= demand[s]
    minimize expected: 3*reserve + (5/2)*sum(s in scenarios, extra[s])
}
expectedPlan := solve(Reserve())
```

The expected-cost solution reserves 1, then buys `[0, 2]` at expected total cost 8. For a worst-case decision replace the objective with these members.

```text
decision worst: Real
constraint bound[s in scenarios]: worst >= 5*extra[s]
minimize robust: 3*reserve + worst
```

Now reserve 3, buy `[0, 0]` and pay 9 in the worst case. Giving the initial decision a separate index per scenario would incorrectly permit advance knowledge of demand. With more stages, bind decisions to observed histories or impose equalities across indistinguishable scenarios.

These finite constructions define the baseline uncertainty semantics. A continuous uncertainty set needs a valid reformulation or an explicitly requested approximation with its own coverage statement. Silent sampling is forbidden.

## 11 Solvers and results

### Selection and controls

The default route examines variable domains, constraints, data shape, objective structure, known convexity, differentiability, requested guarantees and available resources. A classifier must retain “unknown” when it cannot establish a property. Shape alone cannot establish convexity.

| Recognized problem | Candidate strategy | Required caution |
| --- | --- | --- |
| Linear continuous | Linear programming or exact elimination | Retain primal feasibility, bounds and solver tolerances. |
| Linear with discrete decisions | Mixed-integer search with valid bounds | An LP relaxation can give a bound. A fractional point fails integrality. |
| Smooth quadratic or convex | Suitable quadratic or convex optimization | Justify convexity and the optimality conditions actually used. |
| Smooth nonlinear | Gradient descent, Newton-type or constrained methods | A stationary point can be a saddle. |
| Finite sum or mean of differentiable losses | Full-batch, mini-batch, stochastic gradient descent or Adam | Record sampling and optimizer parameters. Validate against the full objective. |
| Nonsmooth, nonconvex or mixed-integer nonlinear | A compatible specialized, global or local method | Expose any unresolved bound, nonsmoothness or missing global guarantee. |

For differentiable objectives, prefer available exact derivatives or automatic differentiation. Report numerical derivative approximations explicitly. A requested method must preserve constraints, integrality and objective policy. In particular, plain Adam cannot take a mixed-integer model and ignore the binary decisions. If no compatible route exists, return `unsupported` with the offending feature.

`solve(problem, ...)` accepts the following proposed options. An omitted option uses an advertised default for the selected method. The table covers optimization requests. Equation and differential-equation solvers may expose different arguments. The execution record expands every default.

| Option | Meaning |
| --- | --- |
| `method`, `backend` | Default `"auto"`. A specific choice is binding. Backend identifiers are optional advanced configuration. |
| `policy` | Resolves multiple objectives with `lex`, `weighted` or `pareto`. |
| `start` | Named decision values supplied by `point(...)`. Check shapes, keys and the method's initialization requirements. |
| `atol`, `rtol`, `gap` | Nonnegative absolute, relative and optimality-gap targets. State the test and scale used. |
| `steps`, `seconds` | Positive iteration and elapsed-time limits. Stop when the first active limit applies. |
| `rate`, `batch`, `seed` | Positive learning rate, positive integer sample count and reproducible random seed. |
| `guarantee` | `"global"` requests a global solver conclusion. `"verified"` requires independently checked global evidence including feasibility. Report an unmet request explicitly. |

For `method: "gradient_descent"`, one step subtracts `rate` times the computed gradient. On a separable mean loss a full pass is the default. `batch: 1` chooses one term per step and larger batches use the mean of the selected gradients. A batch equal to the sample count gives full-batch gradient descent. Reject larger batches. Mini-batches use a recorded permutation per epoch, including a final shorter batch as needed. Record the generator and seed.

For `method: "adam"`, default moment coefficients are 0.9 and 0.999. Initialize first and second moments to zero. At step `j` starting at 1, update each by an exponential moving average of the gradient and its elementwise square, respectively. Divide each moment by `1 - beta^j` with its own coefficient. Subtract the learning rate times the corrected first moment divided elementwise by `sqrt(correctedSecond) + 1e-8`. Other variants require distinct method metadata.

### An optimization report

| Field | Contract |
| --- | --- |
| `.termination` | `completed`, `limit`, `interrupted`, `unsupported` or `failed`. |
| `.status` | `optimal`, `local`, `stationary`, `feasible`, `infeasible`, `unbounded` or `unknown`. |
| `.hasPoint`, `.point` | Whether a feasible incumbent is available and its decision map. A missing point is an error on access. |
| `.objectives` | Original named objective values at the point, including original signs. |
| `.bound`, `.gap` | Valid bound and gap if available, with direction, units and tolerance convention. |
| `.evidence` | `candidate`, `solver_report`, `checked_certificate` or `checked_proof`, plus scope and assumptions. |
| `.diagnostics`, `.trace` | Constraint violations, termination detail, method, adapter, parameters, versions and limits. |

Report tags are case-sensitive strings. For example, `best.status = "optimal"` tests a solver conclusion. A candidate can be `stationary` when the applicable first-order conditions hold under reported tolerances. A `local` conclusion requires additional evidence for a neighborhood. `infeasible` means no admissible point exists, while `unbounded` requires feasible improvement without a finite limit. When a model has a finite unattained infimum or supremum, use `unknown` with reason `"unattained"` and the bound if established. Neither optimality nor unboundedness follows from a missing minimizer.

A feasible point satisfies all constraints and integrality under the stated tolerances. A method may return an infeasible last iterate only under diagnostics. A time-limited run may still have a feasible incumbent. `optimal` denotes a global conclusion under the stated evidence and tolerances. A claim of a mathematically proved global optimum requires a checked bound plus checked feasibility on the original model, or a checked theorem establishing both. A solver's success flag alone is insufficient.

For a single minimization objective, let `P` be an incumbent upper bound and `D` a valid lower bound. The absolute gap is `P-D`. Use `(P-D)/max(1, abs(P))` for Forma's relative gap. For maximization, `P` is the incumbent lower bound and `D` the upper bound. Use `D-P` in both numerators. Distinguish a gap reported under feasibility tolerances from one backed by rigorous bounds. Missing bounds give unavailable gaps. For a lexicographic result retain these records per priority. A Pareto request returns `.points` and `.coverage` in place of a single point and scalar gap.

## 12 Graphics

### A useful default

```forma
symbol x: Real
volume(x) := x*(12 - 2*x)^2
figure := plot(volume(x), x in interval(0, 6))
show(figure)
```

The first argument supplies the vertical quantity. The second supplies a variable and its horizontal domain. Forma draws a labeled curve and selects a readable scale. `plot` builds a pure figure value. A notebook can display the value as its final cell output. `show`, `display` and `save` explicitly request rendering.

`show(figure, target: "auto")` returns `Unit`. It prefers inline graphics on recognized Sixel terminals, then a desktop viewer, with text as the fallback. `show(figure, target: "terminal")` requests Sixel on an interactive terminal. Both modes use plain text when redirected. `show(figure, target: "text")` requests a character preview and summary. `show(figure, target: "viewer")` opens a fresh PNG in the default application and prints its path. An explicit viewer launch failure is `E_IO`. Invalid targets are `E_ARG`. Optional `width` and `height` set the raster dimensions in pixels, each from 100 through 8192. The terminal may shrink the preview to fit. `display(figure)` writes a fresh SVG and reports the path and summary. See the [figure tutorial](tutorials.md#preview-a-figure) for all four preview modes.

### Add layers only when needed

```forma
readings := table(
    time: [0, 1, 2, 0, 1, 2],
    temp: [21, 18, 16, 22, 19, 17],
    run: ["A", "A", "A", "B", "B", "B"]
)

chart := (
    plot(readings, x: "time", y: "temp", color: col("run")) +
    line(width: 2) +
    points(size: 3) +
    labels(title: "Cooling trials", x: "Minutes", y: "Temperature (°C)")
)

panels := chart + facet("run")
save(panels, "cooling.svg", width: 800, height: 420)
```

A table is an immutable set of named equal-length columns with row order. The `x` and `y` slots name columns in table plots. `col("run")` maps a column to an aesthetic. A plain color string supplies a constant. Lines group by discrete mapped series within each facet and join in input order. A table plot with no explicit geometry uses points. The first explicit geometry replaces that default. Appending another geometry draws it above earlier ones.

| Need | Proposed form |
| --- | --- |
| More than one function | `plot([sin(x), cos(x)], x in interval(0, 2*pi))` |
| A parametric path | `parametric([cos(t), sin(t)], t in interval(0, 2*pi))` |
| A scalar field | `heatmap(x*y, x in interval(-1, 1), y in interval(-1, 1))` |
| Contours or a surface | Use `contour` or `surface` with the same scalar field arguments. |
| Other table geometries | `bars()`, `histogram(bins: 20)`, `band(low: "lo", high: "hi")` |
| Scales and styling | `scale(y: "log")`, `theme("paper")`, `labels(title: "Fit")` |
| Output | `save(fig, "fit.svg")`, `save(fig, "fit.png")` or `save(fig, "fit.pdf")` |

Apply one scale per axis and one facet specification. Reject conflicting settings and missing columns before rendering. A log scale requires positive plotted values. Include a legend for discrete mappings, preserve usable contrast and supply a text summary of axes, series and omitted observations.

Renderers must respect known exclusions such as `x = 0` for `1/x`. Split paths across known poles and invalid samples. Refine samples where the curve changes quickly and disclose unresolved gaps when the budget runs out. A sampled plot supplies visual evidence only. It cannot certify continuity, absence of zeros or optimality.

### The MATLAB surface theme

The [membrane example](../examples/membrane.forma) approximates the [MATLAB logo](https://www.mathworks.com/help/matlab/visualize/creating-the-matlab-logo.html). The following program evaluates the field and previews it with the optional `plots` renderer.

```forma
symbol x: Real, y: Real
r2 := x^2 + y^2
q := 9.639723844*r2/4
a := (2/3)*acos((x - y)/sqrt(2*r2 + 1e-12))

B(v) := 1 + sum(k in 1..10, (-q)^k / product(j in 1..k, j*(j + v)))
z := q^(1/3)*B(2/3)*cos(a) + 0.024970975*q^(5/3)*B(10/3)*cos(5*a)
height := if x < 0 and y > 0 then 0 else z

fig := surface(height, x in interval(-1, 1), y in interval(-1, 1)) + theme("matlab")
show(fig, width: 1000, height: 600)
```

`theme("matlab")` applies only to a `surface` with linear axes. It changes the rendering while preserving the expression, its domain and its guards. Use a 201 by 201 sampling grid before adding explicit exclusions. For `if` expressions, apply each branch's guards only where that branch is selected. Omit cells with excluded corners.

The renderer maps each horizontal interval to `[1, 201]` for display. It preserves the zero plane and scales nonzero heights uniformly so the largest absolute height is 160. Use an orthographic camera, a black background and hidden axes. A red material `[0.9, 0.2, 0.2]` receives cyan point light `[0, 0.8, 0.8]` and yellow directional light `[0.8, 0.8, 0]`. Gouraud shading interpolates vertex colors across each triangle. See the [worked example](tutorials.md#render-the-matlab-logo) for the expected appearance and full-color export.

### The Mathematica 15 Spikey

Use `beveledMesh(frames, tiles)` for repeated triangular patterns on three-dimensional patches. The result is a pure `Figure`. Each frame is a 3 by 3 matrix with rows `a`, `b` and `c`. Each tile is a 3 by 2 matrix of local coordinate pairs. Map every `[u,v]` to `a + u*b + v*c`. Multiply the outer vertices by `1 + rise` about the world origin. Scale the original triangle about its centroid by `inset` and join corresponding edges. Reject degenerate triangles, invalid shapes, parallel camera vectors and color components outside the unit interval. Require `0 <= rise <= 1` and `0 < inset < 1`.

The [Spikey example](../examples/spikey.forma) uses the 60-face construction described in [Wolfram’s SpikeyData guide](https://resources.wolframcloud.com/FunctionRepository/resources/SpikeyData/). The [worked tutorial](tutorials.md#render-mathematica-15-spikey) explains the grid, materials and camera.

```forma
# Mathematica 15 Spikey. See https://resources.wolframcloud.com/FunctionRepository/resources/SpikeyData/
# Each icosahedron triangle contributes three rhombi.
pole := [0, 0, 1]
ring(k) := [2*cos((2*k+1)*pi/5), 2*sin((2*k+1)*pi/5), 1] / sqrt(5)
lower(k) := -ring(k + 3)
faces(a, b, c) := [[a,b,c], [b,c,a], [c,a,b]]
strip(k) := [
    faces(pole, ring(k), ring(k+1)),
    faces(ring(k), lower(k), ring(k+1)),
    faces(lower(k), lower(k+1), ring(k+1)),
    faces(lower(k), -pole, lower(k+1))
]
frames := reshape([strip(k) for k in 0..4], 60, 3, 3)

# One quarter of the tile in local coordinates, on a 12 by 12 grid.
quarter := [
    [[3,1],[0,0],[6,0]], [[3,1],[6,0],[3,3]], [[3,1],[3,3],[0,0]],
    [[1,3],[0,0],[3,3]], [[1,3],[3,3],[0,6]], [[1,3],[0,6],[0,0]],
    [[5,2],[3,3],[6,0]], [[5,2],[6,0],[6,3]], [[5,2],[6,3],[3,3]],
    [[2,5],[0,6],[3,3]], [[2,5],[3,3],[3,6]], [[2,5],[3,6],[0,6]],
    [[6,6],[3,3],[9,3]]
]
turn(p) := [12-p[2], p[1]]
rotate(tile) := [[turn(p) for p in tri] for tri in tile]
q2 := rotate(quarter)
q3 := rotate(q2)
tiles := reshape([quarter, q2, q3, rotate(q3)], 52, 3, 2) / 12

# Scarlet bevels, violet recesses and rose highlights.
fig := beveledMesh(frames, tiles, rise: 0.01475, inset: 0.475,
    rim: [255,21,61]/255, fill: [121,37,111]/255, shine: [252,92,118]/255,
    view: [0.2848,0.623,3.313], up: [-0.144,0.679,0.719])
show(fig, width: 800, height: 800)
```

![A Forma rendering of Mathematica 15 Spikey](graphs/spikey.png)

The perspective renderer resolves overlap with a depth buffer and keeps the background transparent. The script matches the palette of the version 15 image. Specular reflections and antialiasing can differ between renderers.

### Neural network diagrams

`networkDiagram` returns a pure `Figure`. For a vector of dense widths, assume full connectivity and one bias per destination unit. For a list of block names, `edges` specifies one-based directed pairs and defaults to a chain. Reject invalid indices and cycles. Neither form requires a trained network.

For a Forma trace, pure trace function or loaded recognizer, visit each reachable node once and count shared weights once. Use `input: [channels, height, width]` for images and `input: [channels]` for sequences. Bind `classes` to the last function argument when provided. `detail: "ops"` shows individual operations. The default `"blocks"` view groups compatible convolution stages and falls back to the graph when grouping would lose branches. `palette: "mono"` requests grayscale. The [worked examples](network-diagrams.md) cover vector PDF, editable SVG and PNG output.

### Sequence classification

A sequence classifier maps an ordered series of measurements to one probability vector. Give `trainSequence` a nonempty batch of numeric matrices with one row per time step and one column per channel. A rectangular batch has shape `[B, T, C]`. A `seq(...)` of nonempty matrices can have different lengths but must share `C`. Padding is masked, so a short sequence keeps the same meaning in a batch. Supply one positive integer label per sequence. The largest training label determines the class count `K`, which must be at least two.

```forma
waveformNet(s, classes) := softmax(fullyConnected(dropout(lstm(s, "lstm", 128), 0.5), "fc", classes))
lossFn(p, y) := crossEntropy(p, y)
report := analyzeNetwork(waveformNet, input: [3], classes: 4)
print(report.layers, report.connections, report.parameters, report.errors)
```

```text
5 4 68100 0
```

- A pure network function accepts the input trace and optionally `K`. Begin with one `lstm(input, name, H)`. It returns the last hidden state and has `4*H*(C+H+1)` parameters. A `fullyConnected(x, name, N)` layer maps `D` features to `N` scores with `N*(D+1)` parameters. Use distinct, nonempty printable names of at most 48 characters. Keep the layers in a single chain.
- After the LSTM, `relu` and `dropout(x, p)` preserve the width. Dropout requires `0 <= p < 1` and only runs during training. The final width must be `K`. A `softmax` may appear only at the end. Training adds it when omitted. The objective must apply `crossEntropy` directly to the output and target traces. The implementation uses the scores before softmax to compute the mean negative log probability of the correct class.
- `analyzeNetwork(net, input: [C], classes: K)` inspects the declared graph without allocating weights. Its report includes `layers`, `connections`, `parameters`, `inputShape`, `outputShape`, `warnings` and `errors`. Counts are exact. Invalid shapes or layer names raise diagnostics. A trained network retains its channel and class counts. `networkDiagram` accepts the same dimensions.
- `trainSequence(net, lossFn, data, labels, epochs: 50, batch: 32, rate: 0.005, gradientThreshold: 1, seed: 42)` shows the defaults. The trainer shuffles each epoch, differentiates through time and updates weights using Adam. Positive `gradientThreshold` limits the global gradient norm. Zero disables clipping. Epoch and batch counts must be positive integers and the learning rate must be in `(0, 1]`.
- Supply `validationData` and `validationLabels` together, using the same channels and labels in `1..K`. The returned `network` and one-based `bestEpoch` correspond to the lowest validation loss, or the lowest training loss evaluated without dropout if validation is absent. The report includes `parameters`, `loss`, `accuracy`, `lossHistory`, `hasValidation`, `validationLoss`, `validationAccuracy` and `validationHistory`. The histories record one training loss and, when available, one validation loss per epoch. When `hasValidation` is false, the validation history is empty. Printing `validationLoss` or `validationAccuracy` then shows `unavailable`.
- `predictSequence(fit.network, data)` returns an approximate `[B, K]` probability matrix. Row `i` gives the distribution for sequence `i` in label order. Training and prediction reject `exact` mode with `E_MODE`. Architecture analysis is available in exact mode.

See the [worked example](tutorials.md#classify-waveform-sequences) and [complete script](../examples/waveform-lstm.forma).

### Handwritten line figures

`readImage(path)` reads a local raster file as a grayscale `Figure`. The optional handwriting runtime accepts a figure through `decodeCTC(reader, figure)` and returns `text` and `confidence`. Decode one line by selecting the highest-probability symbol at each time step, merging consecutive identical symbols and removing blanks. Confidence is the mean peak probability of emitted runs, with zero for an empty result. It is a heuristic.

The [handwriting tutorial](handwriting.md) starts with `tracked` scalars and `backward`, constructs a convolutional network in Forma and fits it with minibatch Adam. `prepareIAM`, `readImage`, `trainCTC`, `loadCTC` and `evaluateCTC` have I/O effects. Static checking must leave datasets and checkpoints untouched. The [CLI reference](language.md#reverse-mode-differentiation-and-handwriting) specifies the graph operations and training options.

In `trainCTC`, `augment: "elastic"` adds randomized training-only variations in line width, local displacement and stroke thickness. Use `ema` in `[0,1)` to average weights and running statistics for validation and checkpoint selection. The default 0 disables averaging. Validation uses a single view.

`decodeCTC` and `evaluateCTC` accept `views: 1` (default) or `views: 3`. The three-view decoder averages class probabilities over the unmodified image and two translations by opposite offsets of one row and 1.5 columns with zero fill. Multiply only the blank score by `exp(-0.6)` before selecting the winning label. Confidence uses the unmodified mean probabilities of emitted symbols.

## 13 Proofs and type checking

### Three different questions

| Request | Question | Possible answer |
| --- | --- | --- |
| `typeOf(expr)` | Which domain, shape and function type did Forma infer? | A type with any unresolved constraints. |
| `check(expr)` | Is this expression well formed under the stated assumptions? | A type judgment and any remaining definedness obligations. |
| `verify(theoremName)` | Does checked evidence establish the proposition? | A verification report with the exact statement, hypotheses and trust record. |

The forms `typeOf` and `check` inspect their input without running it. For example, `check(1/x)` for real `x` reports a real-valued expression with the obligation `x != 0`. Checking an effectful call reports its effect without performing it. A proof can discharge an obligation, while a type alone cannot establish an arbitrary inequality.

An implementation may use Lean to discharge type obligations after Forma elaboration. It may also delegate proof search or checking to another faithful implementation. Forma determines overloads, coercions, branch conventions, indexing, equality and partiality before export. The result of an external type check cannot silently change those choices.

### The box bound as a theorem

```forma
volume(x) := x*(12 - 2*x)^2

theorem boxBound(x: Real) given 0 <= x <= 6 prove volume(x) <= 128 by {
    have identity: 128 - volume(x) = 4*(x - 2)^2*(8 - x) by ring
    have gap: 8 - x >= 0 by order
    have square: (x - 2)^2 >= 0 by squares
    have product: 4*(x - 2)^2*(8 - x) >= 0 by nonnegative
    finish order
}

theorem feasible() prove 0 <= 2 <= 6 by order
theorem attained() prove volume(2) = 128 by ring
boundReport := verify(boxBound)
feasibleReport := verify(feasible)
pointReport := verify(attained)
```

A theorem universally quantifies its parameters. `given` adds a hypothesis, `prove` introduces the conclusion and `by` supplies a proof plan. Omitting `by` records an open goal. A named `have` adds a local fact only after checking it. The final step must establish the original conclusion using available hypotheses and facts.

| Hint | Proof obligation |
| --- | --- |
| `ring` | Unfold permitted definitions and normalize an exact polynomial identity in a supported ring. |
| `order` | Derive a linear order consequence from hypotheses, facts and equalities, treating repeated nonlinear subterms consistently. |
| `squares` | Establish nonnegativity of a square in the stated ordered domain. |
| `nonnegative` | Combine checked nonnegativity facts for constants, sums and products. |

These hints request evidence. Writing one does not make the assertion true. Together, the three obligations establish the upper bound, feasibility of the proposed cut and equality at that cut. Only when all three are checked can the example claim a verified maximum. Uniqueness requires the additional argument that `8 - x` is strictly positive on the interval.

### Integer bounds in order proofs

```forma
theorem enoughBoxes(n: Int) given 4*n >= 17 prove n >= 5 by order
theorem spareSpace(n: Int) prove 4*n != 17 by order
```

For an integer-valued expression `z` and exact rational `r`, `z <= r` is equivalent to `z <= floor(r)`, and `z < r` to `z <= ceil(r) - 1`. After clearing coefficient denominators and dividing by their greatest common divisor, a nonintegral right side makes an integer equality impossible. Apply these rules only when every active monomial in the row is integer-valued. A real or rational parameter in a product prevents rounding that product. For instance, `n = 17/4` refutes the first claim if `n` is declared `Real`.

The checker may split a fractional candidate at adjacent integers while retaining strict inequalities and excluded values. It must check all remaining branches before inferring impossibility. Inconsistent integer hypotheses yield `unsupported`. Exhausting the bounded search leaves the goal `open`. The report records the integer rules in its trust assumptions.

When a theorem has an `Int` parameter, Lean export offers a cast normalization and `omega` fallback for `order` steps, including intermediate facts. Real-only steps keep `linarith`. Exporting proposed tactics supplies no external verification evidence.

### Translation and trust

1. Freeze the elaborated proposition, source spans, domains, explicit coercions, hypotheses and guards. Reject unresolved result-changing overloads.
2. Translate a supported pure fragment with a documented meaning for each operation. Generate definedness obligations for division and partial functions, range obligations for array indices, and termination obligations for recursive definitions.
3. Ask a checker to validate the translated types or proposed proof. A backend that assigns a value to division by zero must still receive Forma's nonzero obligation. Refuse any translation that loses the obligation.
4. Record the statement, mapping version, checker and library versions, trusted axioms, remaining goals and artifact digest. Link the report to the original source. Cache entries must depend on this full context.

A verification status is `verified`, `open`, `unsupported`, `failed` or `refuted`. A verified result requires a checked proof for the exported statement with no holes, no open goals and only explicitly approved axioms. Timeout leaves the goal open. A rejected proof attempt yields a failure report. Only checked evidence of the negation or a checked counterexample permits refutation.

A sound checker protects the translated statement. The translation and its semantic correspondence remain part of the trust boundary. A floating-point sample, a successful optimizer exit or a computer algebra rewrite without checked evidence cannot close a theorem. Approximate values may enter proofs through explicit exact enclosures with checked justification.

## 14 Execution and adapters

### Files and sessions

The proposed source extension is `.forma`. A script evaluates top-level items in order. A module file begins with one `module` declaration, lists imports before executable items and explicitly exports its public names. Imports are qualified. Resolve `import Geometry` to `Geometry.forma` beside the importing file, then to the configured module roots in order. Check that the declared and requested names match. Initialize a module once per session and reject cycles during initialization.

```forma
module Geometry
volume(x) := x*(12 - 2*x)^2
export volume
```

A second file can use the exported function.

```forma
import Geometry as geo
print(geo.volume(2))     # 128
```

The command-line proposals are `forma run file.forma`, `forma check file.forma`, `forma verify file.forma` and `forma repl`. Checking elaborates without running effects. Verification reports proof obligations separately. A REPL or notebook uses the same syntax and types. Successful submissions create successive scopes. A later binding shadows an earlier one and leaves previously captured values unchanged. Replacing a cell invalidates dependent outputs. Failed submissions publish no new bindings. External effects already performed cannot be rolled back.

In the Python notebook API, `book.add_cell("side := 12", "sheet")` creates a named submission. A second cell containing `print(side^2)` depends on `sheet`. After `book.replace_cell("sheet", "side := 18")`, `book.run_stale()` recomputes the two cells in order. The new output is 324. Unrelated cells keep their results. A failure blocks dependent cells until their inputs are available. Checking and verification need no execution. With the plots extra, a final figure is rendered to a fresh SVG unless automatic display is disabled.

For example, `forma check --json missing.forma` on an absent file exits with code 1. The JSON report contains `status` set to `error`, `code` set to `E_IO`, the input `file` and a diagnostic `message`. This also applies to invalid UTF-8 and to `verify --json`. Reports go to standard output except when `--emit-lean -` reserves that stream for Lean and directs reports to standard error. Input read errors have no source span.

### The computation boundary

| Stage | Responsibility |
| --- | --- |
| Parse | Produce source-located syntax, preserving separate forms for definitions, equality and mutation. |
| Elaborate | Resolve names and operations. Attach domains, shapes, assumptions, effects and source locations to a typed expression graph. |
| Plan | Classify the request and required evidence. Choose suitable symbolic, numerical, plotting, optimization or checking capabilities. |
| Translate | Map symbols by identity, equations, tensors, binders and guards to a backend representation. Reject lossy conversions unless the operation permits approximation. |
| Execute | Respect work limits, precision, permitted effects and cancellation. Keep dependency-specific values inside the adapter. |
| Validate and return | Restore Forma values, recompute residuals or constraints where possible, preserve provenance and identify the strength of evidence. |

A Python library might provide symbolic work, an R library might render a figure and a dedicated solver might solve the mixed-integer model. Users need no foreign imports or library-specific syntax. A missing optional backend disables only the capabilities that depend on it.

### Adapter contract

A provider advertises its version, supported operations, scalar representations, shape limits, derivative conventions, accepted problem classes, options and evidence types. A request carries the typed expression graph, requested outputs, assumptions, precision, accuracy, resource limits and policy. A response carries a tagged outcome, result data, conditions, diagnostics, method trace and optional evidence.

For example, the Forma expression `A[2, 3]` denotes row two, column three. An adapter with zero-based storage must explicitly convert both indices. It must also preserve axis order, exact rational values, variable identities and the direction of optimization bounds. An adapter that only accepts floating-point values cannot execute an exact rational request without an exact validation path.

**Reproducibility.** Record the input and normalized problem digests, backend and adapter versions, defaults, method, precision, stopping rules, random generator, seed and relevant parallel settings. Different methods can yield different valid points, algebraic forms and rendering samples. A rerun should compare evidence, feasibility and tolerances. Seed equality alone cannot promise bitwise identity across platforms.

**Failure handling.** Distinguish an unsupported capability from a malformed problem. Automatic selection may retry a compatible route when a capability is missing. An explicit method request must not be silently replaced. Preserve the failed attempt in the trace. Do not retry effects that may have already occurred.

## 15 Grammar

This EBNF specifies the proposed surface language. The first rule is the entry point for a nonempty program. An empty file or comment-only submission does nothing. Quoted strings are literal tokens. Adjacency means sequence, `|` separates alternatives, brackets mark optional material, braces mark zero or more occurrences and parentheses group alternatives. A semicolon ends a grammar rule.

`NAME`, `NUMBER`, `STRING` and `SEP` are the tokens defined in [Section 03](#03-source-and-notation). The grammar recognizes more programs than the static semantics accept. For instance, it parses a call to a number so that a diagnostic can suggest multiplication.

```ebnf
program      = item { SEP item } ;
item         = "module" NAME | "import" NAME [ "as" NAME ]
             | "export" names | record | model | theorem | procedure
             | declaration | definition | expr ;
names        = NAME { "," NAME } ;
declaration  = "symbol" param { "," param }
             | "unknown" NAME params [ ":" type ] ;
definition   = NAME [ params ] [ ":" type ] ":=" expr ;
params       = "(" [ param { "," param } ] ")" ;
param        = NAME [ ":" type ] ;
type         = NAME [ "[" typearg { "," typearg } "]" ] ;
typearg      = type | NUMBER ;
record       = "record" NAME "{" [ SEP ] field { SEP field } [ SEP ] "}" ;
field        = NAME [ ":" type ] ;
procedure    = "proc" NAME params [ ":" type ] block ;
block        = "{" [ SEP ] stmt { SEP stmt } [ SEP ] "}" ;
stmt         = declaration | definition | expr
             | "var" param ":=" expr | NAME "<-" expr
             | "for" index block | "while" expr block ;
index        = NAME "in" expr ;
indices      = "[" index { "," index } "]" ;

model        = "model" NAME params "{" [ SEP ] member { SEP member } [ SEP ] "}" ;
member       = definition | "require" expr
             | "decision" NAME [ indices ] [ ":" type ]
             | "constraint" NAME [ indices ] ":" expr
             | ( "minimize" | "maximize" ) NAME ":" expr ;
theorem      = "theorem" NAME params [ "given" expr ] "prove" expr [ "by" proof ] ;
proof        = NAME | "{" [ SEP ] { fact SEP } "finish" NAME [ SEP ] "}" ;
fact         = "have" NAME ":" expr "by" NAME ;

expr         = "if" expr "then" expr "else" expr
             | "fn" params "=>" expr | disjunction ;
disjunction  = conjunction { "or" conjunction } ;
conjunction  = negation { "and" negation } ;
negation     = "not" negation | comparison ;
comparison   = range { relop range } ;
relop        = "=" | "==" | "!=" | "<" | "<=" | ">" | ">=" | "in" ;
range        = sum [ ".." sum ] ;
sum          = product { ( "+" | "-" ) product } ;
product      = unary { ( "*" | "/" | ".*" | "./" ) unary } ;
unary        = ( "+" | "-" ) unary | power ;
power        = postfix [ ( "^" | ".^" ) unary ] ;
postfix      = atom { "(" [ args ] ")" | "[" exprs "]" | "." NAME } ;
args         = arg { "," arg } ;
arg          = [ NAME ":" ] expr ;
exprs        = expr { "," expr } ;
atom         = NUMBER | STRING | NAME | "true" | "false" | "(" expr ")"
             | "[" [ expr [ "for" index | "," exprs ] ] "]"
             | "do" block | "assuming" expr block ;
```

**Additional static checks.** Require legal type arity, nonnegative integer dimensions, one occurrence per parameter and named argument, no positional argument after a named one, and a callable target for every call. Resolve a declaration or definition in statement position before considering a general expression. A model may contain only model members. A theorem proof uses registered hints. A semicolon cannot separate arguments within a call.

**Why the grammar stays small.** `diff`, `integrate`, `plot`, `sum`, `solve` and `verify` use ordinary call syntax. Their resolved library signatures supply the special elaboration rules. A new integration routine needs no new token or precedence level. In contrast, `decision` and `constraint` introduce declarations in a model scope and have dedicated productions.

## 16 Conformance tests

A reference test suite should compare mathematical values, guards, reported evidence and diagnostic categories. It should accept algebraically equivalent output on the same domain. Each row is independent. Names shown in a setup column are in scope for that row.

### Core and calculus

| ID | Setup | Input | Expected observation |
| --- | --- | --- | --- |
| C01 | — | `-2^2 + 2^-3` | `-31/8` exactly. |
| C02 | — | `2^3^2` | `512`. |
| C03 | — | `0.1 + 0.2 = 0.3` | `true`. |
| C04 | `symbol x` | `2x` | `E_PARSE`, suggest `2*x`. |
| C05 | `x := 3` | `x(4)` | `E_CALL`, suggest `x*(4)`. |
| C06 | `f(t) := t^2` | `[f(2), f(im)]` | Values 4 and −1 with independent specializations. |
| C07 | `symbol x: Real` | `simplify(sqrt(x^2))` | `abs(x)`. |
| C08 | Same as C07 | `assuming x >= 0 { simplify(sqrt(x^2)) }` | `x` under the assumption. Repeating C07 still gives `abs(x)`. |
| C09 | `symbol x: Real` | `subst(simplify(x/x), x = 0)` | `E_DOMAIN`, even after cancellation. |
| C10 | `symbol z: Complex` | `z > 0` | `E_TYPE`, require an ordered domain. |
| C11 | — | `[[1, 2]] * [1, 2, 3]` | `E_SHAPE`, inner dimensions 2 and 3. |
| C12 | `v := [3, 4]` | `v[0]` | `E_INDEX`, expected 1 through 2. |
| C13 | — | `sum(i in 3..1, i)` | `0`. |
| C14 | `symbol x: Real` | `integrate(x^2, x, 1, 0)` | `-1/3`. |
| C15 | `symbol x: Real` | `integrate(1/x, x, -1, 1)` | Divergent ordinary integral. Never return zero by symmetry. |
| C16 | — | `if true then 4 else 1/0` | `4`. The unused branch is not evaluated. |
| C17 | — | `exact(numeric(pi))` | `E_MODE`. For an already bound approximation, `exact` gives `E_INEXACT`. |
| C18 | — | `f(x) := print(x)` | `E_EFFECT`, suggest a procedure. |
| C19 | `symbol x: Real` | `assuming x > 1 and x < 0 { x }` | `E_CONFLICT`. |
| C20 | — | `a := missingName + 1` | `E_NAME`, suggest a declaration if intentional. |
| C21 | `var x := 0` in a block | `x<-1` | Update the cell to 1. |
| C22 | `x := -2` | `x < -1` | `true`. |
| C23 | `symbol x: Real` | `check(1/x)` | A real-valued result with an unsatisfied nonzero obligation. |
| C24 | `symbol x: Real` | `root(x^2 = -1, x in interval(0, 1))` | `E_NO_ROOT` when the sign is established. A failed search alone is unresolved. |
| C25 | `Sample` from Section 06 | `typeOf(Sample(0, 21))` | `Sample[Int]` with inferred payload type and real time. |

### Integrated behavior

| ID | Case | Acceptance condition |
| --- | --- | --- |
| A01 | Box, Section 01 | Complete stationary set `set(2, 6)`. At the global solution the cut is 2 and capacity is 128. |
| A02 | Exact budget exhausted on a closed root request | If a compatible numerical method is available, return an approximate result with the fallback reason. Under `exact`, retain an open request. |
| A03 | Heat flow, Section 09 | Exact residual zero. Check the two boundaries and initial function independently. The numerical crossing is within `1e-12` of 0.510973429388569. |
| A04 | Heat flow with free `k` | No numerical solution field may assume a value of `k`. |
| A05 | Supply at demand 9.5 | A claimed optimum has cost 37.5, activation `[1, 0, 1]` and production `[1.5, 0, 8]`. |
| A06 | Supply at demands −1 and 19 | Input failure for −1. Infeasibility for 19 is justified by the capacity bound. An incapable solver reports its limitation. |
| A07 | Extended Supply at demand 11 | Missing policy gives `E_POLICY`. Lexicographic cost then emissions yields `[3, 0, 8]`. |
| A08 | Supply with `method: "adam"` | Report an incompatible method. Preserve binary decisions. |
| A09 | Time limit with valid incumbent and no bound | `.termination = "limit"`, `.hasPoint = true`, feasible status and unavailable gap. |
| A10 | Finite uncertainty, Section 10 | Shared reservation 1 and cost 8 in expectation. Reservation 3 and cost 9 for worst case. |
| A11 | Plot of `1/x` on `interval(-1, 1)` | No line segment crosses the known pole. |
| A12 | `theorem pending(x: Real) prove x^2 >= 0` with no proof supplied | No `verified` result. Report the remaining goal. |
| A13 | Theorem claiming `x/x = 1` for every real `x` | Retain the nonzero obligation. A checker cannot discharge the statement by changing division semantics. |
| A14 | Optimizer reports a stationary point | Never upgrade stationarity to local or global optimality without additional evidence. |
| A15 | Equivalent rational model via two adapters | Check returned points in the original model, preserve exact or approximate provenance and disclose differences in tolerances. |
| A16 | Workshop at `(10, 9)` | The continuous optimum is `49/3`. With both variables integral the optimum is 16. A rounded continuous point needs a fresh feasibility check. |

For optional capabilities, distinguish an unsupported test from a passed one. A core implementation must still parse the operation and report the limitation at its source. A backend claiming a capability must pass its applicable tests, including failure paths.

### Additional examples for the CLI

Each example uses the definitions in its linked tutorial. These cases extend the reference examples above without changing their identifiers.

#### Core methods

- [Check an integral](tutorials.md#check-an-integral) · `integrate(x^2, x, 0, 1, guarantee: "verified")`. A verified exact result must pass the derivative and endpoint checks. An interval estimate carries `checked_enclosure` only when a bound was established.
- [Predict a vector length](tutorials.md#predict-a-vector-length) · `typeOf(twice(3, [2, 4, 6]))`. A call with a known length of 3 must reject a two-element input with `E_SHAPE`. Unknown dimensions can leave index obligations open.
- [Approach an open boundary](tutorials.md#approach-an-open-boundary) · `solve(Cut()).bound`. A strict constraint excludes its boundary. Forma may report the infimum 0 here, but must never return 0 as a feasible cut.
- [Compare two time steppers](tutorials.md#compare-two-time-steppers) · `solve(decay, method: "rk45")`. RK45 adapts its steps using a local error estimate. The implicit trapezoidal method solves for each new state. Neither trace certifies global accuracy.
- [Prove a distance bound](tutorials.md#prove-a-distance-bound) · `verify(distance).status`. The checker splits the absolute value by sign. A missing domain condition must remain open even if simplification would hide it.
- [Prove a minimum box count](tutorials.md#prove-a-minimum-box-count) · `verify(minimumBoxes).status`. Combine lower and upper integer bounds to prove the exact count.
- [Plot a pole](tutorials.md#plot-a-pole) · `show(wave, target: "text")`. Rendering must split at the pole. A finite grid alone cannot establish continuity across a gap.
- [Classify waveform sequences](tutorials.md#classify-waveform-sequences) · `analyzeNetwork(waveformNet, input: [3], classes: 4).parameters` gives 68,100 for the 128-unit example. Prediction produces one row per signal even when the durations differ.

#### Matrices and inspection

- [Differentiate a linear system](tutorials.md#differentiate-a-linear-system) · `diff(first, 2)`. Automatic differentiation must account for the changing matrix. Inverting or solving a singular matrix cannot justify a unique derivative.
- [Recognize dependent equations](tutorials.md#recognize-dependent-equations) · `linearSolve(A, [3, 6]).status`. An affine report supplies a particular solution and null directions. Any linear combination of those directions can be added to the particular solution.
- [Count valid name draws](tutorials.md#count-valid-name-draws) · `permanent(allowed(5))` gives 44 valid draws. `det(allowed(4))` gives the signed count −3 for four people.
- [Inspect without running](tutorials.md#inspect-without-running) · `:check 1/x`. The REPL command `:check 1/x` checks without running effects. `:reset` clears session bindings. The CLI supports `--json` for `check` and `verify`.
- [Spot a saddle point](tutorials.md#spot-a-saddle-point) · `r.trace.saddleDetected`. Opposite curvature signs indicate a saddle in this example. A negative definite Hessian alone does not show a saddle. A stationarity report is not an optimality certificate.
- [Inspect a collection](tutorials.md#inspect-a-collection) · `info([numeric(pi), 1]).kind`. Compound values retain approximation and domain information. Simplifying `x/x` to 1 must retain the exclusion of zero.

#### Equations and models

- [Solve two equations together](tutorials.md#solve-two-equations-together) · `solve([x+y=5, x*y=6], [x,y])`. A complete result must cover every admissible solution of the original equations. Unresolved factors, rank or domain tests must prevent a claim of completeness.
- [Choose a whole number](tutorials.md#choose-a-whole-number) · `solve(Stock(), guarantee: "verified")`. A checked integer quadratic optimum needs a feasible integer point and bounds covering all branches. An interrupted search cannot claim a complete certificate.
- [Find a temperature on a plate](tutorials.md#find-a-temperature-on-a-plate) · `a.solution(1/2, 1/2)`. The exact solution must satisfy all four edges and the source equation. The five-point finite difference fallback is approximate.
- [Reproduce the box calculation](tutorials.md#reproduce-the-box-calculation) · `forma run examples/autodiff.forma`. The conformance examples must agree with the declared domain and the evidence rules in Section 16. Checking a file must not execute it.
- [Fix both ends of a curve](tutorials.md#fix-both-ends-of-a-curve) · `solve(arch).trace.method`. A converged finite difference solution is approximate. Grid refinement estimates discretization error without proving uniqueness or a bound.

#### Further experiments

- [Watch a square plate cool](tutorials.md#watch-a-square-plate-cool) · `temperature.solution(1/2, 1/2, 1)`. The exact solution must satisfy the initial profile and four edges. Numerical heat and wave traces must identify their mesh and approximation. Wave steps must satisfy the two-dimensional stability condition.
- [Choose a branch from an assumption](tutorials.md#choose-a-branch-from-an-assumption) · `near([1,2], [1,2.001], atol: 0.01)`. Assumptions apply only in their scope. A symbolic branch must not update a variable outside that branch. Array comparisons require equal shapes and test every entry.
- [Count roots in an interval](tutorials.md#count-roots-in-an-interval) · `solve(sin(x)=x/2, x in interval(-pi,pi))`. A complete interval result requires proof that no other admissible roots remain. An unresolved subinterval must prevent complete coverage.
- [Differentiate a path](tutorials.md#differentiate-a-path) · `diff([t,t^2], t)`. Componentwise derivatives preserve array shape. One-sided real limits must respect the domain. Step derivatives exclude possible jumps.
- [Find a peak with exponential decay](tutorials.md#find-a-peak-with-exponential-decay) · `exact(solve(Peak()))`. An exact maximum requires a complete stationary set and endpoint comparisons. A numerical SLSQP fallback on supported smooth constraints gives a candidate without an exact global bound.
- [Track coupled motion](tutorials.md#track-coupled-motion) · `motion.solution(1)`. For a mixed-order ODE system, `solution(t)` returns one value per declared unknown in order. Internal derivative coordinates are omitted. Explicit numerical methods apply to the full first-order system.
- [Break a tie with a quadratic objective](tutorials.md#break-a-tie-with-a-quadratic-objective) · `lex("cost", "energy")`. For exact lexicographic optimization with closed rational linear constraints, each linear priority fixes its optimal face. A strictly convex quadratic minimization on that face fixes a unique point for all later priorities.
- [Heat a rod from within](tutorials.md#heat-a-rod-from-within) · `heat.solution(1/2, 1)`. Linear one-dimensional diffusion may include reaction, advection and a source. A symbolic profile must satisfy the equation and data. For supported concrete problems, Crank–Nicolson produces approximate grid samples and a bilinear interpolant.

### Diagnostics that teach the syntax

A diagnostic should include a stable code, the primary source span, relevant declarations, the violated rule and a fix when known. For a numerical failure include the last valid state and stopping reason when available. Do not expose a foreign stack trace as the primary message.

```text
E_CALL · example.forma · line 2, column 1
x is a real scalar. A call requires a function.
Write x*(x + 1) to multiply x by the parenthesized expression.

E_POLICY · plan.forma · line 16
Supply has two objectives, cost and emissions.
Choose a policy such as lex("cost", "emissions") in solve.
```

## 17 Implementation plan

The language design covers more than the first release needs to execute. The following milestones keep the meaning of a program stable as more implementations become available.

| Milestone | Deliverable | Exit test |
| --- | --- | --- |
| 1. Parse and elaborate | Source locations, grammar, lexical scopes, exact literals, typed expression graph, assumptions, pure functions and array shapes. | Parse the complete example corpus. Pass the core arithmetic, inference and diagnostic cases. |
| 2. Compute and draw | One symbolic adapter, exact and numerical modes, substitution, derivatives, integration, root finding and adaptive 2D plots. | Run the box calculation through the derivative and chart. Preserve exclusions and inspect a numerical fallback. |
| 3. Model and solve | Model elaboration, finite index expansion, LP and mixed-integer dispatch, incumbent and evidence reports. | Check every activation pattern of Supply and handle invalid demand separately from infeasibility. |
| 4. Extend applied mathematics | ODEs, PDEs, automatic differentiation, nonlinear training, multiple objectives, richer graphics and uncertainty models. | Reproduce the heat-flow references, line fit, lexicographic tie and two reservation policies. |
| 5. Check formal claims | A narrow exact fragment, partiality obligations, independent type checking and a faithful Lean translation where supported. | Check the box bound and reject a proof with a missing guard. |

**First integrated prototype.** Accept the program in Section 01 in a script and an interactive session. Show the same symbolic derivative and solution set, draw the curve and solve the model by comparing stationary points and endpoints on the compact interval. Include the exact polynomial identity as an independently checkable witness. This small program exercises the connection between the language's main parts.

## 18 Decisions for review

These choices have provisional answers so the draft can be implemented and tested. They are the most useful places to revise before freezing a public interface.

| Question | Draft choice | Consequence to review |
| --- | --- | --- |
| Should a bare unknown name create a symbol? | Require `symbol x` outside binders in every environment. | Catches typos and adds a declaration to short calculations. |
| What does a decimal literal mean? | Decimal literals are exact rationals. Imported machine samples are approximate. | Predictable algebra, with a possible cost for large literal datasets. |
| Should integer and continuous bounds look different? | Use `1..n` and `interval(a, b)`. | Makes the mathematical domain explicit at each call. |
| Should users be able to choose a solver? | Select automatically and allow strict optional overrides. | Improves reproducibility and creates a public option vocabulary to maintain. |
| How much of the formal layer ships first? | Begin with total real polynomial identities and inequalities with explicit hypotheses. | The strongest early tests concern guards and translation fidelity. |
| Where should programs run first? | Reuse one evaluator for scripts, a REPL and notebooks. Start with scripts and a REPL. | A notebook needs dependency tracking and figure display on top of the evaluator. |

To review the first three choices, try the box and heat-flow examples with and without explicit annotations. Those decisions affect almost every short Forma program. The solver and proof interfaces can evolve behind the same source notation once the expression and domain rules are stable.
