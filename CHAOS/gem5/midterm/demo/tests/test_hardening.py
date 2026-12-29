"""Hardening negative/positive tests: repeats, config consistency, numeric.

Semantic mutation tests drop any copied evidence_manifest.json so the
integrity gate does not mask the specific semantic check under test; the
dedicated integrity tests (B12 / D07) exercise the manifest itself.
"""
import gzip
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))

from cases import CASES, host_reference  # noqa
from runner import latest_session  # noqa
from telemetry.analyze import analyze_session  # noqa
from telemetry.consistency import build_evidence_manifest  # noqa
from test_integration import edit_jsonl, rewrite_gz  # noqa


class Result:
    def __init__(self, d):
        self.dir = Path(d)
        self.verdict = json.loads((self.dir / "verdict.json").read_text())
        self.session = json.loads((self.dir / "session_verdict.json").read_text())
        self.repeats = json.loads((self.dir / "repeat_verdicts.json").read_text())
        self.numeric = json.loads(
            (self.dir / "numeric_verification.json").read_text())
        self.consistency = json.loads(
            (self.dir / "config_consistency.json").read_text())
        self.integrity = json.loads(
            (self.dir / "evidence_integrity.json").read_text())

    @property
    def classification(self):
        return self.session["classification"]

    @property
    def stats(self):
        return self.session["repeat_stats"]

    def run(self, phase="inject-1"):
        for r in self.repeats["runs"]:
            if r["phase"] == phase:
                return r
        return None

    def cls(self, phase="inject-1"):
        r = self.run(phase)
        return r["classification"] if r else None

    def num(self, phase="inject-1"):
        return self.numeric["phases"].get(phase, {})


class HardeningBase(unittest.TestCase):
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

    def reanalyze(self, cid, session, planned=None, seal=False):
        session = Path(session)
        case = dict(CASES[cid])
        case["expected_value"] = host_reference(cid)
        inj_dirs = sorted(d for d in session.iterdir()
                          if d.is_dir() and d.name.startswith("inject-"))
        dirs = {"baseline": session / "baseline",
                "control": session / "control", "inject": inj_dirs}
        logs = {}
        for ph in ("baseline", "control"):
            logs[ph] = str(session / "logs" / (ph + ".log"))
        for d in inj_dirs:
            logs[d.name] = str(session / "logs" / (d.name + ".log"))
        run_meta = {"run_id": cid, "git_commit": "test",
                    "gem5_sha256": "test", "workload_sha256": "test",
                    "commands": [], "params": {}, "seed": "det",
                    "started": "", "finished": "", "duration_seconds": 0,
                    "logs": logs,
                    "planned_repeats": (planned if planned is not None
                                        else case["repeats"]),
                    "write_manifest": seal}
        analyze_session(case, session, dirs, run_meta)
        return Result(session)


class RepeatTests(HardeningBase):
    def _panic(self, cid, phase):
        s = self.copy(cid, tag="panic-" + phase)
        p = s / "logs" / (phase + ".log")
        p.write_text(p.read_text() + "panic: fake test panic\n")
        return self.reanalyze(cid, s)

    def test_A01_inject1_panic(self):
        r = self._panic("iex", "inject-1")
        self.assertEqual(r.cls("inject-1"), "SIMULATOR_ERROR")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 2)
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_A02_inject2_panic(self):
        r = self._panic("iex", "inject-2")
        self.assertEqual(r.cls("inject-2"), "SIMULATOR_ERROR")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 2)
        self.assertEqual(r.stats["sdc_ratio_planned"], "2/3")

    def test_A03_inject3_panic(self):
        r = self._panic("mmu", "inject-3")
        self.assertEqual(r.cls("inject-3"), "SIMULATOR_ERROR")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A04_inject2_idu_missing_consumer(self):
        s = self.copy("idu", tag="A04")
        edit_jsonl(s / "inject-2/events.jsonl",
                   lambda r: None if r.get("type") == "consumer_retire" else r)
        r = self.reanalyze("idu", s)
        self.assertNotEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A05_inject3_mmu_missing_prop(self):
        s = self.copy("mmu", tag="A05")
        rewrite_gz(s / "inject-3/prop_evt.txt.gz",
                   lambda l: None if ("kind=lsu_request" in l or
                                      "kind=rf_writeback" in l or
                                      "kind=consumer" in l) else l)
        r = self.reanalyze("mmu", s)
        self.assertNotEqual(r.cls("inject-3"), "SDC")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A06_inject2_missing_output(self):
        s = self.copy("iex", tag="A06")
        p = s / "logs/inject-2.log"
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}\n", "", p.read_text()))
        r = self.reanalyze("iex", s)
        self.assertNotEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A07_inject3_duplicate_injection(self):
        s = self.copy("iex", tag="A07")
        p = s / "inject-3/events.jsonl"
        lines = p.read_text().splitlines()
        inj = [x for x in lines if '"event": "inject"' in x or
               '"event":"inject"' in x][0]
        lines.append(inj)
        p.write_text("\n".join(lines) + "\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A08_inject2_alarm(self):
        s = self.copy("iex", tag="A08")
        p = s / "logs/inject-2.log"
        txt = re.sub(r"MIDTERM_EXIT .*",
                     "MIDTERM_EXIT m5_fail instruction encountered 34",
                     p.read_text())
        p.write_text(txt + "m5_fail instruction encountered 34\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-2"), "DETECTED")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A09_missing_inject2_dir(self):
        s = self.copy("iex", tag="A09")
        shutil.rmtree(s / "inject-2")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["planned_repeats"], 3)
        self.assertEqual(r.stats["executed_repeats"], 2)
        self.assertFalse(r.stats["complete_repeats"])
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")

    def test_A10_planned_three_executed_two(self):
        s = self.copy("iex", tag="A10")
        shutil.rmtree(s / "inject-3")
        r = self.reanalyze("iex", s, planned=3)
        self.assertEqual(r.stats["planned_repeats"], 3)
        self.assertEqual(r.stats["executed_repeats"], 2)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")

    def test_A11_second_injection_not_hit(self):
        s = self.copy("iex", tag="A11")
        edit_jsonl(s / "inject-2/events.jsonl",
                   lambda r: None if r.get("event") == "inject" else r)
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-2"), "NOT_INJECTED")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_A12_mixed_classifications(self):
        s = self.copy("idu", tag="A12")
        edit_jsonl(s / "inject-2/events.jsonl",
                   lambda r: None if r.get("type") == "consumer_retire" else r)
        r = self.reanalyze("idu", s)
        classes = [x["classification"] for x in r.repeats["runs"]]
        self.assertEqual(len(set(classes)), 2)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["full_repeat_validation"], "FAIL")
        self.assertEqual(r.stats["sdc_count"], 2)


class ConsistencyTests(HardeningBase):
    def _edit_sel(self, cid, phase, fn):
        s = self.copy(cid, tag="sel-" + phase)
        p = s / phase / "selection.json"
        sel = json.loads(p.read_text())
        fn(sel)
        p.write_text(json.dumps(sel, indent=2) + "\n")
        return self.reanalyze(cid, s)

    def test_B01_selection_inject_false_with_events(self):
        r = self._edit_sel("iex", "inject-1",
                           lambda sel: sel.__setitem__("inject", False))
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_B02_control_config_off_but_injected(self):
        s = self.copy("iex", tag="B02")
        p = s / "control/events.jsonl"
        lines = p.read_text().splitlines()
        inj = [x for x in (s / "inject-1/events.jsonl").read_text().splitlines()
               if '"event": "inject"' in x or '"event":"inject"' in x][0]
        lines.append(inj)
        p.write_text("\n".join(lines) + "\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_B03_baseline_has_real_injection(self):
        s = self.copy("iex", tag="B03")
        p = s / "baseline/selection.json"
        sel = json.loads(p.read_text())
        sel["unit"] = "IEX"
        p.write_text(json.dumps(sel, indent=2) + "\n")
        inj = [x for x in (s / "inject-1/events.jsonl").read_text().splitlines()
               if '"event": "inject"' in x or '"event":"inject"' in x][0]
        (s / "baseline/events.jsonl").write_text(inj + "\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertTrue(any("no injection events" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B04_model_mismatch(self):
        r = self._edit_sel("iex", "inject-1",
                           lambda sel: sel.__setitem__("model", "M002"))
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        s = self.copy("iex", tag="B04b")
        def mut(x):
            if x.get("event") == "inject":
                x["model"] = "IEX-M999"
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r2 = self.reanalyze("iex", s)
        self.assertEqual(r2.cls("inject-1"), "INCONCLUSIVE")

    def test_B05_unit_mismatch(self):
        r = self._edit_sel("iex", "inject-1",
                           lambda sel: sel.__setitem__("unit", "IDU"))
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_B06_target_pc_conflict(self):
        def mut(sel):
            sel.setdefault("env", {})["IEX_TARGET_PC"] = "4194580"
        r = self._edit_sel("iex", "inject-1", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertTrue(any("target PC" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B07_ordinal_conflict(self):
        def mut(sel):
            sel.setdefault("env", {})["IEX_SELECT_ORDINAL"] = "2"
        r = self._edit_sel("iex", "inject-1", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertTrue(any("ordinal" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B08_workload_sha_mismatch(self):
        def mut(sel):
            sel["workload"] = "/tmp/other_workload"
        r = self._edit_sel("iex", "control", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertTrue(any("workload" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B09_gem5_identity_conflict(self):
        def mut(sel):
            sel["gem5"] = "/tmp/other_gem5.opt"
        r = self._edit_sel("iex", "control", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertTrue(any("gem5" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B10_cross_case_log_mixing(self):
        s = self.copy("iex", tag="B10")
        shutil.copyfile(self.sources["mmu"] / "logs/baseline.log",
                        s / "logs/baseline.log")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_B11_cross_run_trace_config_mixing(self):
        s = self.copy("iex", tag="B11")
        p = s / "inject-1/selection.json"
        sel = json.loads(p.read_text())
        tf = sel["env"]["IEX_TRACE_FILE"].replace("inject-1", "inject-2")
        sel["env"]["IEX_TRACE_FILE"] = tf
        p.write_text(json.dumps(sel, indent=2) + "\n")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_B12_raw_evidence_changed_manifest_stale(self):
        s = self.copy("iex", tag="B12")
        r = self.reanalyze("iex", s, seal=True)
        self.assertEqual(r.integrity["status"], "PASS")
        self.assertEqual(r.classification, "SDC")
        p = s / "logs/inject-1.log"
        p.write_text(p.read_text() + "\n")
        r2 = self.reanalyze("iex", s)
        self.assertEqual(r2.integrity["status"], "FAIL")
        self.assertEqual(r2.classification, "INCONCLUSIVE")

    def test_B13_key_config_field_missing(self):
        def mut(sel):
            sel.pop("model", None)
        r = self._edit_sel("iex", "inject-1", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_B14_env_contradicts_selection(self):
        def mut(sel):
            sel.setdefault("env", {})["IEX_FAULT_ENABLED"] = "0"
        r = self._edit_sel("iex", "inject-1", mut)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertTrue(any("injection switch" in c.get("name")
                            for c in r.consistency["conflicts"]))

    def test_B15_phase_contradicts_injection_state(self):
        r = self._edit_sel("iex", "inject-2",
                           lambda sel: sel.__setitem__("inject", False))
        self.assertEqual(r.cls("inject-2"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")


class NumericTests(HardeningBase):
    def _iex_log(self, cid, phase, old, new):
        s = self.copy(cid, tag="num-" + phase)
        p = s / "logs" / (phase + ".log")
        p.write_text(p.read_text().replace(old, new))
        return self.reanalyze(cid, s)

    def test_C01_iex_final_output_tampered(self):
        r = self._iex_log("iex", "inject-1", "RESULT=0x0000000000000008",
                          "RESULT=0x0000000000000099")
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])
        self.assertEqual(r.num("inject-1")["expected_faulty_output"], 8)
        self.assertEqual(r.num("inject-1")["observed_output"], 0x99)

    def test_C02_iex_intermediate_tampered(self):
        s = self.copy("iex", tag="C02")

        def mut(x):
            if x.get("event") == "inject":
                x["faulty"] = "0x0000000000000005"
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r = self.reanalyze("iex", s)
        self.assertNotEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_C03_iex_downstream_relation_conflict(self):
        s = self.copy("iex", tag="C03")

        def mut(x):
            if x.get("event") == "writeback" and x.get("seq") == 5:
                for d in x.get("dests") or []:
                    d["value"] = "0x0000000000000009"
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C04_idu_decode_semantics_conflict(self):
        s = self.copy("idu", tag="C04")

        def mut(x):
            if x.get("type") == "inject":
                x["actual_leaf"] = "add"
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r = self.reanalyze("idu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C05_idu_consumer_value_tampered(self):
        s = self.copy("idu", tag="C05")

        def mut(x):
            if x.get("type") == "consumer_retire":
                x["src1_value"] = 12345
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r = self.reanalyze("idu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_C06_idu_final_output_conflict(self):
        r = self._iex_log("idu", "inject-1",
                          "RESULT=0x0000000100000004",
                          "RESULT=0x0000000000000099")
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C07_mmu_access_addr_vs_fault_target(self):
        s = self.copy("mmu", tag="C07")

        def mut(l):
            if "kind=memory_response" in l and "result_consumed=1" in l:
                return l.replace("pa=80012008", "pa=80012010")
            return l
        rewrite_gz(s / "inject-1/prop_evt.txt.gz", mut)
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_C08_mmu_request_response_conflict(self):
        s = self.copy("mmu", tag="C08")

        def mut(l):
            if ("kind=lsu_request" in l and "fault_id=1" in l and
                    "pa=80012008" in l):
                return l.replace("pa=80012008", "pa=80012000")
            return l
        rewrite_gz(s / "inject-1/prop_evt.txt.gz", mut)
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C09_mmu_addr_vs_static_data(self):
        s = self.copy("mmu", tag="C09")

        def mut(l):
            if "fault_id=1" in l and "result_consumed=1" in l and \
                    "kind=memory_response" in l:
                return l.replace("pa=80012008", "pa=80012000")
            return l
        rewrite_gz(s / "inject-1/prop_evt.txt.gz", mut)
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C10_mmu_uart_output_tampered(self):
        s = self.copy("mmu", tag="C10")
        (s / "inject-1/system.terminal").write_text("0000000000000063\n")
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertFalse(r.num("inject-1")["consistent"])

    def test_C11_mmu_masked_abnormal_output(self):
        s = self.copy("mmu-masked", tag="C11")
        (s / "inject-1/system.terminal").write_text("000000000000006b\n")
        r = self.reanalyze("mmu-masked", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_C12_mmu_wrong_translation_id(self):
        s = self.copy("mmu", tag="C12")

        def mut(l):
            if "fault_id=1" in l and ("kind=rf_writeback" in l or
                                      "kind=commit" in l or
                                      "kind=consumer" in l) and \
                    "translation_id=2" in l:
                return l.replace("translation_id=2", "translation_id=9")
            return l
        rewrite_gz(s / "inject-1/prop_evt.txt.gz", mut)
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_C13_mmu_missing_propagation_step(self):
        s = self.copy("mmu", tag="C13")
        rewrite_gz(s / "inject-1/prop_evt.txt.gz",
                   lambda l: None if ("kind=rf_writeback" in l and
                                      "fault_id=1" in l) else l)
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")

    def test_C14_error_overwritten_still_sdc_attempt(self):
        s = self.copy("iex", tag="C14")

        def mut(x):
            if x.get("event") == "writeback" and x.get("seq") == 5:
                for d in x.get("dests") or []:
                    d["value"] = "0x0000000100000008"
            return x
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        r = self.reanalyze("iex", s)
        self.assertEqual(r.cls("inject-1"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")

    def test_C15_third_repeat_output_tampered(self):
        r = self._iex_log("iex", "inject-3", "RESULT=0x0000000000000008",
                          "RESULT=0x0000000000000099")
        self.assertEqual(r.cls("inject-1"), "SDC")
        self.assertEqual(r.cls("inject-2"), "SDC")
        self.assertEqual(r.cls("inject-3"), "INCONCLUSIVE")
        self.assertEqual(r.classification, "INCONCLUSIVE")
        self.assertEqual(r.stats["sdc_count"], 2)


class PositiveTests(HardeningBase):
    def test_D01_iex_three_independent_sdc(self):
        s = self.copy("iex", tag="D01")
        r = self.reanalyze("iex", s)
        self.assertEqual(r.classification, "SDC")
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "SDC")
            self.assertTrue(r.num(ph)["consistent"])
            self.assertEqual(r.num(ph)["expected_faulty_output"], 8)
            self.assertEqual(r.num(ph)["observed_output"], 8)
            self.assertEqual(r.num(ph)["observed_path"], "fault")
            self.assertEqual(r.num(ph)["evidence_level"], "CORRELATED")
        self.assertEqual(r.stats["full_repeat_validation"], "PASS")
        self.assertEqual(r.stats["sdc_ratio_planned"], "3/3")

    def test_D02_idu_three_independent_sdc(self):
        s = self.copy("idu", tag="D02")
        r = self.reanalyze("idu", s)
        self.assertEqual(r.classification, "SDC")
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "SDC")
            self.assertEqual(r.num(ph)["expected_faulty_output"], 4294967300)
            self.assertEqual(r.num(ph)["observed_output"], 4294967300)
            self.assertTrue(r.num(ph)["missing_evidence"])  # honest gap noted

    def test_D03_mmu_three_independent_sdc(self):
        s = self.copy("mmu", tag="D03")
        r = self.reanalyze("mmu", s)
        self.assertEqual(r.classification, "SDC")
        for ph in ("inject-1", "inject-2", "inject-3"):
            self.assertEqual(r.cls(ph), "SDC")
            n = r.num(ph)
            self.assertEqual(n["expected_faulty_output"], 107)
            self.assertEqual(n["observed_output"], 107)
            self.assertEqual(n["effective_pa"], "0x80012008")
            self.assertEqual(n["value_loaded"], 34)
            self.assertEqual(n["data_value_level"], "INFERRED")

    def test_D04_mmu_masked_clean_retry(self):
        s = self.copy("mmu-masked", tag="D04")
        r = self.reanalyze("mmu-masked", s)
        self.assertEqual(r.classification, "MASKED")
        prop = json.loads((s / "propagation.json").read_text())
        facts = prop["phases"]["inject-1"]["facts"]
        self.assertTrue(facts.get("clean_retry_event_id"))
        self.assertEqual(r.num("inject-1")["observed_path"], "normal")
        self.assertEqual(r.num("inject-1")["observed_output"], 56)

    def test_D05_idu_masked_squash(self):
        s = self.copy("idu-masked", tag="D05")
        r = self.reanalyze("idu-masked", s)
        self.assertEqual(r.classification, "MASKED")
        prop = json.loads((s / "propagation.json").read_text())
        self.assertEqual(prop["phases"]["inject-1"]["facts"]["masked_reason"],
                         "injected_instance_squashed_or_uncommitted")
        self.assertFalse(r.num("inject-1")["verifiable"])

    def test_D06_mmu_detected(self):
        s = self.copy("mmu-detected", tag="D06")
        r = self.reanalyze("mmu-detected", s)
        self.assertEqual(r.classification, "DETECTED")
        self.assertEqual(r.cls("inject-1"), "DETECTED")

    def test_D07_legitimate_relocation(self):
        s = self.copy("iex", tag="D07")
        r = self.reanalyze("iex", s, seal=True)
        self.assertEqual(r.integrity["status"], "PASS")
        self.assertEqual(r.classification, "SDC")
        dst2 = Path(self.tmp.name) / "relocated-iex"
        shutil.copytree(s, dst2)
        r2 = self.reanalyze("iex", dst2)
        self.assertEqual(r2.integrity["status"], "PASS")
        self.assertTrue(r2.integrity.get("relocated"))
        self.assertEqual(r2.classification, "SDC")

    def test_D08_legal_baseline_control_differences(self):
        s = self.copy("iex", tag="D08")
        r = self.reanalyze("iex", s)
        self.assertTrue(r.consistency["consistent"])
        self.assertEqual(r.classification, "SDC")

    def test_D09_historical_offline_analysis(self):
        from telemetry.analyze import analyze_single
        out = Path(self.tmp.name) / "single-out"
        row, out_dir = analyze_single(
            self.sources["iex"] / "inject-1", out)
        self.assertNotEqual(row["verdict"], "SDC")
        self.assertEqual(json.loads((out_dir / "session_verdict.json").read_text())
                         ["classification"], "INCONCLUSIVE")

    def test_D10_terminal_showcase_commands(self):
        import subprocess
        demo = str(DEMO / "demo.py")
        for cmd, needle in (("numeric", "数值传播一致性验证"),
                            ("repeats", "典型 SDC 重复复现结果"),
                            ("verdict", "实验结果判定"),
                            ("consistency", "配置与原始证据一致性核查")):
            p = subprocess.run([sys.executable, demo, "--no-color",
                                cmd, "--case", "idu"],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(needle, p.stdout)
