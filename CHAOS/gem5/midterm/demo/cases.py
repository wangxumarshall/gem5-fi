"""Demo case definitions: representative SDC, Masked and Detected cases.

Every case uses one fixed workload / input / configuration triple.  The
expected value is computed by an independent host reference implementation
(never read back from the simulation).
"""
MASK64 = (1 << 64) - 1

CASES = {
    "iex": dict(
        id="iex", title="IEX-M001 整数加法进位故障 → SDC",
        unit="IEX", model="M001", workload="iex_demo.S",
        workload_key="iex_demo", platform="se",
        target_label="target_add", target_role="pc",
        ordinal=1, params={}, expected_kind="SDC", repeats=3,
        reference_desc="宿主机独立参考：((0xffffffff + 2) & 0xffffffffffffffff) + 7",
        notes="IEX-M001 在 64 位 ADD 低 32 位进位时将结果高位减 1；"
              "结果经下游 add 与 write(2) 输出。",
    ),
    "idu": dict(
        id="idu", title="IDU-M001 ADD 误译码为 SUB → SDC",
        unit="IDU", model="M001", workload="idu_demo.S",
        workload_key="idu_demo", platform="se",
        target_label="landing", target_role="pc",
        ordinal=None, params={}, expected_kind="SDC", repeats=3,
        reference_desc="宿主机独立参考：((0xffffffff + 2) & 0xffffffffffffffff) + 7",
        notes="IDU-M001 将目标 ADD 译码为 SUB；错误值经 store/load 与下游 "
              "add 传播到最终输出。ordinal 由对照组轨迹自动校准。",
    ),
    "mmu": dict(
        id="mmu", title="MMU-M08 地址翻译 PA 错误 → SDC",
        unit="mmu-final", model="M08", workload="mmu_demo.S",
        workload_key="mmu_demo", platform="baremetal",
        target_label="words", target_role="va",
        ordinal=None, params={"mmuTargetMode": "Read",
                              "mmuM08PaXorMask": 8},
        expected_kind="SDC", repeats=3,
        reference_desc="宿主机独立参考：读取数据 17 → 17 * 3 + 5 = 56",
        notes="MMU-M08 将目标 VA 的物理地址 XOR 8；载荷由独立正常读工作负载"
              "计算并经 PL011 终端输出 16 位十六进制结果。ordinal 由对照组"
              "读取实际消耗的翻译结果自动校准。",
    ),
    "idu-masked": dict(
        id="idu-masked", title="IDU-M001 目标实例被 squash → Masked",
        unit="IDU", model="M001", workload="probe.S",
        workload_key="probe", platform="se",
        target_label="landing", target_role="pc",
        ordinal=1, params={}, expected_kind="MASKED", repeats=1,
        reference_desc="原 probe.S 工作负载，无独立数值输出；比对正常结束与"
                       "后续实例提交值",
        notes="保留原 probe.S（16 次循环）；同一故障模型在 ordinal=1 时"
              "注入实例未提交（squash），后续实例正常提交。",
    ),
    "mmu-masked": dict(
        id="mmu-masked", title="MMU-M08 首次翻译错误被重试覆盖 → Masked",
        unit="mmu-final", model="M08", workload="mmu_demo.S",
        workload_key="mmu_demo", platform="baremetal",
        target_label="words", target_role="va",
        ordinal=1, params={"mmuTargetMode": "Read",
                           "mmuM08PaXorMask": 8},
        expected_kind="MASKED", repeats=1,
        reference_desc="宿主机独立参考：读取数据 17 → 17 * 3 + 5 = 56",
        notes="同一故障模型、同一负载；ordinal=1 时首个翻译结果被 clean "
              "retry 覆盖，最终输出仍为 56。",
    ),
    "mmu-detected": dict(
        id="mmu-detected", title="MMU-M08 错误被程序主动检测 → Detected",
        unit="mmu-final", model="M08", workload="mmu.S",
        workload_key="mmu_orig", platform="baremetal",
        target_label="words", target_role="va",
        ordinal=None, params={"mmuTargetMode": "Read",
                              "mmuM08PaXorMask": 8},
        expected_kind="DETECTED", repeats=1,
        reference_desc="原 mmu.S：读到 17 时 m5_exit 0；读到 34 时 m5_fail 34",
        notes="保留原 mmu.S 的主动结果检查逻辑，未做任何修改。",
    ),
}

ORDER = ["iex", "idu", "mmu", "idu-masked", "mmu-masked", "mmu-detected"]


def host_reference(case_id):
    """Independent host-side reference result (no simulation input)."""
    if case_id in ("iex", "idu"):
        a, b, c = 0xFFFFFFFF, 2, 7
        return ((a + b) & MASK64) + c
    if case_id in ("mmu", "mmu-masked"):
        word, mul, add = 17, 3, 5
        return word * mul + add
    return None


def expected_value(case_id):
    return host_reference(case_id)


def fault_prediction(case_id):
    """Expected value if the fault model fires (for the presenter's notes)."""
    if case_id == "iex":
        a, b, c = 0xFFFFFFFF, 2, 7
        normal = ((a + b) & MASK64)
        faulty = (normal - 0x100000000) & MASK64
        return (faulty + c) & MASK64
    if case_id == "idu":
        a, b, c = 0xFFFFFFFF, 2, 7
        faulty = ((a - b) & MASK64)
        return (faulty + c) & MASK64
    if case_id in ("mmu", "mmu-masked"):
        return 34 * 3 + 5
    return None
