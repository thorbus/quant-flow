import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import quantflow as q


class TestDesk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = q.read(q.SAMPLE)

    def test_flow(self):
        bars = [replace(b, taker_buy=b.volume) for b in self.b[:12]]
        self.assertEqual(q.indicators(bars)[0], 1)
        self.assertEqual(
            q.indicators([replace(b, volume=0, taker_buy=0) for b in bars])[0], 0
        )

    def test_future_bars_cannot_change_history(self):
        for rule in ("Flow", "Channel"):
            a = q.run(self.b[:503], rule)
            b = q.run(self.b, rule)
            self.assertEqual(a["curve"], b["curve"][:504])

    def test_gap_stop(self):
        for side in [-1, 1]:
            bars = [
                replace(b, open=100, high=101, low=99, close=100) for b in self.b[:14]
            ]
            px = 100 - 10 * side
            bars[-1] = replace(bars[-1], open=px, low=px, high=px, close=px)
            with patch("quantflow.signal", return_value=side):
                t = q.run(bars, "Flow", 0)["trades"][0]
                self.assertEqual(t["exit_price"], px)
                self.assertEqual(t["net"], -125)

    def test_ledger_and_session(self):
        for rule in ("Flow", "Channel"):
            r = q.run(self.b, rule)
            self.assertTrue(r["trades"])
            self.assertEqual(r["position"], "Flat")
            self.assertAlmostEqual(
                r["curve"][-1], 10000 + sum(t["net"] for t in r["trades"])
            )
            for t in r["trades"]:
                self.assertEqual(t["entry"][:10], t["exit_bar"][:10])
            self.assertLess(r["curve"][-1], q.run(self.b, rule, 0)["curve"][-1])

    def test_bootstrap(self):
        d = q.run(self.b, "Flow")["daily"]
        self.assertEqual(q.bootstrap(d), q.bootstrap(d))
        self.assertIsNone(q.bootstrap({}))

    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            n, state = q.paper(self.b[:30], path, 5)
            path.write_text(json.dumps(state))
            self.assertEqual(q.paper(self.b[:30], path, 5), (n, state))
            self.assertEqual(q.paper(self.b, path, 5)[0], 30)
            for seq in (self.b[:20], self.b[1:]):
                with self.assertRaises(ValueError):
                    q.paper(seq, path, 5)
            with self.assertRaises(ValueError):
                q.paper(self.b, path, 2)

    def test_bad_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.csv"
            h, a, b, c = q.SAMPLE.read_text().splitlines()[:4]
            for rows in [[h, a, c], [h, a, a], [h, a.replace(a.split(",")[1], "nan")]]:
                p.write_text("\n".join(rows))
                with self.assertRaises(ValueError):
                    q.read(p)
