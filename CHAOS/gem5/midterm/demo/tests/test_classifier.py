"""Unit tests for the SDC classifier and catalog (no gem5 required)."""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))

from catalog import catalog, units, export_csv, get_model, get_unit  # noqa
from classifier.verdict import classify  # noqa
from cases import CASES, host_reference, fault_prediction  # noqa


def make_snap(unit="IEX", model="M001", inject_count=1, activation=True,
              normal_exit=True, alarm=None, anomalies=None, value=8,
              exit_cause="exiting with last active thread context",
              issues=None, rows=None):
    if rows is None:
        rows = [{"_line": 1}]
    return dict(
        unit=unit, model=model, platform="se", inject=inject_count > 0,
        rows=rows, issues=issues or [], inject_count=inject_count,
        activation=activation, anomalies=anomalies or [],
        output=dict(stdout_value=value,
                    stdout_hex=(hex(value) if isinstance(value, int)
                                else None),
                    normal_exit=normal_exit, exit_cause=exit_cause,
                    exit_code=0 if normal_exit else None, alarm=alarm,
                    terminal=None, source="stdout RESULT="),
        stats={}, trace_path="events.jsonl", run_dir="/tmp/x",
        selection={}, log_path="log")


def make_chain(propagated=True, to_arch=True, to_output=True, masked=False,
               activated=True, reason=None):
    return {"steps": [], "facts": {"injected": True},
            "propagation": dict(injected=True, activated=activated,
                                propagated=propagated, to_arch=to_arch,
                                to_output=to_output, masked=masked,
                                masked_reason=reason)}


def make_comp(ref=0x100000008, base=0x100000008, ctrl=0x100000008, inj=8,
              differs=True, checks=None):
    ch = {
        "baseline_matches_reference": True,
        "control_matches_reference": True,
        "baseline_control_consistent": True,
        "control_no_injection": True,
        "baseline_no_injection": True,
        "inject_result_differs": [differs],
        "all_inject_normal_exit": True,
        "all_inject_no_alarm": True,
        "all_inject_simulator_clean": True,
        "all_inject_single_shot": True,
        "config_consistent": True,
        "control_evidence_complete": True,
        "inject_evidence_complete": True,
        "baseline_evidence_complete": True,
    }
    if checks:
        ch.update(checks)
    return {"reference": {"value": ref}, "baseline": {"value": base},
            "control": {"value": ctrl},
            "inject": [{"phase": "inject-1", "value": inj, "alarm": None}],
            "checks": ch, "output_changed": differs,
            "delta": {"baseline_to_inject": [inj - base]}}


class ClassifierTests(unittest.TestCase):
    def run_case(self, inj=None, base=None, ctrl=None, chain=None,
                 comp=None, phases=None):
        snaps = {"inject-1": inj or make_snap()}
        if base is not False:
            snaps["baseline"] = base or make_snap(value=0x100000008)
        if ctrl is not False:
            snaps["control"] = ctrl or make_snap(value=0x100000008,
                                                 inject_count=0)
        chains = {"inject-1": chain or make_chain()}
        comparison = comp or make_comp()
        phases = phases or ["inject-1"]
        return classify({"id": "t"}, snaps, chains, comparison, phases)

    def assertKind(self, verdict, kind):
        self.assertEqual(verdict["classification"], kind,
                         verdict.get("reasons"))

    def test_sdc_baseline(self):
        self.assertKind(self.run_case(), "SDC")

    def test_not_injected_zero(self):
        self.assertKind(self.run_case(inj=make_snap(inject_count=0)),
                        "NOT_INJECTED")

    def test_not_injected_not_activated(self):
        self.assertKind(self.run_case(chain=make_chain(activated=False)),
                        "NOT_INJECTED")

    def test_duplicate_injection(self):
        self.assertKind(self.run_case(inj=make_snap(inject_count=2)),
                        "INCONCLUSIVE")

    def test_simulator_panic(self):
        v = self.run_case(inj=make_snap(anomalies=["panic: crash"]))
        self.assertKind(v, "SIMULATOR_ERROR")

    def test_detected_alarm(self):
        v = self.run_case(inj=make_snap(alarm="m5_fail:34",
                                        normal_exit=False))
        self.assertKind(v, "DETECTED")

    def test_crash(self):
        v = self.run_case(inj=make_snap(normal_exit=False, exit_cause=None))
        self.assertKind(v, "CRASH")

    def test_hang(self):
        v = self.run_case(inj=make_snap(
            normal_exit=False, exit_cause="simulate() limit reached"))
        self.assertKind(v, "HANG")

    def test_missing_baseline(self):
        v = self.run_case(base=False)
        self.assertKind(v, "INCONCLUSIVE")

    def test_missing_control(self):
        v = self.run_case(ctrl=False)
        self.assertKind(v, "INCONCLUSIVE")

    def test_baseline_control_mismatch(self):
        comp = make_comp(checks={"baseline_control_consistent": False})
        self.assertKind(self.run_case(comp=comp), "INCONCLUSIVE")

    def test_control_injected(self):
        comp = make_comp(checks={"control_no_injection": False})
        self.assertKind(self.run_case(comp=comp), "INCONCLUSIVE")

    def test_config_mismatch(self):
        comp = make_comp(checks={"config_consistent": False})
        self.assertKind(self.run_case(comp=comp), "INCONCLUSIVE")

    def test_missing_control_trace(self):
        comp = make_comp(checks={"control_evidence_complete": False})
        self.assertKind(self.run_case(comp=comp), "INCONCLUSIVE")

    def test_missing_output(self):
        v = self.run_case(inj=make_snap(value=None))
        self.assertKind(v, "INCONCLUSIVE")

    def test_conflict_masked_evidence_vs_changed_output(self):
        chain = make_chain(propagated=False, to_arch=False, masked=True,
                           reason="clean_retry")
        self.assertKind(self.run_case(chain=chain), "INCONCLUSIVE")

    def test_output_differs_without_propagation(self):
        chain = make_chain(propagated=False, to_arch=False)
        self.assertKind(self.run_case(chain=chain), "INCONCLUSIVE")

    def test_masked_retry(self):
        comp = make_comp(inj=0x100000008, differs=False)
        chain = make_chain(propagated=False, to_arch=False, masked=True,
                           reason="clean_retry_overwrote_fault_result")
        v = self.run_case(inj=make_snap(value=0x100000008), comp=comp,
                          chain=chain)
        self.assertKind(v, "MASKED")

    def test_masked_squash(self):
        comp = make_comp(inj=0x100000008, differs=False)
        chain = make_chain(propagated=False, to_arch=False, masked=True,
                           reason="injected_instance_squashed_or_uncommitted")
        v = self.run_case(inj=make_snap(value=0x100000008), comp=comp,
                          chain=chain)
        self.assertKind(v, "MASKED")

    def test_masked_overwritten_to_arch(self):
        comp = make_comp(inj=0x100000008, differs=False)
        chain = make_chain(propagated=True, to_arch=True, masked=False)
        v = self.run_case(inj=make_snap(value=0x100000008), comp=comp,
                          chain=chain)
        self.assertKind(v, "MASKED")

    def test_inconsistent_repeats(self):
        comp = make_comp(checks={"inject_result_differs": [True, False]})
        self.assertKind(self.run_case(comp=comp), "INCONCLUSIVE")


class CatalogTests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(units()), 13)
        models = catalog()
        self.assertEqual(len(models), 80)
        keys = [(m["unit"], m["model_id"]) for m in models]
        self.assertEqual(len(set(keys)), 80)
        counts = {}
        for m in models:
            counts[m["unit"]] = counts.get(m["unit"], 0) + 1
        self.assertEqual(
            counts, {"BPU": 5, "Cache": 6, "Dispatch": 3, "FPU": 12,
                     "IDU": 5, "IEX": 7, "IFU": 4, "ISU": 4, "RF_WB": 5,
                     "RNU": 4, "ROB": 5, "lsu": 12, "mmu-final": 8})

    def test_required_fields(self):
        required = ("unit", "unit_name", "model_id", "model_name", "name_cn",
                    "semantics", "fault_type", "fault_location",
                    "microarch_structure", "injection_params",
                    "activation_condition", "timing", "expected_first_error",
                    "expected_propagation", "expected_impact",
                    "telemetry_fields", "injection_evidence",
                    "propagation_evidence", "source_path", "config_method",
                    "implemented", "verified_injection",
                    "verified_propagation", "sdc_reproduced",
                    "verification_status")
        for m in catalog():
            for k in required:
                self.assertIn(k, m)
                self.assertNotEqual(m[k], None)

    def test_verified_flags_honest(self):
        verified = [m for m in catalog() if m["verified_injection"]]
        self.assertEqual(len(verified), 13)
        self.assertEqual(get_model("IDU", "M002")["verified_injection"], False)

    def test_csv_export(self):
        with tempfile.TemporaryDirectory() as d:
            cpath, vpath = export_csv(Path(d) / "c.csv", Path(d) / "v.csv")
            self.assertEqual(len(cpath.read_text().splitlines()), 81)
            self.assertEqual(len(vpath.read_text().splitlines()), 81)

    def test_host_reference(self):
        self.assertEqual(host_reference("iex"), 0x100000008)
        self.assertEqual(host_reference("idu"), 0x100000008)
        self.assertEqual(host_reference("mmu"), 56)
        self.assertEqual(fault_prediction("iex"), 0x8)
        self.assertEqual(fault_prediction("idu"), 0x100000004)
        self.assertEqual(fault_prediction("mmu"), 107)

    def test_cases_consistent(self):
        self.assertEqual(set(CASES),
                         {"iex", "idu", "mmu", "idu-masked", "mmu-masked",
                          "mmu-detected"})
        for cid in ("iex", "idu", "mmu"):
            self.assertEqual(CASES[cid]["repeats"], 3)


if __name__ == "__main__":
    unittest.main()
