#!/usr/bin/env python3
"""Two-core ARM O3 Classic SE platform (SnoopFilter disabled) for the M004 write-buffer pilot.

Each core has a private L1I/L1D/L2; the two private L2s share one SystemXBar
(CoherentXBar + SnoopFilter).  This is the minimal topology in which a peer
coherence request can be snooped into another core's private L2, i.e. the
only place a pending WritebackDirty could be legally cancelled.
"""
import argparse
import m5
from m5.objects import *


def build(binary):
    system = System()
    system.clk_domain = SrcClockDomain(clock="2GHz",
                                       voltage_domain=VoltageDomain())
    system.mem_mode = "timing"
    system.mem_ranges = [AddrRange("512MB")]

    system.membus = SystemXBar()
    system.membus.snoop_filter = NULL
    system.l2buses = [L2XBar(), L2XBar()]
    for _b in system.l2buses:
        _b.snoop_filter = NULL

    cpus = []
    for i in range(2):
        cpu = ArmO3CPU()
        cpu.createInterruptController()
        cpu.icache = Cache(size="32KiB", assoc=8, tag_latency=1,
                           data_latency=1, response_latency=1,
                           mshrs=16, tgts_per_mshr=20)
        cpu.dcache = Cache(size="32KiB", assoc=8, tag_latency=1,
                           data_latency=1, response_latency=1,
                           mshrs=16, tgts_per_mshr=20)
        cpu.icache.prefetcher = NULL
        cpu.dcache.prefetcher = NULL
        cpu.icache.cpu_side = cpu.icache_port
        cpu.dcache.cpu_side = cpu.dcache_port
        cpu.icache.mem_side = system.l2buses[i].cpu_side_ports
        cpu.dcache.mem_side = system.l2buses[i].cpu_side_ports
        cpu.l2 = Cache(size="256KiB", assoc=4, tag_latency=10,
                       data_latency=10, response_latency=1,
                       mshrs=20, tgts_per_mshr=12)
        cpu.l2.prefetcher = NULL
        cpu.l2.cpu_side = system.l2buses[i].mem_side_ports
        cpu.l2.mem_side = system.membus.cpu_side_ports
        cpus.append(cpu)
    system.cpu = cpus

    system.mem_ctrl = MemCtrl()
    system.mem_ctrl.dram = DDR3_1600_8x8()
    system.mem_ctrl.dram.range = system.mem_ranges[0]
    system.mem_ctrl.port = system.membus.mem_side_ports
    system.system_port = system.membus.cpu_side_ports
    system.cache_line_size = 64

    system.workload = SEWorkload.init_compatible(binary)
    process = Process(pid=100)
    process.executable = binary
    process.cmd = [binary]
    for cpu in cpus:
        cpu.workload = process
        cpu.createThreads()
    return system


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    args = parser.parse_args()
    system = build(args.binary)
    root = Root(full_system=False, system=system)
    m5.instantiate()
    print("CACHEFI_GEM5_BEGIN binary=%s" % args.binary, flush=True)
    event = m5.simulate()
    print("CACHEFI_GEM5_END cause=%s tick=%d" %
          (event.getCause(), m5.curTick()), flush=True)


if __name__ == "__m5_main__":
    main()
