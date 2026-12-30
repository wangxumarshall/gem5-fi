"""Mutation-based negative tests on derived copies of real demo sessions."""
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

import paths  # noqa
from cases import CASES, host_reference  # noqa
from runner import latest_session  # noqa
from telemetry.analyze import analyze_session  # noqa


def edit_jsonl(path, fn):
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    out = []
    for r in rows:
        r2 = fn(dict(r))
        if r2 is not None:
            out.append(r2)
    path.write_text("\n".join(json.dumps(r) for r in out) + "\n")


def rewrite_gz(path, fn):
    with gzip.open(path, "rt") as fh:
        lines = fh.readlines()
    out = [fn(l) for l in lines]
    with gzip.open(path, "wt") as fh:
        fh.writelines([l for l in out if l is not None])


def drop_manifest(dst):
    mp = Path(dst) / "evidence_manifest.json"
    if mp.exists():
        mp.unlink()


def reanalyze(cid, session):
    session = Path(session)
    case = dict(CASES[cid])
    case["expected_value"] = host_reference(cid)
    inj_dirs = sorted([d for d in session.iterdir()
                       if d.is_dir() and d.name.startswith("inject-")])
    dirs = {"baseline": session / "baseline",
            "control": session / "control", "inject": inj_dirs}
    logs = {}
    for ph in ("baseline", "control"):
        logs[ph] = str(session / "logs" / (ph + ".log"))
    for d in inj_dirs:
        logs[d.name] = str(session / "logs" / (d.name + ".log"))
    run_meta = {"run_id": cid, "git_commit": "test", "gem5_sha256": "test",
                "workload_sha256": "test", "commands": [], "params": {},
                "seed": "det", "started": "", "finished": "",
                "duration_seconds": 0, "logs": logs}
    analyze_session(case, session, dirs, run_meta)
    return json.loads((session / "verdict.json").read_text())


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.sources = {}
        for cid in CASES:
            p = latest_session(cid)
            if p is None:
                raise unittest.SkipTest("no demo sessions (run run-all)")
            cls.sources[cid] = p

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy(self, cid):
        dst = Path(self.tmp.name) / (cid + "-" + self._testMethodName)
        shutil.copytree(self.sources[cid], dst)
        drop_manifest(dst)
        return dst

    def classify(self, cid, session):
        return reanalyze(cid, session)["classification"]

    def classify_run(self, cid, session, phase="inject-1"):
        v = reanalyze(cid, session)
        for r in v.get("per_run", []):
            if r.get("phase") == phase:
                return r["classification"]
        return v["classification"]

    def test_repeat3_sdc(self):
        for cid in ("iex", "idu", "mmu"):
            s = self.sources[cid]
            inj = sorted(d for d in s.iterdir()
                         if d.is_dir() and d.name.startswith("inject-"))
            self.assertEqual(len(inj), 3, cid)
            v = json.loads((s / "verdict.json").read_text())
            self.assertEqual(v["classification"], "SDC", cid)
            vals = json.loads((s / "comparison.json").read_text())["inject"]
            self.assertEqual(len(vals), 3)
            self.assertTrue(all(x["value"] == vals[0]["value"] for x in vals))

    def test_masked_and_detected_sessions(self):
        for cid, want in (("idu-masked", "MASKED"),
                          ("mmu-masked", "MASKED"),
                          ("mmu-detected", "DETECTED")):
            v = json.loads((self.sources[cid] / "verdict.json").read_text())
            self.assertEqual(v["classification"], want, cid)

    def test_mmu_masked_has_clean_retry(self):
        s = self.sources["mmu-masked"]
        prop = json.loads((s / "propagation.json").read_text())
        facts = prop["phases"]["inject-1"]["facts"]
        self.assertTrue(facts.get("clean_retry_event_id"))
        self.assertEqual(facts.get("masked_reason"),
                         "clean_retry_overwrote_fault_result")

    def test_idu_masked_has_squash(self):
        s = self.sources["idu-masked"]
        prop = json.loads((s / "propagation.json").read_text())
        facts = prop["phases"]["inject-1"]["facts"]
        self.assertEqual(facts.get("masked_reason"),
                         "injected_instance_squashed_or_uncommitted")

    def test_missing_injection_event(self):
        s = self.copy("iex")
        edit_jsonl(s / "inject-1/events.jsonl",
                   lambda r: None if r.get("event") == "inject" else r)
        self.assertEqual(self.classify_run("iex", s), "NOT_INJECTED")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_duplicate_injection_event(self):
        s = self.copy("iex")
        p = s / "inject-1/events.jsonl"
        lines = p.read_text().splitlines()
        inj = [l for l in lines if '"event": "inject"' in l or
               '"event":"inject"' in l][0]
        lines.append(inj)
        p.write_text("\n".join(lines) + "\n")
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_missing_consumer_commit(self):
        s = self.copy("idu")
        edit_jsonl(s / "inject-1/events.jsonl",
                   lambda r: None if r.get("type") == "consumer_retire"
                   else r)
        self.assertEqual(self.classify("idu", s), "INCONCLUSIVE")

    def test_consumer_wrong_value(self):
        s = self.copy("idu")

        def mut(r):
            if r.get("type") == "consumer_retire":
                r["src1_value"] = 12345
            return r
        edit_jsonl(s / "inject-1/events.jsonl", mut)
        self.assertEqual(self.classify("idu", s), "INCONCLUSIVE")

    def test_mmu_missing_memory_response(self):
        s = self.copy("mmu")
        rewrite_gz(s / "inject-1/prop_evt.txt.gz",
                   lambda l: None if ("kind=memory_response" in l and
                                      "result_consumed=1" in l) else l)
        self.assertEqual(self.classify("mmu", s), "INCONCLUSIVE")

    def test_mmu_txn_id_mismatch(self):
        s = self.copy("mmu")

        def mut(l):
            if "kind=memory_response" in l and "result_consumed=1" in l:
                return re.sub(r"request_id=\S+", "request_id=999", l, 1)
            return l
        rewrite_gz(s / "inject-1/prop_evt.txt.gz", mut)
        self.assertEqual(self.classify("mmu", s), "INCONCLUSIVE")

    def test_mmu_missing_control_trace(self):
        s = self.copy("mmu")
        (s / "control/prop_evt.txt.gz").unlink()
        self.assertEqual(self.classify("mmu", s), "INCONCLUSIVE")

    def test_missing_control_trace_iex(self):
        s = self.copy("iex")
        (s / "control/events.jsonl").unlink()
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_missing_control_dir(self):
        s = self.copy("iex")
        shutil.rmtree(s / "control")
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_baseline_control_mismatch(self):
        s = self.copy("iex")
        p = s / "logs/control.log"
        txt = p.read_text()
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}",
                            "RESULT=0x0000000000000009", txt))
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_missing_final_output(self):
        s = self.copy("iex")
        p = s / "logs/inject-1.log"
        p.write_text(re.sub(r"RESULT=0x[0-9a-fA-F]{16}\n", "", p.read_text()))
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_output_differs_but_alarm(self):
        s = self.copy("iex")
        p = s / "logs/inject-1.log"
        txt = p.read_text()
        txt = re.sub(r"MIDTERM_EXIT .*", "MIDTERM_EXIT m5_fail instruction "
                     "encountered 34", txt)
        txt += "m5_fail instruction encountered 34\n"
        p.write_text(txt)
        self.assertEqual(self.classify_run("iex", s), "DETECTED")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_output_differs_but_simulator_crash(self):
        s = self.copy("iex")
        p = s / "logs/inject-1.log"
        p.write_text(p.read_text() + "panic: simulated crash\n")
        self.assertEqual(self.classify_run("iex", s), "SIMULATOR_ERROR")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_output_differs_but_abnormal_exit(self):
        s = self.copy("iex")
        p = s / "logs/inject-1.log"
        p.write_text(re.sub(r"MIDTERM_EXIT .*\n", "", p.read_text()))
        self.assertEqual(self.classify_run("iex", s), "CRASH")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_truncated_log(self):
        s = self.copy("iex")
        p = s / "logs/inject-1.log"
        p.write_text("\n".join(p.read_text().splitlines()[:3]) + "\n")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_cross_run_mixing(self):
        s = self.copy("idu")
        shutil.copyfile(self.sources["iex"] / "inject-1/events.jsonl",
                        s / "inject-1/events.jsonl")
        self.assertIn(self.classify_run("idu", s),
                      ("NOT_INJECTED", "INCONCLUSIVE"))
        self.assertNotEqual(self.classify("idu", s), "SDC")

    def test_config_mismatch(self):
        s = self.copy("iex")
        p = s / "inject-1/selection.json"
        sel = json.loads(p.read_text())
        sel["model"] = "M002"
        p.write_text(json.dumps(sel, indent=2) + "\n")
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")

    def test_summary_only_no_raw_evidence(self):
        s = self.copy("iex")
        (s / "inject-1/events.jsonl").unlink()
        self.assertEqual(self.classify_run("iex", s), "NOT_INJECTED")
        self.assertNotEqual(self.classify("iex", s), "SDC")

    def test_baseline_from_other_run(self):
        s = self.copy("iex")
        shutil.copyfile(self.sources["mmu"] / "logs/baseline.log",
                        s / "logs/baseline.log")
        self.assertEqual(self.classify("iex", s), "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()


def TI_per_run(v, phase="inject-1"):
    for r in v.get("per_run", []):
        if r.get("phase") == phase:
            return r["classification"]
    return v["classification"]


class ExtraNegativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.sources = {cid: latest_session(cid) for cid in CASES}
        if any(v is None for v in cls.sources.values()):
            raise unittest.SkipTest("no demo sessions")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_idu_missing_rename_target(self):
        dst = Path(self.tmp.name) / "idu-rename"
        shutil.copytree(self.sources["idu"], dst)
        drop_manifest(dst)
        edit_jsonl(dst / "inject-1/events.jsonl",
                   lambda r: None if r.get("type") == "rename_target" else r)
        self.assertEqual(TI_per_run(reanalyze("idu", dst)), "INCONCLUSIVE")

    def test_mmu_missing_activation(self):
        dst = Path(self.tmp.name) / "mmu-act"
        shutil.copytree(self.sources["mmu"], dst)
        drop_manifest(dst)
        rewrite_gz(dst / "inject-1/prop_evt.txt.gz",
                   lambda l: None if "kind=mmu_fault_activate" in l else l)
        self.assertEqual(TI_per_run(reanalyze("mmu", dst)), "NOT_INJECTED")

    def test_mmu_missing_corrupted_translation(self):
        dst = Path(self.tmp.name) / "mmu-tr"
        shutil.copytree(self.sources["mmu"], dst)
        drop_manifest(dst)
        rewrite_gz(dst / "inject-1/prop_evt.txt.gz",
                   lambda l: None if ("kind=translation_result" in l and
                                      "result_corrupted=1" in l) else l)
        self.assertEqual(TI_per_run(reanalyze("mmu", dst)), "INCONCLUSIVE")
