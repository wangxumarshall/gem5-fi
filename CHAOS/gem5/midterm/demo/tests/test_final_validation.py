"""Final validation tests: shared config propagation, real repeat phase
identities, and cross-file/terminal consistency (A/B/C/D groups).

All mutation tests operate on isolated temporary copies of real sessions.
Semantic tests drop the copied evidence_manifest.json unless the test
specifically exercises the integrity gate; integrity tests either keep or
re-seal a synthetic manifest as required.
"""
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))
sys.path.insert(0, str(HERE))

from cases import CASES, host_reference  # noqa
from runner import latest_session  # noqa
from telemetry.analyze import analyze_session, parse_inject_phase  # noqa
from telemetry.analyze import _collect_inject_entries  # noqa
from reports import text as T  # noqa
from test_integration import edit_jsonl, rewrite_gz  # noqa


def mutate_json(path, fn):
    p = Path(path)
    data = json.loads(p.read_text())
    fn(data)
    p.write_text(json.dumps(data, indent=2) + "\n")


def reseal_manifest(session):
    """Recompute recorded sha256 after a deliberate synthetic mutation."""
    mp = Path(session) / "evidence_manifest.json"
    data = json.loads(mp.read_text())
    for ph, info in (data.get("phases") or {}).items():
        for name in list((info.get("files") or {})):
            if name.startswith("log:"):
                fp = Path(session) / "logs" / name[4:]
            else:
                fp = Path(session / ph) / name
            if fp.exists():
                info["files"][name] = hashlib.sha256(
                    fp.read_bytes()).hexdigest()
    mp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


class Result:
    def __init__(self, d):
        self.dir = Path(d)
        self.verdict = json.loads((self.dir / "verdict.json").read_text())
        self.session = json.loads(
            (self.dir / "session_verdict.json").read_text())
        self.repeats = json.loads(
            (self.dir / "repeat_verdicts.json").read_text())
        self.numeric = json.loads(
            (self.dir / "numeric_verification.json").read_text())
        self.consistency = json.loads(
            (self.dir / "config_consistency.json").read_text())
        self.integrity = json.loads(
            (self.dir / "evidence_integrity.json").read_text())
        with (self.dir / "repeat_results.csv").open() as fh:
            self.repeat_csv = list(csv.DictReader(fh))
        with (self.dir / "summary.csv").open() as fh:
            self.summary = list(csv.DictReader(fh))

    @property
    def classification(self):
        return self.session["classification"]

    @property
    def stats(self):
        return self.session["repeat_stats"]

    @property
    def shared(self):
        return self.session["shared"]

    def run(self, phase="inject-1"):
        for r in self.repeats["runs"]:
            if r["phase"] == phase:
                return r
        return None

    def cls(self, phase="inject-1"):
        r = self.run(phase)
        return r["classification"] if r else None

    def conflict_phases(self):
        return {c.get("phase") for c in self.consistency.get("conflicts", [])}

    def has_conflict(self, phase, name_part, expected=None, actual=None):
        for c in self.consistency.get("conflicts", []):
            if c.get("phase") != phase:
                continue
            if name_part not in str(c.get("name")):
                continue
            if expected is not None and c.get("expected") != expected:
                continue
            if actual is not None and c.get("actual") != actual:
                continue
            return True
        return False


class FinalBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.sources = {}
        for cid in CASES:
            p = latest_session(cid)
            if p is None:
                raise unittest.SkipTest("no demo sessions (run run-all)")
            cls.sources[cid] = p
        cls._n = 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy(self, cid, keep_manifest=False, tag=""):
        type(self)._n += 1
        dst = Path(self.tmp.name) / (
            "%s-%s-%d" % (cid, tag or self._testMethodName,
                          type(self)._n))
        shutil.copytree(self.sources[cid], dst)
        mp = dst / "evidence_manifest.json"
        if mp.exists() and not keep_manifest:
            mp.unlink()
        return dst

    def clone_phase(self, session, src="inject-3", dst="inject-4"):
        """Create a synthetic extra phase dir by copying a real one and
        rewriting its own path references (clearly a test fixture)."""
        shutil.copytree(session / src, session / dst)
        log_src = session / "logs" / (src + ".log")
        log_dst = session / "logs" / (dst + ".log")
        if log_src.exists():
            log_dst.write_text(log_src.read_text().replace(
                "/" + src, "/" + dst))
        sel = session / dst / "selection.json"
        sel.write_text(sel.read_text().replace("/" + src, "/" + dst))

    def reanalyze(self, cid, session, planned=None, seal=False,
                  inject_dirs=None, logs_override=None, phase_map=None,
                  keep_manifest=False):
        session = Path(session)
        case = dict(CASES[cid])
        case["expected_value"] = host_reference(cid)
        if inject_dirs is None:
            inject_dirs = sorted(
                (d for d in session.iterdir()
                 if d.is_dir() and d.name.startswith("inject-")),
                key=lambda d: d.name)
        dirs = {"baseline": session / "baseline",
                "control": session / "control", "inject": inject_dirs}
        logs = {}
        for ph in ("baseline", "control"):
            logs[ph] = str(session / "logs" / (ph + ".log"))
        for d in inject_dirs:
            p = Path(d[1] if isinstance(d, (tuple, list)) else d)
            logs[p.name] = str(session / "logs" / (p.name + ".log"))
        if logs_override:
            logs.update(logs_override)
        run_meta = {"run_id": cid, "git_commit": "test",
                    "gem5_sha256": "test", "workload_sha256": "test",
                    "commands": [], "params": {}, "seed": "det",
                    "started": "", "finished": "", "duration_seconds": 0,
                    "logs": logs,
                    "planned_repeats": (planned if planned is not None
                                        else case["repeats"]),
                    "write_manifest": seal}
        if phase_map:
            run_meta["phase_map"] = phase_map
        analyze_session(case, session, dirs, run_meta)
        return Result(session)


class SharedConfigTests(FinalBase):
    """A01-A18: baseline/control/session configuration conflicts propagate."""

    def _all_inconclusive(self, r, expected_ratio="0/3"):
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "INCONCLUSIVE", ph)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 0)
        self.assertEqual(r.stats["sdc_ratio_planned"], expected_ratio)
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.stats["config_consistency"], "FAIL")

    def test_A01_control_model_conflict(self):
        s = self.copy("iex", tag="A01")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "phase control model",
                                       "M001", "M999"))
        self.assertEqual(r.shared["control_trust"], "FAIL")
        self.assertEqual(r.shared["baseline_trust"], "PASS")

    def test_A02_control_unit_conflict(self):
        s = self.copy("iex", tag="A02")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("unit", "IDU"))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "phase control unit",
                                       "IEX", "IDU"))

    def test_A03_control_injection_switch_on(self):
        s = self.copy("iex", tag="A03")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("inject", True))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict(
            "control", "injection switch consistent"))

    def test_A04_control_real_injection_event(self):
        s = self.copy("iex", tag="A04")
        inj = [l for l in (s / "inject-1/events.jsonl").read_text().splitlines()
               if '"event": "inject"' in l or '"event":"inject"' in l][0]
        p = s / "control/events.jsonl"
        p.write_text(p.read_text() + inj + "\n")
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "no injection events"))

    def test_A05_control_workload_mismatch(self):
        s = self.copy("iex", tag="A05")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("workload", "/tmp/other"))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("session", "workload"))

    def test_A06_control_target_pc_deviation(self):
        s = self.copy("iex", tag="A06")
        mutate_json(s / "control/selection.json",
                    lambda x: x.setdefault("env", {}).__setitem__(
                        "IEX_TARGET_PC", "4190000"))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict(
            "session", "control target config matches"))

    def test_A07_control_key_field_missing(self):
        s = self.copy("iex", tag="A07")
        mutate_json(s / "control/selection.json",
                    lambda x: x.pop("model", None))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "selection.model present"))

    def test_A08_baseline_injection_switch_on(self):
        s = self.copy("iex", tag="A08")
        mutate_json(s / "baseline/selection.json",
                    lambda x: x.__setitem__("inject", True))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertEqual(r.shared["baseline_trust"], "FAIL")
        self.assertTrue(r.has_conflict(
            "baseline", "injection switch consistent"))

    def test_A09_baseline_workload_mismatch(self):
        s = self.copy("iex", tag="A09")
        mutate_json(s / "baseline/selection.json",
                    lambda x: x.__setitem__("workload", "/tmp/other"))
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("session", "workload"))

    def test_A10_baseline_control_config_difference(self):
        s = self.copy("iex", tag="A10")
        p = s / "control/config.ini"
        p.write_text(p.read_text() + "\nunexpectedParam=1\n")
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("session", "config.ini"))

    def test_A11_baseline_simulator_panic(self):
        s = self.copy("iex", tag="A11")
        with (s / "logs/baseline.log").open("a") as fh:
            fh.write("panic: synthetic baseline panic\n")
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertEqual(r.shared["baseline_trust"], "FAIL")
        self.assertTrue(r.has_conflict("baseline", "simulator clean"))

    def test_A12_control_simulator_panic(self):
        s = self.copy("iex", tag="A12")
        with (s / "logs/control.log").open("a") as fh:
            fh.write("panic: synthetic control panic\n")
        r = self.reanalyze("iex", s)
        self._all_inconclusive(r)
        self.assertEqual(r.shared["control_trust"], "FAIL")
        self.assertTrue(r.has_conflict("control", "simulator clean"))

    def test_A13_baseline_wrong_result(self):
        s = self.copy("iex", tag="A13")
        p = s / "logs/baseline.log"
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}",
                            "RESULT=0x0000000000000009", p.read_text()))
        r = self.reanalyze("iex", s)
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "INCONCLUSIVE", ph)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 0)
        self.assertEqual(r.stats["sdc_ratio_planned"], "0/3")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.shared["baseline_trust"], "FAIL")

    def test_A14_control_wrong_result(self):
        s = self.copy("iex", tag="A14")
        p = s / "logs/control.log"
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}",
                            "RESULT=0x0000000000000009", p.read_text()))
        r = self.reanalyze("iex", s)
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "INCONCLUSIVE", ph)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 0)
        self.assertEqual(r.stats["sdc_ratio_planned"], "0/3")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.shared["control_trust"], "FAIL")

    def test_A15_sealed_manifest_control_model_conflict(self):
        s = self.copy("iex", keep_manifest=True, tag="A15")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        reseal_manifest(s)
        r = self.reanalyze("iex", s, seal=True)
        self.assertEqual(r.integrity["status"], "PASS")
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "phase control model",
                                       "M001", "M999"))

    def test_A16_historical_no_manifest_control_model_conflict(self):
        s = self.copy("iex", tag="A16")
        self.assertFalse((s / "evidence_manifest.json").exists())
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        r = self.reanalyze("iex", s)
        self.assertFalse(r.integrity["manifest_present"])
        self._all_inconclusive(r)
        self.assertTrue(r.has_conflict("control", "phase control model",
                                       "M001", "M999"))

    def test_A17_only_inject2_config_conflict(self):
        s = self.copy("iex", tag="A17")
        mutate_json(s / "inject-2/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.stats["sdc_count"], 2)
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.conflict_phases(), {"inject-2"})

    def test_A18_legal_baseline_unit_off(self):
        s = self.copy("iex", tag="A18")
        sel = json.loads((s / "baseline/selection.json").read_text())
        self.assertEqual(sel["unit"], "off")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.shared["baseline_trust"], "PASS")
        self.assertEqual(r.shared["control_trust"], "PASS")
        self.assertEqual(r.stats["config_consistency"], "PASS")
        self.assertEqual(r.classification, "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertEqual(r.stats["full_repeat_validation"], "PASS")


class RepeatPhaseTests(FinalBase):
    """B01-B22: real repeat identifiers, missing/extra/illegal phases."""

    def _missing_case(self, cid, remove, keep_only=None, tag=""):
        s = self.copy(cid, tag=tag or self._testMethodName)
        if keep_only is not None:
            for d in list((s).iterdir()):
                if d.is_dir() and d.name.startswith("inject-") and \
                        d.name not in keep_only:
                    shutil.rmtree(d)
        else:
            for name in remove:
                shutil.rmtree(s / name)
        return s

    def test_B01_missing_inject1(self):
        s = self._missing_case("iex", ["inject-1"])
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.run("inject-1")["present"])
        self.assertEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertEqual(r.stats["missing_phases"], ["inject-1"])
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B02_missing_inject2_preserves_inject3_identity(self):
        s = self._missing_case("iex", ["inject-2"])
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertFalse(r.run("inject-2")["present"])
        self.assertEqual(r.run("inject-2")["expected_index"], 2)
        self.assertIn("missing", r.run("inject-2")["priority_rule"])
        self.assertEqual(r.stats["planned_repeats"], 3)
        self.assertEqual(r.stats["executed_repeats"], 2)
        self.assertEqual(r.stats["missing_repeats"], 1)
        self.assertEqual(r.stats["missing_phases"], ["inject-2"])
        self.assertEqual(r.stats["sdc_count"], 2)
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B03_missing_inject3(self):
        s = self._missing_case("iex", ["inject-3"])
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertEqual(r.stats["missing_phases"], ["inject-3"])
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")

    def test_B04_only_inject2_retained(self):
        s = self._missing_case("iex", [], keep_only={"inject-2"})
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertEqual(r.stats["missing_phases"],
                         ["inject-1", "inject-3"])
        self.assertEqual(r.stats["executed_repeats"], 1)
        self.assertEqual(r.stats["sdc_ratio_planned"], "1/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_B05_only_inject3_retained(self):
        s = self._missing_case("iex", [], keep_only={"inject-3"})
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.stats["missing_phases"],
                         ["inject-1", "inject-2"])
        self.assertEqual(r.stats["sdc_ratio_planned"], "1/3")

    def test_B06_all_inject_dirs_missing(self):
        s = self._missing_case("iex", [], keep_only=set())
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["executed_repeats"], 0)
        self.assertEqual(r.stats["missing_repeats"], 3)
        self.assertEqual(r.stats["sdc_count"], 0)
        self.assertEqual(r.stats["sdc_ratio_planned"], "0/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual([x["phase"] for x in r.repeats["runs"]],
                         ["inject-1", "inject-2", "inject-3"])

    def test_B07_input_order_3_1_2(self):
        s = self.copy("iex", tag="B07")
        order = [s / "inject-3", s / "inject-1", s / "inject-2"]
        r = self.reanalyze("iex", s, inject_dirs=order)
        self.assertEqual([x["phase"] for x in r.repeats["runs"]],
                         ["inject-1", "inject-2", "inject-3"])
        self.assertEqual(r.classification, "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")

    def test_B08_input_order_2_3_1(self):
        s = self.copy("iex", tag="B08")
        order = [s / "inject-2", s / "inject-3", s / "inject-1"]
        r = self.reanalyze("iex", s, inject_dirs=order)
        self.assertEqual([x["phase"] for x in r.repeats["runs"]],
                         ["inject-1", "inject-2", "inject-3"])
        self.assertEqual(r.classification, "SDC")
        for i, r_ in enumerate(r.repeats["runs"], 1):
            self.assertEqual(r_["phase"], "inject-%d" % i)
            self.assertEqual(r_["classification"], "SDC")

    def test_B09_inject10_numeric_order_and_extra(self):
        self.assertEqual(parse_inject_phase("inject-10"), 10)
        self.assertEqual(parse_inject_phase("inject-2"), 2)
        self.assertIsNone(parse_inject_phase("inject-02"))
        self.assertIsNone(parse_inject_phase("inject-0"))
        self.assertIsNone(parse_inject_phase("bad"))
        entries, illegal, dup, conf = _collect_inject_entries(
            ["/x/inject-10", "/x/inject-2"], "/nonexistent", {})
        self.assertEqual([e["phase"] for e in entries],
                         ["inject-2", "inject-10"])
        self.assertEqual([e["index"] for e in entries], [2, 10])
        s = self.copy("iex", tag="B09")
        self.clone_phase(s, "inject-3", "inject-10")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["actual_phase_set"],
                         ["inject-1", "inject-2", "inject-3", "inject-10"])
        self.assertEqual(r.stats["extra_phases"], ["inject-10"])
        self.assertEqual(r.stats["extra_repeats"], 1)
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B10_extra_inject4_not_counted_in_planned_ratio(self):
        s = self.copy("iex", tag="B10")
        self.clone_phase(s, "inject-3", "inject-4")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["extra_repeats"], 1)
        self.assertEqual(r.stats["extra_phases"], ["inject-4"])
        self.assertEqual(r.stats["sdc_count_planned"], 3)
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertNotEqual(r.stats["sdc_ratio_planned"], "4/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.cls("inject-4"), "SDC")
        self.assertTrue(r.run("inject-4")["extra"])

    def test_B11_duplicate_inject2_input(self):
        s = self.copy("iex", tag="B11")
        inj = [s / "inject-1", s / "inject-2", s / "inject-2",
               s / "inject-3"]
        r = self.reanalyze("iex", s, inject_dirs=inj)
        self.assertEqual([x["phase"] for x in r.repeats["runs"]],
                         ["inject-1", "inject-2", "inject-3"])
        self.assertEqual(r.stats["duplicate_phase_entries"], 1)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertTrue(r.has_conflict("session", "unique"))

    def test_B12_inject2_dir_without_log(self):
        s = self.copy("iex", tag="B12")
        (s / "logs/inject-2.log").unlink()
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertEqual(r.stats["missing_repeats"], 0)
        self.assertTrue(r.has_conflict("inject-2", "log present"))
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B13_inject2_log_without_dir(self):
        s = self.copy("iex", tag="B13")
        shutil.rmtree(s / "inject-2")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-3"), "SDC")
        rec = r.run("inject-2")
        self.assertFalse(rec["present"])
        self.assertTrue(rec["has_log"])
        self.assertEqual(r.stats["missing_phases"], ["inject-2"])
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertTrue(r.has_conflict("inject-2", "orphan log"))
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B14_inject3_bound_to_inject2_log(self):
        s = self.copy("iex", tag="B14")
        wrong = {"inject-3": str(s / "logs/inject-2.log")}
        r = self.reanalyze("iex", s, logs_override=wrong)
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertNotEqual(r.classification, "SDC")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertIn(r.cls("inject-1"), ("SDC", "INCONCLUSIVE"))
        self.assertTrue(r.has_conflict("session", "inject-3 log belongs"))

    def test_B15_manifest_declared_phase_conflict(self):
        s = self.copy("iex", tag="B15")
        mp = s / "manifest.json"
        data = json.loads(mp.read_text())
        data["phases"]["inject-2"]["run_dir"] = str(s / "inject-3")
        mp.write_text(json.dumps(data, indent=2) + "\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertTrue(any(
            c.get("name") in ("manifest phase mapping",
                              "phase directory identity")
            for c in r.consistency.get("conflicts", [])))
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")

    def test_B16_illegal_phase_name(self):
        s = self.copy("iex", tag="B16")
        shutil.copytree(s / "inject-3", s / "inject-bad")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertTrue(r.stats["illegal_phase_entries"] >= 1)
        self.assertTrue(r.has_conflict("session", "names valid"))

    def test_B17_legitimate_session_relocation(self):
        s = self.copy("iex", tag="B17")
        dst = Path(self.tmp.name) / "moved-iex"
        shutil.copytree(s, dst)
        r = self.reanalyze("iex", dst)
        self.assertEqual(r.classification, "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertEqual(r.stats["full_repeat_validation"], "PASS")

    def test_B18_manifest_present_missing_inject2(self):
        s = self.copy("iex", keep_manifest=True, tag="B18")
        shutil.rmtree(s / "inject-2")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.integrity["status"], "FAIL")
        self.assertTrue(any(m.get("phase") == "inject-2"
                            for m in r.integrity.get("mismatches", [])))
        self.assertFalse(r.run("inject-2")["present"])
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B19_missing_inject2_inject3_alarm(self):
        s = self.copy("iex", tag="B19")
        shutil.rmtree(s / "inject-2")
        p = s / "logs/inject-3.log"
        txt = re.sub(r"MIDTERM_EXIT .*",
                     "MIDTERM_EXIT m5_fail instruction encountered 34",
                     p.read_text())
        p.write_text(txt + "m5_fail instruction encountered 34\n")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-3"), "DETECTED")
        self.assertEqual(r.stats["missing_phases"], ["inject-2"])
        self.assertEqual(r.stats["sdc_ratio_planned"], "1/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_B20_only_inject2_config_conflict_mmu(self):
        s = self.copy("mmu", tag="B20")
        mutate_json(s / "inject-2/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_B21_planned_one_actual_one(self):
        s = self.copy("idu-masked", tag="B21")
        r = self.reanalyze("idu-masked", s)
        self.assertEqual(r.stats["planned_repeats"], 1)
        self.assertEqual(r.stats["executed_repeats"], 1)
        self.assertEqual(r.stats["missing_repeats"], 0)
        self.assertEqual(r.stats["extra_repeats"], 0)
        self.assertEqual(r.classification, "MASKED")
        self.assertEqual(r.stats["full_repeat_validation"], "PASS")

    def test_B22_planned_three_actual_three(self):
        s = self.copy("iex", tag="B22")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.stats["planned_repeats"], 3)
        self.assertEqual(r.stats["executed_repeats"], 3)
        self.assertEqual(r.stats["missing_repeats"], 0)
        self.assertEqual(r.stats["extra_repeats"], 0)
        self.assertEqual(r.classification, "SDC")
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertEqual(r.stats["full_repeat_validation"], "PASS")


class OutputConsistencyTests(FinalBase):
    """D01-D10: JSON/CSV/terminal outputs agree with the real verdicts."""

    def test_D01_repeat_verdicts_match_repeat_csv(self):
        s = self.copy("iex", tag="D01")
        r = self.reanalyze("iex", s)
        self.assertEqual(
            [(x["phase"], x["classification"]) for x in r.repeats["runs"]],
            [(x["phase"], x["classification"]) for x in r.repeat_csv])

    def test_D02_session_verdict_matches_verdict(self):
        s = self.copy("iex", tag="D02")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.session["classification"],
                         r.verdict["classification"])
        self.assertEqual(r.session["repeat_stats"],
                         r.verdict["repeat_stats"])

    def test_D03_summary_csv_matches_session(self):
        s = self.copy("iex", tag="D03")
        r = self.reanalyze("iex", s)
        self.assertEqual(len(r.summary), 1)
        row = r.summary[0]
        self.assertEqual(row["verdict"], r.session["classification"])
        self.assertEqual(str(r.stats["planned_repeats"]),
                         row["planned_repeats"])
        self.assertEqual(str(r.stats["executed_repeats"]),
                         row["executed_repeats"])
        self.assertEqual(str(r.stats["sdc_ratio_planned"]),
                         row["sdc_ratio_planned"])
        self.assertEqual(str(r.stats["full_repeat_validation"]),
                         row["full_repeat_validation"])

    def test_D04_terminal_results_match_raw_classification(self):
        demo = str(DEMO / "demo.py")
        p = subprocess.run([sys.executable, demo, "--no-color", "results"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        for cid in ("iex", "idu", "mmu"):
            v = json.loads((self.sources[cid] / "verdict.json").read_text())
            self.assertIn(v["classification"], ("SDC", "MASKED",
                                                 "DETECTED"))
        self.assertIn("SDC", p.stdout)

    def test_D05_showcase_rate_matches_repeat_results(self):
        demo = str(DEMO / "demo.py")
        p = subprocess.run([sys.executable, demo, "--no-color", "showcase",
                            "--case", "iex"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        rv = json.loads((self.sources["iex"] / "repeat_verdicts.json")
                        .read_text())
        ratio = rv["repeat_stats"]["sdc_ratio_planned"]
        self.assertIn(ratio, p.stdout)
        self.assertIn("inject-1", p.stdout)
        self.assertIn("inject-3", p.stdout)

    def test_D06_config_failure_never_shows_full_pass(self):
        s = self.copy("iex", tag="D06")
        mutate_json(s / "control/selection.json",
                    lambda x: x.__setitem__("model", "M999"))
        r = self.reanalyze("iex", s)
        self.assertEqual(r.stats["config_consistency"], "FAIL")
        out = T.render_repeats(s)
        lines = out.splitlines()
        def value_after(label):
            for ln in lines:
                if label in ln:
                    return ln
            return ""
        self.assertIn("FAIL", value_after("完整重复验证"))
        self.assertIn("FAIL", value_after("对照可信度"))
        self.assertIn("INCONCLUSIVE", out)

    def test_D07_missing_phase_keeps_real_identifiers(self):
        s = self.copy("iex", tag="D07")
        shutil.rmtree(s / "inject-2")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual([x["phase"] for x in r.repeats["runs"]],
                         ["inject-1", "inject-2", "inject-3"])
        self.assertEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(
            {x["phase"]: x["classification"] for x in r.repeat_csv},
            {"inject-1": "SDC", "inject-2": "INCONCLUSIVE",
             "inject-3": "SDC"})

    def test_D08_missing_phase_not_counted_valid(self):
        s = self.copy("iex", tag="D08")
        shutil.rmtree(s / "inject-2")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["valid_experiments"], 2)
        self.assertEqual(r.stats["missing_repeats"], 1)
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")

    def test_D09_extra_phase_not_in_planned_numerator(self):
        s = self.copy("iex", tag="D09")
        self.clone_phase(s, "inject-3", "inject-4")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["sdc_count_planned"], 3)
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")
        self.assertNotIn("4/3", r.stats["sdc_ratio_planned"])

    def test_D10_historical_manifest_absence_is_reported(self):
        s = self.copy("iex", tag="D10")
        r = self.reanalyze("iex", s)
        self.assertFalse(r.integrity["manifest_present"])
        self.assertEqual(r.integrity["status"], "unavailable")
        self.assertTrue(any("历史会话无运行结束证据清单" in x
                            for x in r.session["reasons"]))
        out = T.render_consistency(s)
        self.assertIn("清单存在", out)
        self.assertIn("unavailable", out)


if __name__ == "__main__":
    unittest.main()
