import unittest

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
        # Inconsistent integer hypotheses (x = y = 1/2 has no integer solution) must be unsupported, not verified!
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
        # Real and mixed-Real inequalities must NEVER receive integer rounding!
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
        # Over Int: x >= 0, y >= 0, x + y <= 1, x - y >= 0 => x >= y and x+y <= 1.
        # Can y >= 1? Only if x >= 1, giving x + y >= 2 > 1! Wait: over R, y = 1/2, x = 1/2 satisfies all,
        # so over R, y <= 0 is FALSE! Over Int, y MUST be 0 (y <= 0)!
        reports = s.submit(
            """
            theorem int_bb_zero(x: Int, y: Int) given x >= 0 and y >= 0 and x + y <= 1 and x - y >= 0 prove y <= 0 by order
            theorem real_bb_fails(x: Real, y: Real) given x >= 0 and y >= 0 and x + y <= 1 and x - y >= 0 prove y <= 0 by order
            """,
            mode="verify",
        )
        self.assertEqual(reports["int_bb_zero"]["status"], "verified")
        self.assertEqual(reports["real_bb_fails"]["status"], "failed")

    def test_lean4_export_emits_omega_for_int_order_and_preserves_real_linarith(self):
        s = Session()
        prog = s.submit(
            """
            theorem round_up(n: Int) given 2 * n >= 3 prove n >= 2 by order
            theorem real_ord(x: Real) given x >= 1 prove x >= 0 by order
            """,
            mode="check",
        )
        _, artifacts = translate_program(prog)
        self.assertIn("omega", artifacts["round_up"].lean_source)
        self.assertIn("norm_cast", artifacts["round_up"].lean_source)
        self.assertNotIn("omega", artifacts["real_ord"].lean_source)
        self.assertIn("linarith", artifacts["real_ord"].lean_source)


if __name__ == "__main__":
    unittest.main()
