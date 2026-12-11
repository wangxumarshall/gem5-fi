# idu_m005_fs.py — IDU-M005 FullSystem config (FALSE_UNKNOWN64_NOP).
#
# Reuses configs/example/arm/baremetal.py's create() (VExpress_GEM5_V1 +
# ArmO3CPU) and mounts CHAOSIDUFI (M005) onto the O3 CPU. The M005 workload
# boots at EL3, drops to EL1h, installs VBAR_EL1 + a sync handler; the fault
# replaces the target legal NOP with Unknown64 -> UndefinedInstruction ->
# precise sync trap -> handler records ESR/ELR and ERETs. The Guest Oracle
# (handler_count/cont_count/esr/elr) is printed over UART0 and captured to
# the simulator stdout via `system.terminal.outfile = "stdoutput"`.
#
# USAGE:
#   gem5.opt --outdir=<dir> configs/example/arm/idu_m005_fs.py \
#       --kernel=<idu_false_unknown_C0X> --cpu o3 --mem-size 512MB \
#       --target_pc 0x800017e0 [--count_only] [--events_to_skip=K] \
#       [--exit-on-uart-eot] [--maxinsts=NNN]

import argparse

import m5
from m5.objects import *
from m5.util import addToPath

m5.util.addToPath("../..")

import devices
import workloads
from common import MemConfig, ObjectList

import baremetal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kernel", default=None, help="bare-metal binary")
    parser.add_argument("--workload", default="ArmBaremetal")
    parser.add_argument("--disk-image", default=None)
    parser.add_argument("--readfile", default="")
    parser.add_argument("--cpu", default="o3",
                        choices=list(baremetal.cpu_types.keys()))
    parser.add_argument("--cpu-freq", default="4GHz")
    parser.add_argument("--num-cores", type=int, default=1)
    parser.add_argument("--machine-type", default="VExpress_GEM5_V1")
    parser.add_argument("--mem-type", default="DDR3_1600_8x8")
    parser.add_argument("--mem-channels", type=int, default=1)
    parser.add_argument("--mem-ranks", type=int, default=None)
    parser.add_argument("--mem-size", default="512MB")
    parser.add_argument("--checkpoint", action="store_true")
    parser.add_argument("--restore", default=None)
    parser.add_argument("--tarmac-gen", action="store_true")
    parser.add_argument("--tarmac-dest", default="stdoutput")
    parser.add_argument("--with-pmu", action="store_true")
    parser.add_argument("--semi-enable", action="store_true")
    parser.add_argument("--semi-stdin", default="stdin")
    parser.add_argument("--semi-stdout", default="stdout")
    parser.add_argument("--semi-stderr", default="stderr")
    parser.add_argument("--semi-path", default="")
    parser.add_argument("--exit-on-uart-eot", action="store_true")
    parser.add_argument("--dtb-gen", action="store_true")
    # ---- IDU-M005 args ----
    parser.add_argument("--model", default="M005")
    parser.add_argument("--sample-run-id", default="")
    parser.add_argument("--context", default="")
    parser.add_argument("--timing", default="")
    parser.add_argument("--target_pc", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--target_ordinal", type=lambda x: int(x, 0), default=0,
                        help="1-based eligible ordinal; 0 = count-only")
    parser.add_argument("--mutation", action="store_true")
    parser.add_argument("--events_to_skip", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--trace_file", default="", help="JSONL trace path")
    parser.add_argument("--maxinsts", type=int, default=0)
    args = parser.parse_args()

    root = Root(full_system=True)
    root.system = baremetal.create(args)
    system = root.system

    # Redirect the UART terminal dump to the simulator's "stdout" output
    # stream (outdir/stdout) so the Guest's ASCII Oracle block
    # (IDU_M005_RESULT ... IDU_M005_END) is captured as raw evidence.
    system.terminal.outfile = "stdoutput"

    cpu = system.cpu_cluster[0].cpus[0]
    if args.maxinsts:
        cpu.max_insts_any_thread = args.maxinsts

    system.chaos_idu_fi = CHAOSIDUFI(
        cpu=cpu,
        mutationEnabled=bool(args.mutation),
        model=args.model,
        sampleRunID=args.sample_run_id,
        contextID=args.context,
        timingID=args.timing,
        targetOrdinal=args.target_ordinal,
        targetPC=args.target_pc,
        traceFile=args.trace_file,
    )

    m5.instantiate()

    while True:
        event = m5.simulate()
        cause = event.getCause()
        code = event.getCode()
        print(f"IDU_EXIT_CAUSE={cause}")
        print(f"IDU_EXIT_CODE={code}")
        break


if __name__ == "__m5_main__":
    main()