"""Adapter tests against the read-only historical regression evidence."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))

import paths  # noqa
from adapters import snapshot, unit_chain, TRACE_FILES  # noqa
from validate_regression import UNITS  # noqa
from evidence_validation import count_injections, load_trace  # noqa

FULL1 = paths.REPO.parent / "regression" / "full-1"


@unittest.skipUnless(FULL1.exists(), "historical regression/full-1 missing")
class AdapterTests(unittest.TestCase):
    def test_all_13_units_inject(self):
        for unit in TRACE_FILES:
            run = FULL1 / (unit + "-inject")
            if not run.exists():
                self.fail("missing evidence dir %s" % run)
            snap = snapshot(run)
            self.assertEqual(snap["inject_count"], 1, unit)
            self.assertTrue(snap["activation"], unit)
            self.assertEqual(snap["trace_errors"], [], unit)
            # cross-check with the existing evidence validator
            rows, st, errs = load_trace(unit, run)
            self.assertEqual(st, "PASS", (unit, errs))
            self.assertEqual(
                count_injections(unit, rows, UNITS[unit]), 1, unit)

    def test_control_has_no_injection(self):
        for unit in TRACE_FILES:
            run = FULL1 / (unit + "-control")
            snap = snapshot(run)
            self.assertEqual(snap["inject_count"], 0, unit)

    def test_chain_levels_are_known(self):
        for unit in TRACE_FILES:
            snap = snapshot(FULL1 / (unit + "-inject"))
            chain = unit_chain(snap)
            for st in chain["steps"]:
                self.assertIn(st["level"], ("DIRECT", "CORRELATED",
                                            "INFERRED", "MISSING"), unit)

    def test_mmu_chain_steps(self):
        snap = snapshot(FULL1 / "mmu-final-inject")
        chain = unit_chain(snap)
        titles = [s["title"] for s in chain["steps"]]
        self.assertTrue(any("翻译" in t for t in titles))
        self.assertTrue(chain["propagation"]["propagated"])
        self.assertEqual(chain["facts"].get("pa_after"), "80012008")

    def test_idu_chain_steps(self):
        snap = snapshot(FULL1 / "IDU-inject")
        chain = unit_chain(snap)
        self.assertTrue(chain["propagation"]["propagated"])
        self.assertEqual(chain["facts"].get("retired_value"), 4294967293)

    def test_iex_chain_steps(self):
        snap = snapshot(FULL1 / "IEX-inject")
        chain = unit_chain(snap)
        self.assertTrue(chain["propagation"]["propagated"])
        self.assertIn("injection_event_id", chain["facts"])


if __name__ == "__main__":
    unittest.main()
