import tempfile
import unittest
from pathlib import Path

from forma.notebook import Notebook


class ReactiveNotebookTests(unittest.TestCase):
    def test_dependency_tracking_selective_invalidation_and_run_stale(self):
        nb = Notebook()
        c_a = nb.add_cell("a := 2")
        c_b = nb.add_cell("b := 100")
        c_c = nb.add_cell("c := a + 10; c")
        c_d = nb.add_cell("d := b + 5; d")
        c_e = nb.add_cell("c * 3")

        nb.run_all()
        self.assertEqual(nb.cell(c_c).value.term, 12)
        self.assertEqual(nb.cell(c_d).value.term, 105)
        self.assertEqual(nb.cell(c_e).value.term, 36)
        self.assertEqual(nb.dependencies(c_c), (c_a,))
        self.assertEqual(nb.dependents(c_a), (c_c, c_e))
        self.assertEqual(nb.dependents(c_b), (c_d,))

        # Replacing cell a invalidates ONLY a, c, e — independent cells b and d stay clean!
        invalidated = nb.replace_cell(c_a, "a := 5")
        self.assertEqual(invalidated, (c_a, c_c, c_e))
        self.assertEqual(nb.cell(c_a).status, "stale")
        self.assertEqual(nb.cell(c_c).status, "stale")
        self.assertEqual(nb.cell(c_e).status, "stale")
        self.assertEqual(nb.cell(c_b).status, "ok")
        self.assertEqual(nb.cell(c_d).status, "ok")
        self.assertEqual(nb.cell(c_d).value.term, 105)

        ran = nb.run_stale()
        self.assertEqual([c.cell_id for c in ran], [c_a, c_c, c_e])
        self.assertEqual(nb.cell(c_c).value.term, 15)
        self.assertEqual(nb.cell(c_e).value.term, 45)
        # Independent cells b and d were NOT re-executed.
        self.assertEqual(nb.cell(c_b).run_count, 1)
        self.assertEqual(nb.cell(c_d).run_count, 1)

    def test_lexical_shadowing_preserves_earlier_captured_closures(self):
        nb = Notebook()
        c1 = nb.add_cell("a := 1")
        c2 = nb.add_cell("f(x) := x + a")
        c3 = nb.add_cell("a := 10")
        c4 = nb.add_cell("[f(5), a]")

        nb.run_all()
        self.assertEqual([v.term for v in nb.cell(c4).value], [6, 10])
        self.assertEqual(nb.dependencies(c4), (c2, c3))

        # Editing c1 invalidates c2 and c4, leaving shadowed c3 clean!
        inv = nb.replace_cell(c1, "a := 4")
        self.assertEqual(inv, (c1, c2, c4))
        self.assertEqual(nb.cell(c3).status, "ok")
        nb.run_stale()
        self.assertEqual([v.term for v in nb.cell(c4).value], [9, 10])
        self.assertEqual(nb.cell(c3).run_count, 1)

        # Deleting shadowing cell c3 exposes c1's binding to c4 and invalidates c4.
        inv_del = nb.delete_cell(c3)
        self.assertEqual(inv_del, (c4,))
        nb.run_stale()
        self.assertEqual([v.term for v in nb.cell(c4).value], [9, 4])

    def test_failed_cell_publishes_no_bindings_and_keeps_dependents_stale(self):
        nb = Notebook()
        c1 = nb.add_cell("x := 10")
        c2 = nb.add_cell("y := x + 1")
        c3 = nb.add_cell("y * 2")
        nb.run_all()
        self.assertEqual(nb.cell(c3).value.term, 22)

        # Introduce runtime domain error in c2 (1/0).
        nb.replace_cell(c2, "y := 1 / 0")
        res = nb.run_cell(c2)
        self.assertEqual(res.status, "error")
        self.assertEqual(res.error.code, "E_DOMAIN")
        self.assertEqual(nb.cell(c1).status, "ok")
        self.assertEqual(nb.cell(c3).status, "stale")
        # Running c3 with run_dependencies=True sees failed upstream and does not run stale output.
        c3_after = nb.run_cell(c3, run_dependencies=True)
        self.assertEqual(c3_after.status, "stale")

        # Fixing c2 restores clean execution of c2 and c3.
        nb.replace_cell(c2, "y := x + 5")
        nb.run_cell(c3, run_dependencies=True)
        self.assertEqual(nb.cell(c2).status, "ok")
        self.assertEqual(nb.cell(c3).status, "ok")
        self.assertEqual(nb.cell(c3).value.term, 30)

    def test_automatic_figure_display_print_capture_check_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            nb = Notebook(output_dir=tmp)
            c_sym = nb.add_cell("symbol x: Real")
            c_fn = nb.add_cell("volume(t) := t * (12 - 2 * t)^2")
            c_plot = nb.add_cell("plot(volume(x), x in interval(0, 6))")
            c_print = nb.add_cell('print("peak", volume(2))')
            c_thm = nb.add_cell(
                "theorem box_bound(t: Real) given 0 <= t and t <= 6 "
                "prove volume(t) <= 128 by { "
                "have identity: 128 - volume(t) = 4 * (t - 2)^2 * (8 - t) by ring; "
                "have gap: 8 - t >= 0 by order; "
                "have sq: (t - 2)^2 >= 0 by squares; "
                "have prod: 4 * (t - 2)^2 * (8 - t) >= 0 by nonnegative; "
                "finish order }"
            )

            # Check cell without executing side effects.
            prog = nb.check_cell(c_print)
            self.assertIsNotNone(prog)

            nb.run_all()
            self.assertEqual(nb.cell(c_print).outputs, ("peak 128",))
            # Final Figure expression is automatically displayed to an SVG file (if matplotlib installed).
            figs = nb.cell(c_plot).figures
            if figs:
                self.assertEqual(figs[0]["source"], "final_output")
                self.assertTrue(Path(figs[0]["path"]).is_file())
            # Theorem cell verifies cleanly against upstream function definition.
            ver = nb.verify_cell(c_thm)
            self.assertIn("box_bound", ver)
            self.assertEqual(ver["box_bound"]["status"], "verified")

            summary = nb.summary()
            self.assertEqual(len(summary), 5)
            self.assertEqual(summary[0]["id"], c_sym)
            self.assertEqual(summary[1]["id"], c_fn)
            self.assertIn(c_fn, summary[2]["dependencies"])


if __name__ == "__main__":
    unittest.main()
