"""Exercise the primer as one session and the tutorials as independent lessons."""

import json
import re
import shlex
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from forma.runtime import Session

ROOT = Path(__file__).resolve().parents[1]


class PrimerTests(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        result = subprocess.run(
            [sys.executable, "-m", "forma", *args],
            input=stdin,
            cwd=ROOT,
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        # A REPL recovers from individual diagnostics and may still exit successfully.
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def test_repl_examples_in_reading_order(self):
        primer = (ROOT / "docs" / "Forma-Primer.md").read_text(encoding="utf-8")
        blocks = re.findall(
            r"^```forma\n(.*?)\n```\n\n```text\n(.*?)\n```$", primer, re.MULTILINE | re.DOTALL
        )
        self.assertGreater(len(blocks), 0)
        self.assertEqual(len(blocks), primer.count("```forma\n"))
        session = "\n".join(code for code, _ in blocks) + "\n:quit\n"
        expected = [line for _, output in blocks for line in output.splitlines()]
        self.assertEqual(self.run_cli("repl", stdin=session), expected)

    def test_critical_points_script(self):
        # Specification §01. Include the left endpoint as well as both stationary cuts.
        self.assertEqual(
            self.run_cli("run", "examples/critical-points.forma"),
            ["cut volume", "2 128", "6 0", "left endpoint 0 0"],
        )

    def run_python_example(self, name):
        result = subprocess.run(
            [sys.executable, str(ROOT / "examples" / name)],
            cwd=ROOT,
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def test_integer_bounds_and_lean_export(self):
        path = "examples/integer-bounds.forma"
        self.assertEqual(
            self.run_cli("run", path),
            [
                "At least five verified",
                "Five suffice verified",
                "Exactly five verified",
                "Spare space verified",
            ],
        )
        with TemporaryDirectory() as tmp:
            target = Path(tmp, "integer-bounds.lean")
            output = self.run_cli("verify", path, "--json", "--emit-lean", str(target))
            report = json.loads("\n".join(output))
            self.assertTrue(report["ok"])
            self.assertEqual(
                set(report["theorems"]), {"enoughBoxes", "fiveFit", "minimumBoxes", "spareSpace"}
            )
            source = target.read_text(encoding="utf-8")
            self.assertIn("have lower", source)
            self.assertIn("omega", source)
            self.assertNotIn("exact ?_", source)

    def test_reactive_notebook_example(self):
        self.assertEqual(
            self.run_python_example("reactive_notebook.py"),
            ["volume 128", "invalidated sheet formula report", "volume 392", "cut runs 1"],
        )

    def test_json_diagnostics_example(self):
        self.assertEqual(
            self.run_python_example("json_diagnostics.py"),
            ["check 1 E_IO missing.forma", "verify 1 E_IO -"],
        )

    def test_tutorial_examples_in_fresh_sessions(self):
        tutorials = (ROOT / "docs" / "tutorials.md").read_text(encoding="utf-8")
        self.assertIn("```forma\n", tutorials)
        for lesson in tutorials.split("\n## ")[1:]:
            title = lesson.splitlines()[0]
            with self.subTest(lesson=title), TemporaryDirectory() as tmp:
                if "```sh\n" in lesson:
                    continue
                blocks = re.findall(
                    r"^```(forma|text)\n(.*?)\n```$", lesson, re.MULTILINE | re.DOTALL
                )
                self.assertEqual(blocks[0][0], "forma")
                source = blocks[0][1]
                output = []
                session = Session(output=output.append, output_dir=tmp)
                if len(blocks) == 1 and "show(" in source:
                    session.submit(source, mode="check")
                    if find_spec("matplotlib"):
                        session.submit(source)
                        self.assertIn("gaps 0", "\n".join(output))
                else:
                    self.assertEqual([kind for kind, _ in blocks], ["forma", "text"])
                    session.submit(source)
                    self.assertEqual("\n".join(output), blocks[1][1])

    def test_tutorial_cli_commands(self):
        tutorials = (ROOT / "docs" / "tutorials.md").read_text(encoding="utf-8")
        commands = re.findall(r"^```sh\n(.*?)\n```$", tutorials, re.MULTILINE | re.DOTALL)
        results = []
        for block in commands:
            for line in block.splitlines():
                name, *args = shlex.split(line)
                self.assertEqual(name, "forma")
                self.assertIn(args[0], ("check", "run"))
                results.append(self.run_cli(*args))
        obligations, summary, checked, box = results
        self.assertIn("obligation: x != 0", obligations)
        quotient = json.loads("\n".join(summary))["items"][-1]
        self.assertEqual(quotient["type"], "Real")
        self.assertEqual(quotient["obligations"], ["x != 0"])
        self.assertTrue(checked[0].endswith("OK"))
        self.assertIn("Autodiff slope & curvature at 2 0 -48", box)
