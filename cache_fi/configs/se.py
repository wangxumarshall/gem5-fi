#!/usr/bin/env python3
"""Single-core ARM O3 Classic SE platform for CACHE-FI."""
import argparse
import m5
from m5.objects import *


def build(binary):
    system = System()
    system.clk_domain = SrcClockDomain(clock="2GHz",
                                       voltage_domain=VoltageDomain())
    system.mem_mode = "timing"
    system.mem_ranges = [AddrRange("512MB")]

    system.cpu = ArmO3CPU()
    system.cpu.createInterruptController()
    system.membus = SystemXBar()
    system.l2bus = L2XBar()

    system.cpu.icache = Cache(size="32KiB", assoc=8, tag_latency=1,
                              data_latency=1, response_latency=1,
                              mshrs=16, tgts_per_mshr=20)
    system.cpu.dcache = Cache(size="32KiB", assoc=8, tag_latency=1,
                              data_latency=1, response_latency=1,
                              mshrs=16, tgts_per_mshr=20)
    system.cpu.icache.prefetcher = NULL
    system.cpu.dcache.prefetcher = NULL
    system.cpu.icache.cpu_side = system.cpu.icache_port
    system.cpu.dcache.cpu_side = system.cpu.dcache_port
    system.cpu.icache.mem_side = system.l2bus.cpu_side_ports
    system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports

    system.l2 = Cache(size="256KiB", assoc=16, tag_latency=10,
                      data_latency=10, response_latency=1,
                      mshrs=20, tgts_per_mshr=12)
    system.l2.prefetcher = NULL
    system.l2.cpu_side = system.l2bus.mem_side_ports
    system.l2.mem_side = system.membus.cpu_side_ports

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
    system.cpu.workload = process
    system.cpu.createThreads()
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
