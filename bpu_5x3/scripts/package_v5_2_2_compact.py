#!/usr/bin/env python3
"""
package_v5_2_2_compact.py — assemble the BPU v5.2.2 final compact delivery package.

Sources (read-only):
  * v5.2.1 authoritative package (03_raw_data, 04_source, carried-over reports/validation)
  * round5_2_2 working dir (updated scripts + v5.2.2 reports + v5.2.2 validation outputs)

Produces:
  /home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_2_2_compact/
  /home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip
  /home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip.sha256

No experiment re-run, no gem5 recompile, no source modification.
"""
import hashlib, shutil, subprocess, zipfile
from pathlib import Path

ROOT = Path("/home/sdc/gem5-fi-BPU")
V521 = ROOT / "deliverables" / "BPU_Final_Execution_Evidence_Package_v5_2_1_compact"
R522 = ROOT / "round5_2_2"
DEST = ROOT / "deliverables" / "BPU_Final_Execution_Evidence_Package_v5_2_2_compact"

# ---- carried-over (unchanged content) reports ----
CARRIED_REPORTS = [
    "BPU_RAS_Correction_Pop_Audit_v5_2_1.md",
    "BPU_RAS_Native_Operation_Inventory.md",
    "BPU_Fetch_Consumption_Audit_v5_2_1.md",
    "BPU_Fetch_Consumption_Audit_Reproduction.md",
]
# ---- new v5.2.2 reports ----
NEW_REPORTS = [
    "BPU_Final_Execution_Summary_v5_2_2.md",
    "BPU_Final_Acceptance_Report_v5_2_2.md",
    "BPU_Reproduction_Guide_v5_2_2.md",
    "BPU_Artifact_Inventory_v5_2_2.md",
    "BPU_RAS_Native_Sidecar_Divergence_Analysis_v5_2_2.md",
    "M004_RAS_Audit_Reproduction_Test_v5_2_2.md",
]

# ---- authoritative validation JSONs carried from v5.2.1 ----
AUTH_V521 = [
    "M004_RAS_All12_Identity_Audit_v5_2_1.json",
    "fetch_consumption_validation_all72.json",
    "correction_pop_validation.json",
    "source_provenance_validation.json",
    "oracle_validation.json",
    "hash_validation.json",
]
# supplementary (non-superseded, model-specific) validation artifacts
SUPP_V521 = [
    "M005_LocalBP_update_all15.json",
    "C05_outer_redirect_validation.json",
    "RNG_audit.json",
]
# ---- new v5.2.2 validation JSONs ----
AUTH_V522 = [
    "M004_RAS_Divergence_AllEvents_v5_2_2.json",
    "M004_RAS_Divergence_Summary_All12_v5_2_2.json",
    "M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.json",
    "final_acceptance_checklist.json",
]

# ---- historical M004 RAS audit files (superseded, moved to historical/) ----
HISTORICAL = {
    "v5_1": ["M004_RAS_All12_Identity_Audit_v5_1.json"],
    "v5_2": [
        "M004_RAS_All12_Identity_Audit_v5_2.json",
        "M004_RAS_Native_Sidecar_All12_v5_2.json",
        "M004_RAS_native_sidecar_consistency.json",
        "M004_RAS_pairing_all12.json",
        "fetch_validation.json",
    ],
    "v5_2_1": [
        "M004_RAS_Divergence_Event_Correlation_v5_2_1.json",
        "M004_RAS_Divergence_Event_Correlation_v5_2_1.csv",
        "M004_RAS_EmptyPop_All12_v5_2_1.json",
        "M004_RAS_EmptyPop_All12_v5_2_1.csv",
    ],
}

SUPERSEDED_REPLACEMENT = {
    "M004_RAS_All12_Identity_Audit_v5_1.json":
        ("M004_RAS_All12_Identity_Audit_v5_2_1.json", "v5.2.1 修正身份审计（补齐字段、统一口径）"),
    "M004_RAS_All12_Identity_Audit_v5_2.json":
        ("M004_RAS_All12_Identity_Audit_v5_2_1.json", "v5.2.1 修正身份审计（补齐字段、统一口径）"),
    "M004_RAS_Native_Sidecar_All12_v5_2.json":
        ("M004_RAS_Divergence_Summary_All12_v5_2_2.json", "v5.2.1 起由逐事件 divergence 审计替代"),
    "M004_RAS_native_sidecar_consistency.json":
        ("M004_RAS_Divergence_Summary_All12_v5_2_2.json", "早期一致性快照，被逐事件审计替代"),
    "M004_RAS_pairing_all12.json":
        ("M004_RAS_All12_Identity_Audit_v5_2_1.json", "早期配对快照，被身份审计替代"),
    "fetch_validation.json":
        ("fetch_consumption_validation_all72.json", "早期 fetch 校验，被 72 全量严格因果链审计替代"),
    "M004_RAS_Divergence_Event_Correlation_v5_2_1.json":
        ("M004_RAS_Divergence_AllEvents_v5_2_2.json", "v5.2.2 输出逐事件全部字段，替代仅汇总的 v5.2.1"),
    "M004_RAS_Divergence_Event_Correlation_v5_2_1.csv":
        ("M004_RAS_Divergence_AllEvents_v5_2_2.csv", "v5.2.2 输出逐事件全部字段，替代仅汇总的 v5.2.1"),
    "M004_RAS_EmptyPop_All12_v5_2_1.json":
        ("M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.json", "v5.2.2 统一 empty-pop 关联口径"),
    "M004_RAS_EmptyPop_All12_v5_2_1.csv":
        ("M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.csv", "v5.2.2 统一 empty-pop 关联口径"),
}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy2(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def main():
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True)

    # ---- 01_reports ----
    for f in NEW_REPORTS:
        copy2(R522 / "reports" / f, DEST / "01_reports" / f)
    for f in CARRIED_REPORTS:
        copy2(V521 / "01_reports" / f, DEST / "01_reports" / f)

    # ---- 02_matrix ----
    for f in ["75_fault_matrix.csv", "25_control_matrix.csv", "25_count_matrix.csv",
              "matrix.json", "M004_RAS_All12_Identity_Audit_v5_2_1.csv",
              "fetch_consumption_validation_all72.csv"]:
        copy2(V521 / "02_matrix" / f, DEST / "02_matrix" / f)
    for f in ["M004_RAS_Divergence_AllEvents_v5_2_2.csv",
              "M004_RAS_Divergence_Summary_All12_v5_2_2.csv",
              "M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.csv"]:
        copy2(R522 / "validation" / f, DEST / "02_matrix" / f)

    # ---- 03_raw_data (full copy, no trace removed) ----
    for d in ["faults", "controls", "count_only", "blocked"]:
        shutil.copytree(V521 / "03_raw_data" / d, DEST / "03_raw_data" / d)

    # ---- 04_source ----
    for d in ["upstream", "modified", "patches", "workloads", "elf", "disasm"]:
        shutil.copytree(V521 / "04_source" / d, DEST / "04_source" / d)
    copy2(V521 / "04_source" / "build_manifest.json", DEST / "04_source" / "build_manifest.json")
    shutil.copytree(V521 / "04_source" / "scripts", DEST / "04_source" / "scripts")
    # overwrite the two RAS audit scripts with the fixed v5.2.2 versions
    copy2(R522 / "scripts" / "validate_ras_divergence.py",
          DEST / "04_source" / "scripts" / "validate_ras_divergence.py")
    copy2(R522 / "scripts" / "rebuild_m004_ras_audit.py",
          DEST / "04_source" / "scripts" / "rebuild_m004_ras_audit.py")
    # remove stale __pycache__ if any
    pkg = DEST / "04_source" / "scripts" / "__pycache__"
    if pkg.exists():
        shutil.rmtree(pkg)
    # package script itself (reproducibility)
    copy2(Path(__file__), DEST / "04_source" / "scripts" / "package_v5_2_2_compact.py")

    # ---- 05_validation (authoritative) ----
    for f in AUTH_V521 + SUPP_V521:
        copy2(V521 / "05_validation" / f, DEST / "05_validation" / f)
    for f in AUTH_V522:
        copy2(R522 / "validation" / f, DEST / "05_validation" / f)
    # authoritative CSVs also live under 02_matrix; no duplicate here.

    # ---- 05_validation/historical (superseded, original content unmodified) ----
    for ver, files in HISTORICAL.items():
        for f in files:
            copy2(V521 / "05_validation" / f, DEST / "05_validation" / "historical" / ver / f)

    # ---- provenance + SUPERSEDED index ----
    copy2(R522 / "reports" / "BPU_Historical_Provenance_v5_2_2.md",
          DEST / "BPU_Historical_Provenance_v5_2_2.md")

    idx_lines = [
        "# SUPERSEDED 索引 (v5.2.2)",
        "",
        "本目录归档历史版本 M004 RAS 审计文件，全部为 **SUPERSEDED**（已被 v5.2.2 权威文件替代）。",
        "历史原始文件内容未修改。",
        "",
        "| 文件 | 原版本 | 原始 SHA256 | 替代权威文件 | 替代原因 |",
        "|---|---|---|---|---|",
    ]
    for ver, files in HISTORICAL.items():
        for f in files:
            src = V521 / "05_validation" / f
            h = sha256_file(src)
            repl, reason = SUPERSEDED_REPLACEMENT[f]
            idx_lines.append(f"| historical/{ver}/{f} | {ver} | `{h}` | {repl} | {reason} |")
    idx_lines.append("")
    idx_lines.append("## 权威文件（05_validation/ 根目录，非历史）")
    idx_lines.append("")
    for f in AUTH_V521 + AUTH_V522:
        idx_lines.append(f"- {f}")
    (DEST / "05_validation" / "historical" / "SUPERSEDED_INDEX.md").write_text(
        "\n".join(idx_lines) + "\n")

    # ---- SHA256SUMS.txt (every file inside the package, sorted by relative path;
    #      SHA256SUMS.txt itself is not self-referenced) ----
    rel_paths = sorted(
        str(p.relative_to(DEST)) for p in DEST.rglob("*") if p.is_file())
    sums = []
    for rel in rel_paths:
        sums.append(f"{sha256_file(DEST / rel)}  {rel}")
    (DEST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n")

    # ---- ZIP (all package files + SHA256SUMS.txt) ----
    zip_path = ROOT / "deliverables" / "BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in rel_paths:
            z.write(DEST / rel, f"{DEST.name}/{rel}")
        z.write(DEST / "SHA256SUMS.txt", f"{DEST.name}/SHA256SUMS.txt")

    # ---- external .sha256 (self hash, NOT inside the ZIP) ----
    zhash = sha256_file(zip_path)
    sha_path = ROOT / "deliverables" / "BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip.sha256"
    sha_path.write_text(f"{zhash}  BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip\n")

    nfiles = len(rel_paths)
    print(f"package assembled: {nfiles} files")
    print(f"ZIP: {zip_path}")
    print(f"ZIP SHA256: {zhash}")
    print(f"SHA256SUMS entries: {nfiles}")


if __name__ == "__main__":
    main()