import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import sympy as sp

from forma.runtime import Session
from forma.syntax import FormaError
from forma.values import show


class RuntimeTests(unittest.TestCase):
    def test_determinant_and_permanent(self):
        # MathWorld, Determinant (6) and Permanent (1), including the four-name draw.
        # https://mathworld.wolfram.com/Determinant.html
        # https://mathworld.wolfram.com/Permanent.html
        cases = [
            ("[[7]]", 7, 7),
            ("[[0,1],[1,0]]", -1, 1),
            ("[[1/2,1/3],[1/4,1/5]]", sp.Rational(1, 60), sp.Rational(11, 60)),
            ("[[1,1,1],[1,1,1],[1,1,1]]", 0, 6),
            ("[[0,1,1,1],[1,0,1,1],[1,1,0,1],[1,1,1,0]]", -3, 9),
        ]
        for matrix, det, permanent in cases:
            for name, expected in (("det", det), ("permanent", permanent)):
                with self.subTest(matrix=matrix, name=name):
                    result = Session().submit(f"{name}({matrix})")
                    self.assertEqual(result.term, expected)
                    self.assertFalse(result.approximate)

    def test_symbolic_matrix_reductions(self):
        s = Session()
        s.submit("symbol x: Real")
        x = s.env["x"].term
        for name, sign in (("det", -1), ("permanent", 1)):
            with self.subTest(name=name):
                value = s.submit(f"{name}([[x,2],[3,x]])")
                self.assertEqual(sp.expand(value.term), x**2 + sign * 6)
                # The zero multiplier removes 1/x from the result, but x must stay nonzero.
                guarded = s.submit(f"{name}([[1,1/x],[0,1]])")
                self.assertEqual(guarded.term, 1)
                self.assertEqual(guarded.guards, s.submit("1/x").guards)
                self.assertTrue(guarded.guards)
                rounded = s.submit(f"{name}([[1,numeric(pi)],[0,1]])")
                self.assertTrue(rounded.approximate)

    def test_permanent_includes_order_twelve(self):
        # Equation (1) has 12! unit products for the all-ones matrix.
        # https://mathworld.wolfram.com/Permanent.html
        result = Session().submit("permanent([[1 for i in 1..12] for j in 1..12])")
        self.assertEqual(result.term, 479001600)

    def test_matrix_reduction_diagnostics(self):
        for name in ("det", "permanent"):
            for arg in ("[1,2]", "[[1,2]]"):
                with self.subTest(name=name, arg=arg), self.assertRaisesRegex(FormaError, "E_SHAPE"):
                    Session().submit(f"{name}({arg})", mode="check")
            with self.assertRaisesRegex(FormaError, "E_TYPE"):
                Session().submit(f'{name}([["a"]])', mode="check")
            for arg, code in (("[[true]]", "E_TYPE"), ("[[1,2]]", "E_SHAPE")):
                with self.subTest(name=name, arg=arg), self.assertRaisesRegex(FormaError, code):
                    Session().submit(f"proc reduce(m) {{ {name}(m) }}; reduce({arg})")
        with self.assertRaisesRegex(FormaError, "E_LIMIT"):
            Session().submit(f"permanent({[[1] * 13 for _ in range(13)]})")

    def test_exact_values(self):
        cases = [
            ("-2^2 + 2^-3", "-31/8"),
            ("2^3^2", "512"),
            ("0.1+0.2=0.3", "true"),
            ("f(t):=t^2; [f(2),f(im)]", "[4, -1]"),
            ("sum(i in 3..1, i)", "0"),
            ("if true then 4 else 1/0", "4"),
            ("do {var x := 0; x<-1; x}", "1"),
            ("x := -2; x < -1", "true"),
            ("record Sample {time: Real; value}; typeOf(Sample(0,21))", "Sample[Int]"),
            ("(-8)^(1/3)", "-2"),
            ("sqrt(complex(-1))", "im"),
            ("1e-2 + 0.11", "3/25"),
            ("[j^2 for j in range(4,1,step:-2)]", "[16, 4]"),
            ("[[1,2],[3,4]] * [1,3]", "[7, 15]"),
            ("dot([im,1],[im,1])", "2"),
            ("reshape([1,2,3,4],[2,2])", "[[1, 2], [3, 4]]"),
            ("contract([[1,2]],[[3],[4]],[2],[1])", "[[11]]"),
            ("linearSolve([[1,1],[1,-1]],[5,1]).solution", "[3, 2]"),
            ("map(fn(t)=>t+1,[1,2,3])", "[2, 3, 4]"),
            ("f(n:Int):Int := if n=0 then 1 else n*f(n-1); f(5)", "120"),
            ("do {var n:=0; for i in 1..4 {n<-n+i^2}; n}", "30"),
            ("do {var n:Real:=9; var k:=0; while n>1 {n<-n/2; k<-k+1}; k}", "4"),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self.assertEqual(show(Session().submit(src)), expected)

    def test_equality_alias_does_not_bind_or_update(self):
        s = Session()
        with self.assertRaisesRegex(FormaError, "E_NAME"):
            s.submit("a == 2")
        s.submit("a := 2")
        self.assertEqual(show(s.submit("a == 3")), "false")
        self.assertEqual(show(s.submit("if a==2 then a else 0")), "2")
        self.assertEqual(show(s.submit("0 < a == 2 = 2")), "true")
        self.assertEqual(show(s.submit("do { var k := a; k == 3; k <- k + 1; k }")), "3")
        self.assertEqual(show(s.submit("a")), "2")

    def test_equality_alias_in_symbolic_forms(self):
        s = Session()
        s.submit("symbol x: Real")
        self.assertEqual(show(s.submit("x^2 == 4")), show(s.submit("x^2 = 4")))
        self.assertEqual(show(s.submit("solve(x^2==4, x in interval(-3,3)).values")), "set(-2, 2)")
        self.assertEqual(show(s.submit("subst(x^2, x == 3)")), "9")
        self.assertEqual(show(s.submit("check(if x == 0 then 0 else 1/x).obligations")), "[]")

    def test_assumptions_do_not_leak(self):
        s = Session()
        s.submit("symbol x: Real")
        x = s.env["x"].term
        q = s.submit("assuming x >= 0 {simplify(sqrt(x^2))}")
        self.assertEqual(q.term, x)
        self.assertEqual(q.guards, (x >= 0,))
        self.assertEqual(s.submit("simplify(sqrt(x^2))").term, sp.Abs(x))
        self.assertEqual(show(s.submit("subst(if x=0 then 0 else x/x,x=0)")), "0")
        self.assertEqual(show(s.submit("conditions(simplify(x/x))")), "x != 0")

    def test_errors(self):
        for code, expr in [
            ("E_CONFLICT", "assuming x>1 and x<0 {x}"),
            ("E_DOMAIN", "subst(simplify(x/x),x=0)"),
            ("E_DOMAIN", "sqrt(-1)"),
            ("E_DOMAIN", "0^0"),
            ("E_DOMAIN", "log(0)"),
            ("E_DOMAIN", "mean(i in 2..1,i)"),
            ("E_DOMAIN", "(-3)^(1/2)"),
            ("E_UNDECIDED", "if x>0 then print(1) else print(2)"),
            ("E_LIMIT", "do {while true {1}}"),
        ]:
            with self.subTest(expr=expr), self.assertRaisesRegex(FormaError, code):
                Session(steps=100).submit("symbol x: Real; " + expr)

    def test_closure_and_rollback(self):
        s = Session()
        s.submit("offset := 1; f(x) := x+offset")
        s.submit("offset := 100")
        self.assertEqual(show(s.submit("f(1)")), "2")
        with self.assertRaises(FormaError):
            s.submit("lost := 2; 1/0")
        self.assertNotIn("lost", s.env)

    def test_effects(self):
        lines = []
        s = Session(output=lines.append)
        s.submit("check(print(1)); typeOf(print(2))")
        s.submit("print(3)", mode="check")
        self.assertEqual(lines, [])
        s.submit('proc f(t) {print("Square",t*t)}; f(3)')
        self.assertEqual(lines, ["Square 9"])

    def test_module_initializes_once(self):
        with TemporaryDirectory() as folder:
            Path(folder, "M.forma").write_text('module M; print("init"); f(x):=x^2; export f')
            lines = []
            s = Session(output=lines.append, roots=[folder])
            self.assertEqual(show(s.submit("import M; import M as m; M.f(2) + m.f(3)")), "13")
            self.assertEqual(lines, ["init"])

    def test_multivariate_assuming_contradictions(self):
        s = Session()
        s.submit("symbol x: Real, y: Real, z: Real")
        for bad in (
            "assuming x > y and y > x { x }",
            "assuming x >= 0 and y >= 0 and x + y < 0 { x + y }",
            "assuming x = y + 1 and y = x + 1 { x }",
            "assuming x >= y and y >= x and x != y { x }",
            "assuming x < y and y < z and z < x { x }",
            "assuming x > 0 { assuming y > 0 { assuming x + y <= 0 { x } } }",
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(FormaError, "E_CONFLICT"):
                s.submit(bad)
        self.assertIn("where", show(s.submit("assuming x >= 0 and y >= 0 and x + y <= 1 { x }")))
        self.assertIn("where", show(s.submit("assuming x >= 0 and y >= 0 and x != y { x }")))

    def test_disjunction_is_not_a_contradiction(self):
        # §04. The union of two nonempty open half-lines is feasible.
        s = Session()
        s.submit("symbol x:Real; q:=assuming x<0 or x>1 {x}")
        self.assertEqual(s.submit("subst(q,x=2)").term, 2)
        with self.assertRaisesRegex(FormaError, "E_DOMAIN"):
            s.submit("subst(q,x=1/2)")

    def test_compound_typeof_info_guards_and_rounding(self):
        s = Session()
        s.submit("symbol x: Real; record Sample { time: Real; value }")
        # Runtime typeof inspects all elements of arrays and collections.
        self.assertEqual(show(s.submit("Sample(0, [1, 1/2])")), "Sample{time: 0, value: [1, 1/2]}")
        self.assertEqual(str(s.submit("Sample(0, [1, 1/2])").type), "Sample[Vec[2, Rat]]")
        self.assertEqual(str(s.submit("Sample(0, [1, im])").type), "Sample[Vec[2, Complex]]")
        self.assertEqual(
            str(s.submit("Sample(0, [1, numeric(2)])").type), "Sample[Vec[2, Approx[Real]]]"
        )
        self.assertEqual(str(s.submit("Sample(0, seq(1, 1/2))").type), "Sample[Seq[Rat]]")
        # Runtime enforcement for typed Seq[Int] parameter succeeds on matching sequence.
        self.assertEqual(show(s.submit("first(q: Seq[Int]) := q[1]; first(seq(7, 8))")), "7")

        # info() preserves approximate, symbolic, and guard provenance on compound values.
        self.assertEqual(s.submit("info([numeric(pi), 1])")["kind"], "approximate")
        self.assertEqual(s.submit("info([x, 1])")["kind"], "symbolic")
        self.assertEqual(show(s.submit("info([simplify(x/x), 1]).conditions")), "x != 0")
        self.assertEqual(s.submit("info(interval(numeric(0), 1))")["kind"], "approximate")
        self.assertEqual(s.submit("info(Sample(numeric(pi), 1))")["kind"], "approximate")

        # Guards and rounding propagate through Interval, Record, and Collection.
        self.assertEqual(
            show(s.submit("assuming x > 0 { interval(0, 1) }")),
            "interval(0, 1) where x > 0",
        )
        self.assertEqual(
            show(s.submit("assuming x > 0 { Sample(1, 2) }")),
            "Sample{time: 1 where x > 0, value: 2 where x > 0}",
        )
        self.assertEqual(
            show(s.submit("assuming x > 0 { seq(1, 2) }")),
            "seq(1 where x > 0, 2 where x > 0)",
        )
        iv = s.submit("numeric(interval(0, pi), digits: 5)")
        self.assertTrue(iv.approximate)
        self.assertTrue(show(iv).startswith("≈ interval("))
        rec = s.submit("numeric(Sample(pi, 1/3), digits: 5)")
        self.assertTrue(rec.fields["time"].approximate)
        self.assertTrue(rec.fields["value"].approximate)

    def test_empty_or_non_module_import_is_e_module(self):
        with TemporaryDirectory() as folder:
            Path(folder, "Empty.forma").write_text("# empty\n", encoding="utf-8")
            Path(folder, "Wrong.forma").write_text("Wrong := 1\n", encoding="utf-8")
            s = Session(roots=[folder])
            with self.assertRaisesRegex(FormaError, "E_MODULE"):
                s.submit("import Empty")
            with self.assertRaisesRegex(FormaError, "E_MODULE"):
                s.submit("import Wrong")
