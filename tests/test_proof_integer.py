import unittest
from unittest.mock import patch

from forma.lean import translate_program
from forma.runtime import Session


class IntegerLinearArithmeticProofTests(unittest.TestCase):
    def test_integer_strict_step_and_gcd_rounding_theorems(self):
        s = Session()
        reports = s.submit(
            """
            theorem pos_int(n: Int) given n > 0 prove n >= 1 by order
            theorem step_up(m: Int, n: Int) given m < n prove m + 1 <= n by order
            theorem gap_eq(n: Int) given n > 1 and n < 3 prove n = 2 by order
            theorem round_up(n: Int) given 2 * n >= 3 prove n >= 2 by order
            theorem gcd_tighten(x: Int, y: Int) given 2 * x + 2 * y <= 3 prove x + y <= 1 by order
            theorem exclude_mid(n: Int) given 1 <= n and n <= 3 and n != 2 prove n = 1 or n = 3 by order
            theorem branch_and_bound_int(x: Int, y: Int) given x + y >= 1 and x + y <= 1 and x - y >= 0 and x - y <= 0 prove x = 0 by order
            """,
            mode="verify",
        )
        for name in ("pos_int", "step_up", "gap_eq", "round_up", "gcd_tighten", "exclude_mid"):
            with self.subTest(theorem=name):
                self.assertEqual(reports[name]["status"], "verified")
        # The only real solution is x = y = 1/2, impossible over the integers.
        self.assertEqual(reports["branch_and_bound_int"]["status"], "unsupported")

    def test_integer_parity_inconsistent_hypotheses_and_soundness_vs_real(self):
        s = Session()
        reports = s.submit(
            """
            theorem parity_bad(a: Int, b: Int) given 2 * a + 2 * b = 5 prove a = 0 by order
            theorem real_not_int(x: Real) given 2 * x >= 3 prove x >= 2 by order
            theorem mixed_not_int(x: Real, n: Int) given 2 * x + 2 * n >= 3 prove x + n >= 2 by order
            theorem false_int(n: Int) given 2 * n >= 3 prove n >= 3 by order
            """,
            mode="verify",
        )
        # Parity impossibility (2a + 2b = 5 over Int) is detected as inconsistent hypotheses.
        self.assertEqual(reports["parity_bad"]["status"], "unsupported")
        # A real component prevents rounding the whole expression.
        self.assertEqual(reports["real_not_int"]["status"], "failed")
        self.assertEqual(reports["mixed_not_int"]["status"], "failed")
        self.assertEqual(reports["false_int"]["status"], "failed")

        # Counterexample refutation finds valid integer witness n = 2 for false_int.
        s2 = Session()
        s2.submit("theorem false_int(n: Int) given 2 * n >= 3 prove n >= 3 by order")
        ref = s2.submit("verify(false_int, refute: true)")
        self.assertEqual(ref["status"], "refuted")
        self.assertEqual(ref["counterexample"]["n"].term, 2)

    def test_multivariate_branch_and_bound_integer_consequence(self):
        s = Session()
        # 2*y <= 1 forces integer y <= 0. The real point x = y = 1/2 is allowed.
        reports = s.submit(
            """
            theorem int_bb_zero(x: Int, y: Int) given x >= 0 and y >= 0 and x + y <= 1 and x - y >= 0 prove y <= 0 by order
            theorem real_bb_fails(x: Real, y: Real) given x >= 0 and y >= 0 and x + y <= 1 and x - y >= 0 prove y <= 0 by order
            """,
            mode="verify",
        )
        self.assertEqual(reports["int_bb_zero"]["status"], "verified")
        self.assertEqual(reports["real_bb_fails"]["status"], "failed")

    def test_negative_rational_bounds_and_large_exact_coefficients(self):
        # MathWorld's notation table, floor and ceiling rows.
        # https://mathworld.wolfram.com/FloorFunction.html
        # https://mathworld.wolfram.com/CeilingFunction.html
        # n/2 < -3/2 excludes -3, whereas <= includes it. The final bound
        # is 2^53 plus a half and cannot safely pass through a binary float.
        reports = Session().submit(
            """
            theorem strict(n: Int) given n/2 < -3/2 prove n <= -4 by order
            theorem weak(n: Int) given n/2 <= -3/2 prove n <= -4 by order
            theorem below(n: Int) given 2*n <= -5 prove n <= -3 by order
            theorem large(n: Int) given 2*n >= 18014398509481985 prove n >= 9007199254740993 by order
            theorem rat(q: Rat) given 2*q >= 3 prove q >= 2 by order
            """,
            mode="verify",
        )
        for name in ("strict", "below", "large"):
            self.assertEqual(reports[name]["status"], "verified")
        for name in ("weak", "rat"):
            self.assertEqual(reports[name]["status"], "failed")
        self.assertIn("integer rounding", reports["below"]["trusted"])
        self.assertNotIn("integer rounding", reports["rat"]["trusted"])

    def test_multiple_exclusions_and_impossible_alternatives(self):
        exclusions = " and ".join(f"n != {i}" for i in range(1, 7))
        reports = Session().submit(
            f"""
            theorem oneLeft(n: Int) given 1 <= n <= 7 and {exclusions} prove n = 7 by order
            theorem noneLeft(n: Int) given 1 <= n <= 6 and {exclusions} prove n = n by order
            theorem either(n: Int) given 2*n = 1 or n = 2 prove n = 2 by order
            theorem odd(n: Int) prove 2*n != 5 by order
            """,
            mode="verify",
        )
        for name in ("oneLeft", "either", "odd"):
            self.assertEqual(reports[name]["status"], "verified")
        self.assertEqual(reports["noneLeft"]["status"], "unsupported")

    def test_mixed_constraints_keep_open_bounds_and_integrality(self):
        reports = Session().submit(
            """
            theorem impossible(x: Int, y: Int, r: Real) given x + y = 1 and x = y and r > 0 prove x = y by order
            theorem single(n: Int, r: Real) given n = r and 0 < r < 2 prove n = 1 by order
            theorem punctured(n: Int, r: Real) given n = r and r >= 0 and r != 0 prove n >= 1 by order
            theorem fractional(x: Real, n: Int) given 2*x*n >= 3 prove x*n >= 2 by order
            """,
            mode="verify",
        )
        self.assertEqual(reports["impossible"]["status"], "unsupported")
        self.assertEqual(reports["single"]["status"], "verified")
        self.assertEqual(reports["punctured"]["status"], "verified")
        self.assertEqual(reports["fractional"]["status"], "failed")

    def test_unfinished_integer_search_leaves_an_open_goal(self):
        src = "theorem cutoff(n: Int, r: Real) given n = r and 0 < r < 1 prove n = 0 by order"
        with patch("forma.proof._MAX_INTEGER_NODES", 1):
            report = Session().submit(src, mode="verify")["cutoff"]
        self.assertEqual(report["status"], "open")
        self.assertIn("order search limit", report["goals"])
        self.assertEqual(Session().submit(src, mode="verify")["cutoff"]["status"], "unsupported")

    def test_lean4_export_emits_omega_for_int_order_and_preserves_real_linarith(self):
        s = Session()
        prog = s.submit(
            """
            theorem round_up(n: Int) given 2 * n >= 3 prove n >= 2 by order
            theorem real_ord(x: Real) given x >= 1 prove x >= 0 by order
            theorem plan(n: Int) given 2*n >= 3 prove n > 1 by {
                have rounded: n >= 2 by order
                finish order
            }
            theorem cases(n: Int) given 1 <= n <= 3 and n != 2 prove n = 1 or n = 3 by order
            """,
            mode="check",
        )
        _, artifacts = translate_program(prog)
        self.assertIn("omega", artifacts["round_up"].lean_source)
        self.assertIn("norm_cast", artifacts["round_up"].lean_source)
        self.assertNotIn("omega", artifacts["real_ord"].lean_source)
        self.assertIn("linarith", artifacts["real_ord"].lean_source)
        self.assertEqual(artifacts["plan"].lean_source.count("omega"), 2)
        self.assertIn("split_ifs", artifacts["cases"].lean_source)
        self.assertNotIn("first | first |", artifacts["cases"].lean_source)


if __name__ == "__main__":
    unittest.main()
