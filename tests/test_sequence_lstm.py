"""Tests for sequence-to-label LSTM layers, architecture analysis, BPTT and WaveformData example."""

import io
import math
import random
import unittest
import xml.etree.ElementTree as ET
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from forma.runtime import Session
from forma.sequence import (
    HAS_NUMPY,
    _init_params,
    _np_forward_backward,
    _np_sigmoid,
    _py_forward_backward,
    predict_sequence,
    train_sequence,
)
from forma.syntax import FormaError
from forma.values import show

ROOT = Path(__file__).resolve().parents[1]
WAVEFORM_SCRIPT = ROOT / "examples" / "waveform-lstm.forma"


class SequenceArchitectureTests(unittest.TestCase):
    def test_analyze_network_matches_deep_network_designer_128(self):
        s = Session(output=self.fail)
        s.submit(
            """
            designerNet(seqIn, classes) := do {
                h := lstm(seqIn, "lstm", 128)
                d := dropout(h, 0.5)
                softmax(fullyConnected(d, "fc", classes))
            }
            """
        )
        rep = s.submit("analyzeNetwork(designerNet, input: [3], classes: 4)")
        self.assertEqual(int(rep["layers"].term), 5)
        self.assertEqual(int(rep["connections"].term), 4)
        self.assertEqual(int(rep["parameters"].term), 68100)
        self.assertEqual(int(rep["warnings"].term), 0)
        self.assertEqual(int(rep["errors"].term), 0)
        self.assertEqual(show(rep["inputShape"]), "[3]")
        self.assertEqual(show(rep["outputShape"]), "[4]")
        # Architecture parameter counting is exact integer arithmetic.
        exact_params = s.submit(
            "exact(analyzeNetwork(designerNet, input: [3], classes: 4).parameters)"
        )
        self.assertEqual(int(exact_params.term), 68100)
        self.assertFalse(exact_params.approximate)

    def test_architecture_validation_errors(self):
        s = Session()
        s.submit('net(x, c) := softmax(fullyConnected(dropout(lstm(x, "lstm", 8), 0.5), "fc", c))')
        for bad in (
            "analyzeNetwork(net, classes: 4)",
            "analyzeNetwork(net, input: [3, 48, 768], classes: 4)",
            'dup(x, c) := softmax(fullyConnected(lstm(x, "a", 8), "a", c)); analyzeNetwork(dup, input: [3], classes: 4)',
            'stacked(x, c) := softmax(fullyConnected(lstm(lstm(x, "a", 8), "b", 8), "fc", c)); analyzeNetwork(stacked, input: [3], classes: 4)',
            'badUnits(x) := lstm(x, "a", 0); analyzeNetwork(badUnits, input: [3])',
            'fixed(x,c) := fullyConnected(lstm(x,"h",4),"f",2); analyzeNetwork(fixed, input: [3], classes: 4)',
            'skip(x,c) := softmax(fullyConnected(x,"f",c)); analyzeNetwork(skip, input: [3], classes: 4)',
            'early(x,c) := fullyConnected(softmax(lstm(x,"h",4)),"f",c); analyzeNetwork(early, input: [3], classes: 4)',
            "analyzeNetwork(net, input: [3], classes: 1)",
        ):
            with self.subTest(bad=bad), self.assertRaises(FormaError):
                s.submit(bad)

    def test_network_diagram_for_sequence_lstm(self):
        s = Session(output=self.fail)
        s.submit(
            'designerNet(x, c) := softmax(fullyConnected(dropout(lstm(x, "lstm", 128), 0.5), "fc", c))'
        )
        s.submit(
            'fig := networkDiagram(designerNet, input: [3], classes: 4, title: "Waveform LSTM classifier")'
        )
        fig = s.env["fig"]
        self.assertEqual(fig.data.mode, "graph")
        self.assertEqual(fig.data.parameters, 68100)
        self.assertEqual(
            [layer.name for layer in fig.data.layers],
            ["Sequence Input", "LSTM (128)", "Dropout 0.5", "Fully Connected (4)", "Softmax"],
        )
        if find_spec("matplotlib"):
            from PIL import Image

            from forma.graphics import render

            with TemporaryDirectory() as folder:
                base = Path(folder) / "lstm"
                s.submit(f'save(fig, "{base.as_posix()}.svg")')
                s.submit(f'save(fig, "{base.as_posix()}.pdf")')
                svg = ET.parse(base.with_suffix(".svg"))
                texts = list(svg.getroot().itertext())
                self.assertIn("68,100 parameters", texts)
                self.assertIn("LSTM (128)", texts)
                self.assertIn("Softmax", texts)
                pdf = base.with_suffix(".pdf").read_bytes()
                self.assertIn(b"/FontFile2", pdf)
                buf = io.BytesIO()
                render(fig, buf, (640, 640), None)
                with Image.open(buf) as image:
                    self.assertEqual(image.size, (640, 640))


class SequenceBPTTTests(unittest.TestCase):
    def test_static_batch_checks_precede_training(self):
        s = Session()
        s.submit(
            'net(x,c) := fullyConnected(lstm(x,"h",3),"out",c); loss(p, y) := crossEntropy(p, y)'
        )
        for args, code in [
            ("net,loss,[[1],[2]],[1,2]", "E_SHAPE"),
            ("net,loss,[[[1]],[[2]]],[1]", "E_SHAPE"),
            ("net,loss,[[[1]],[[2]]],[1,3/2]", "E_TYPE"),
            ("net,loss,[[[1]],[[2]]],[1,2],validationLabels:[1]", "E_ARG"),
            ("net,fn(p)=>p,[[[1]],[[2]]],[1,2]", "E_TYPE"),
        ]:
            with self.subTest(args=args), self.assertRaisesRegex(FormaError, code):
                s.submit(f"trainSequence({args})", mode="check")

    def test_loss_uses_log_probabilities_before_softmax_underflow(self):
        # SciPy log_softmax, saturation example. The second log probability is -999.
        # https://docs.scipy.org/doc/scipy/reference/generated/scipy.special.log_softmax.html
        layers = (("softmax", None, 2, 2),)
        scores = [[1000.0, 1.0]]
        loss, probs, _ = _py_forward_backward(layers, {}, scores, [1], None, False)
        self.assertEqual(probs, [[1.0, 0.0]])
        self.assertEqual(loss, 999.0)
        if HAS_NUMPY:
            import numpy as np

            with np.errstate(over="raise", invalid="raise"):
                gates = _np_sigmoid(np.array([-1000.0, 1000.0]), np)
                self.assertEqual(gates.tolist(), [0.0, 1.0])
                loss, _, _ = _np_forward_backward(
                    layers, {}, np.array(scores), [1], None, False, np
                )
            self.assertEqual(loss, 999.0)

    def test_bptt_gradients_match_central_finite_differences_and_backends_agree(self):
        layers = (
            ("lstm", "lstm", 3, 4),
            ("fullyConnected", "fc1", 4, 3),
            ("relu", None, 3, 3),
            ("fullyConnected", "fc2", 3, 4),
            ("softmax", None, 4, 4),
        )
        py_params, count = _init_params(layers, random.Random(123))
        self.assertEqual(count, 4 * 4 * (3 + 4 + 1) + 3 * (4 + 1) + 4 * (3 + 1))
        seqs = [
            [[0.2, -0.5, 0.9], [0.7, 0.1, -0.4], [-0.3, 0.8, 0.2]],
            [
                [0.1, 0.2, 0.3],
                [-0.6, 0.4, 0.5],
                [0.9, -0.1, 0.0],
                [0.2, 0.7, -0.8],
                [-0.4, -0.2, 0.6],
            ],
            [[-0.9, 0.3, 0.1], [0.5, -0.7, 0.4], [0.0, 0.6, -0.2], [0.8, 0.2, -0.5]],
        ]
        targets = [0, 2, 3]
        py_loss, py_probs, py_grads = _py_forward_backward(
            layers, py_params, seqs, targets, random.Random(0), False
        )
        for row in py_probs:
            self.assertAlmostEqual(sum(row), 1.0, places=12)

        np_grads = None
        if HAS_NUMPY:
            import numpy as np

            np_params = {
                k: {n: np.asarray(v, dtype=np.float64) for n, v in d.items()}
                for k, d in py_params.items()
            }
            np_loss, np_probs, np_grads = _np_forward_backward(
                layers, np_params, seqs, targets, random.Random(0), False, np
            )
            self.assertAlmostEqual(py_loss, np_loss, places=12)
            for r1, r2 in zip(py_probs, np_probs):
                for a, b in zip(r1, r2):
                    self.assertAlmostEqual(a, b, places=12)

        eps = 1e-6
        for key, pdict in py_params.items():
            for name, arr in pdict.items():
                if isinstance(arr[0], list):
                    for r in range(len(arr)):
                        for c in range(len(arr[r])):
                            orig = arr[r][c]
                            arr[r][c] = orig + eps
                            lp, _, _ = _py_forward_backward(
                                layers, py_params, seqs, targets, random.Random(0), False
                            )
                            arr[r][c] = orig - eps
                            lm, _, _ = _py_forward_backward(
                                layers, py_params, seqs, targets, random.Random(0), False
                            )
                            arr[r][c] = orig
                            fd = (lp - lm) / (2 * eps)
                            self.assertAlmostEqual(py_grads[key][name][r][c], fd, delta=1e-7)
                            if np_grads is not None:
                                self.assertAlmostEqual(
                                    py_grads[key][name][r][c],
                                    float(np_grads[key][name][r, c]),
                                    delta=1e-12,
                                )
                else:
                    for i in range(len(arr)):
                        orig = arr[i]
                        arr[i] = orig + eps
                        lp, _, _ = _py_forward_backward(
                            layers, py_params, seqs, targets, random.Random(0), False
                        )
                        arr[i] = orig - eps
                        lm, _, _ = _py_forward_backward(
                            layers, py_params, seqs, targets, random.Random(0), False
                        )
                        arr[i] = orig
                        fd = (lp - lm) / (2 * eps)
                        self.assertAlmostEqual(py_grads[key][name][i], fd, delta=1e-7)
                        if np_grads is not None:
                            self.assertAlmostEqual(
                                py_grads[key][name][i], float(np_grads[key][name][i]), delta=1e-12
                            )

    def test_train_predict_determinism_and_backend_parity(self):
        from forma.runtime import Engine
        from forma.values import scalar

        s = Session(output=self.fail)
        s.submit(
            """
            net(x, c) := softmax(fullyConnected(dropout(lstm(x, "lstm", 6), 0.25), "fc", c))
            lossFn(p, y) := crossEntropy(p, y)
            # Variable-length 2-channel sequences (rising vs falling)
            trainX := seq(
                [[0.0, 0.1], [0.4, 0.5], [0.8, 0.9]],
                [[0.1, 0.0], [0.3, 0.4], [0.6, 0.7], [0.9, 1.0]],
                [[0.9, 0.8], [0.5, 0.4], [0.1, 0.0]],
                [[1.0, 0.9], [0.7, 0.6], [0.4, 0.3], [0.0, 0.1]]
            )
            trainY := [1, 1, 2, 2]
            valX := seq(
                [[0.0, 0.2], [0.5, 0.6], [0.9, 1.0]],
                [[1.0, 0.8], [0.5, 0.4], [0.0, 0.0]]
            )
            valY := [1, 2]
            """
        )
        opts = {
            "validationData": s.env["valX"],
            "validationLabels": s.env["valY"],
            "epochs": scalar(25),
            "batch": scalar(2),
            "rate": scalar(0.02),
            "gradientThreshold": scalar(1),
            "seed": scalar(7),
        }
        r_py = train_sequence(
            Engine(s),
            s.env["net"],
            s.env["lossFn"],
            s.env["trainX"],
            s.env["trainY"],
            opts,
            None,
            _force_python=True,
        )
        p_py = predict_sequence(r_py["network"], s.env["valX"], None, _force_python=True)
        self.assertGreater(float(p_py[0][0].term), float(p_py[0][1].term))
        self.assertGreater(float(p_py[1][1].term), float(p_py[1][0].term))
        self.assertEqual(float(r_py["validationAccuracy"].term), 1.0)
        # Trained SequenceModel can be passed directly to networkDiagram / analyzeNetwork.
        s.submit(
            """
            trained := trainSequence(net, lossFn, trainX, trainY,
                validationData: valX, validationLabels: valY,
                epochs: 25, batch: 2, rate: 0.02, gradientThreshold: 1, seed: 7)
            """
        )
        diag = s.submit("networkDiagram(trained.network)")
        self.assertEqual(diag.data.parameters, int(r_py["parameters"].term))
        fit = s.env["trained"]
        self.assertTrue(bool(fit["hasValidation"].term))
        history = [v.term for v in fit["validationHistory"]]
        self.assertEqual(fit["bestEpoch"].term, 1 + history.index(min(history)))
        self.assertEqual(fit["validationLoss"].term, min(history))
        for inspect in ("analyzeNetwork", "networkDiagram"):
            with self.subTest(inspect=inspect), self.assertRaisesRegex(FormaError, "E_SHAPE"):
                s.submit(f"{inspect}(trained.network, input: [4])")

        if HAS_NUMPY:
            r_np = train_sequence(
                Engine(s),
                s.env["net"],
                s.env["lossFn"],
                s.env["trainX"],
                s.env["trainY"],
                opts,
                None,
                _force_python=False,
            )
            p_np = predict_sequence(r_np["network"], s.env["valX"], None, _force_python=False)
            self.assertAlmostEqual(
                float(r_py["validationLoss"].term), float(r_np["validationLoss"].term), delta=1e-11
            )
            for row_py, row_np in zip(p_py, p_np):
                for a, b in zip(row_py, row_np):
                    self.assertAlmostEqual(float(a.term), float(b.term), delta=1e-11)

    def test_sequence_errors_and_exact_mode_rejection(self):
        s = Session()
        s.submit(
            """
            net(x, c) := softmax(fullyConnected(lstm(x, "lstm", 4), "fc", c))
            lossFn(p, y) := crossEntropy(p, y)
            xs := seq([[0.0, 1.0], [1.0, 0.0]], [[1.0, 0.0], [0.0, 1.0]])
            ys := [1, 2]
            """
        )
        for bad in (
            "exact(trainSequence(net, lossFn, xs, ys, epochs: 1))",
            "trainSequence(net, lossFn, xs, ys, validationData: xs)",
            "trainSequence(net, lossFn, xs, [1])",
            "trainSequence(net, lossFn, xs, [0, 1])",
            "trainSequence(net, lossFn, xs, ys, epochs: 0)",
            "trainSequence(net, lossFn, xs, ys, rate: 0)",
            "trainSequence(net, lossFn, xs, ys, gradientThreshold: -1)",
            'huge(x,c) := fullyConnected(lstm(x,"huge",4096),"out",c); trainSequence(huge,lossFn,xs,ys,epochs:1)',
            'withMismatch(x,c) := fullyConnected(lstm(x,"h",3),"f",3); trainSequence(withMismatch,lossFn,xs,ys,epochs:1)',
            "badObj(p, y) := p; trainSequence(net, badObj, xs, ys, epochs: 1)",
        ):
            with self.subTest(bad=bad), self.assertRaises(FormaError):
                s.submit(bad)

    def test_variable_length_seq_typechecks_and_predicts(self):
        s = Session(output=self.fail)
        s.submit(
            """
            makeRow(n) := [[numeric(t + c) for c in 1..3] for t in 1..n]
            ragged := seq(makeRow(2), makeRow(4), makeRow(3))
            """
        )
        self.assertEqual(s.submit("typeOf(ragged)"), "Seq[?]")
        self.assertEqual(len(s.env["ragged"].items), 3)
        self.assertEqual([len(item) for item in s.env["ragged"].items], [2, 4, 3])
        s.submit(
            'net(x,c) := fullyConnected(lstm(x,"h",3),"fc",c); '
            "objective(p,y) := crossEntropy(p,y); "
            "fit := trainSequence(net,objective,ragged,[1,2,1],epochs:3,batch:2,seed:5)"
        )
        fit = s.env["fit"]
        self.assertFalse(bool(fit["hasValidation"].term))
        self.assertIsNone(fit["validationLoss"])
        self.assertIsNone(fit["validationAccuracy"])
        self.assertEqual(fit["validationHistory"], ())
        self.assertEqual(s.submit("analyzeNetwork(fit.network).parameters"), fit["parameters"])
        self.assertEqual(s.submit("networkDiagram(fit.network)").data.layers[-1].name, "Softmax")
        self.assertEqual(
            s.submit("typeOf(predictSequence(fit.network,ragged))"), "Mat[?, ?, Approx[Real]]"
        )
        # Leading padding and other batch members cannot affect a sequence's scores.
        for force_python in (True, False):
            model = fit["network"]
            data = s.env["ragged"]
            batched = predict_sequence(model, data, None, _force_python=force_python)
            for seq, row in zip(data.items, batched, strict=True):
                single = predict_sequence(model, (seq,), None, _force_python=force_python)[0]
                for value, expected in zip(row, single, strict=True):
                    self.assertTrue(value.approximate)
                    self.assertAlmostEqual(float(value.term), float(expected.term), places=12)
                self.assertAlmostEqual(math.fsum(float(v.term) for v in row), 1, places=12)


class WaveformExampleTests(unittest.TestCase):
    def test_waveform_lstm_example_script(self):
        lines = []
        s = Session(output=lines.append)
        source = WAVEFORM_SCRIPT.read_text(encoding="utf-8")
        s.submit(source, str(WAVEFORM_SCRIPT), mode="check")
        s.submit(source, str(WAVEFORM_SCRIPT), mode="run")
        joined = "\n".join(lines)
        self.assertIn("5 layers, 4 connections, 68100 parameters, 0 warnings, 0 errors", joined)
        # Reconstruct the confusion matrix independently from the highest class scores.
        expected = [[0] * 4 for _ in range(4)]
        for label, row in zip(s.env["yTest"], s.env["scores"], strict=True):
            choice = max(range(4), key=lambda j: float(row[j].term))
            expected[int(label.term) - 1][choice] += 1
        self.assertEqual([sum(row) for row in expected], [3] * 4)
        observed = [[int(v.term) for v in row] for row in s.env["confusion"]]
        self.assertEqual(observed, expected)
        hits = sum(expected[i][i] for i in range(4))
        self.assertEqual(s.env["testAccuracy"].term * 12, hits)
        # The seed fixes sampling, while the floating-point backend can change
        # the selected checkpoint. Require each class to appear among correct
        # predictions and at least ten correct labels on this small fixture.
        self.assertTrue(all(expected[i][i] for i in range(4)))
        self.assertGreaterEqual(hits, 10)
        self.assertIn(f"Test accuracy: {show(s.env['testAccuracy'])}", lines)
        self.assertEqual(s.env["probeLabels"], ("sine", "square", "triangle", "sawtooth"))
        self.assertEqual(s.env["trained"]["parameters"].term, 2788)
        self.assertEqual(s.env["architecture"].data.parameters, 68100)


if __name__ == "__main__":
    unittest.main()
