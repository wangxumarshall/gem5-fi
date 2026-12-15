# Build

## Base tree

This ISU implementation is a patch on top of the ISU experiment base tree:

- Repository: `https://github.com/wangxumarshall/gem5-fi.git`
- Base commit: `226778cf7d71e5cd47c8153fe7ef4eeabf82b858` (`fix/0202-six-chain-20261026`)
- gem5 version: `25.1.0.1`, upstream base `62c7bf284864b83f7308f5e14ca9c80812621c29`

On 0202 the authoritative base tree is `/home/sdc/gem5-fi-ding` at that commit.

## Apply patch

```bash
cd <base-tree>
git apply --check patches/ISU_gem5.patch
git apply patches/ISU_gem5.patch
```

Then build:

```bash
cd CHAOS/gem5
PATH=/opt/python3.11/bin:$PATH \
PYTHON_CONFIG=/opt/python3.11/bin/python3-config \
  scons build/ARM/gem5.opt -j96
```

The build was independently verified on 0202 in
`/home/sdc/ISU_Final_Delivery/Verify/gem5_base` (clean worktree at base commit,
patch applied, clean compile). See `Audit/clean_build.log`.

## Workloads

```bash
cd isu_5x3
make -j20
```

This produces the 20 static AArch64 SE ELFs (W01–W04 × C01–C05).
