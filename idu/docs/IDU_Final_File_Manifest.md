# IDU 最终文件清单（关键文件）

完整逐文件 SHA256 见 `idu/evidence/FILE_LIST.csv`。

| 路径 | 类型 | 类别 | 用途 | SHA256 |
|---|---|---|---|---|
| `CHAOS/gem5/src/cpu/o3/CHAOSIDU/CHAOSIDUFI.cc` | 源码-Hook | FINAL_REQUIRED | IDU injector SimObject | `1499ed5741dea83f68ef146e2376089ecd5fc231fdd8c2c1f779b4e19dd4414b` |
| `CHAOS/gem5/src/cpu/o3/CHAOSIDU/CHAOSIDUFI.hh` | 源码-Hook | FINAL_REQUIRED | IDU injector SimObject | `cf6204d66cf24688a511f984ce5ad18153c47d15f41d4aa4b1cbae7e9bb20f81` |
| `CHAOS/gem5/src/cpu/o3/CHAOSIDU/CHAOSIDUFI.py` | 源码-Hook | FINAL_REQUIRED | IDU injector SimObject | `31b7f91ab3c2549412018873ea5699526fc4601fa3db2b2d84137ec0b81c6859` |
| `CHAOS/gem5/src/cpu/o3/CHAOSIDU/SConscript` | 源码-Hook | FINAL_REQUIRED | IDU injector SimObject | `fd0dfc974733a81fcf92c1903cdad9d0e18c64d49c4b45ec77127a6946ec29e6` |
| `CHAOS/gem5/src/arch/arm/decoder.hh` | 源码-Hook | FINAL_REQUIRED | 私有 decodeChaos 入口 | `09f689e9818d879ee90fdcecab614dc6631f2fdc0f62fd2b3764c995baf78ae7` |
| `CHAOS/gem5/src/cpu/o3/fetch.cc` | 源码-Hook | FINAL_REQUIRED | M001/M002/M003/M005 hook | `d590a4a8c72740d3a25b024c13aff5a685b62414f4cabd694cee4d7eee15a7c9` |
| `CHAOS/gem5/src/cpu/o3/decode.cc` | 源码-Hook | FINAL_REQUIRED | M004 hook | `7d53457004843df62bf5ca42e8098aadf099254f3a0e8e8f79306e77b8a751b8` |
| `CHAOS/gem5/src/cpu/o3/rename.cc` | 源码-Hook | FINAL_REQUIRED | RAT/stall hook | `32700fe0b865dc1ff180c16ac566d8cefa1d579c6afc9c6fa81749fdbd6b7a38` |
| `CHAOS/gem5/src/cpu/o3/commit.cc` | 源码-Hook | FINAL_REQUIRED | fault/retire hook | `fd3e49444356ed870e769e280eca1ce139229325b897557b74b8883c2664c747` |
| `CHAOS/gem5/src/cpu/o3/rob.cc` | 源码-Hook | FINAL_REQUIRED | squash hook | `120349efc64a44e2ad0b7c7724eaefa79bef50a0a4855fbeb83545d3b3c8f058` |
| `CHAOS/gem5/src/cpu/o3/cpu.hh` | 源码-Hook | FINAL_REQUIRED | chaosIDU 指针 | `bf22260ee1f6665aeb95edd77ad0fcc51be249a33df3e7eb385dbd7082d0a76c` |
| `CHAOS/gem5/configs/example/arm/idu_m005_fs.py` | 配置 | FINAL_REQUIRED | M005 ARM FS EL1 | `8f76b441577cf65e0fb4bfc3f07779120cb37b2d38425558739a3e544b455fd7` |
| `idu/configs/se/idu_5x3.py` | 配置 | FINAL_REQUIRED | M001-M004 SE | `ed0683efc88eab9d2e4bc0dd998c5d2a99eccbeb3e4ee530acf84969e3b28f68` |
| `idu/configs/fs/idu_m005_fs.py` | 配置 | FINAL_REQUIRED | FS 配置副本 | `8f76b441577cf65e0fb4bfc3f07779120cb37b2d38425558739a3e544b455fd7` |
| `idu/scripts/run_idu_matrix.py` | 脚本 | FINAL_REQUIRED | 实验运行器 | `105fbcb62d78f46f9e5679a6677d177c2add1d0a8435cdb9ef7ce888ec37fe61` |
| `idu/scripts/run_all_idu_experiments.sh` | 脚本 | FINAL_REQUIRED | 统一入口 | `892dadaf9830de8c6144599735f3d251dfa15b8f083b27a1b300d6ff4189e57c` |
| `idu/scripts/generate_reports.py` | 脚本 | FINAL_REQUIRED | 报告生成 | `c07ee8f368488ddfc0e87e07e8f252eb126b3191d1a4b1c3d0d454fd023c687c` |
| `idu/scripts/generate_final_docs.py` | 脚本 | FINAL_REQUIRED | 传播报告生成 | `8bf4fac0b785fbba17241c21f4a1db88d2bb6a0cd510fdb9afe4d0cf4ce00c17` |
| `idu/README.md` | 文档 | FINAL_DOCUMENT | 复现说明 | `54332e79659e327d48452d6f73c73e44e3043b03e1283f13579d136f2f97bf4e` |
| `idu/SOURCE_PROVENANCE.json` | 文档 | FINAL_DOCUMENT | 版本关系 | `e1526b3b2c7288587e889ee2516fd5e8251329f5948164de4111a31032a590fb` |
| `idu/inputs/gem5-fi-IDU-Final-Paper-Experiment-Plan.xlsx` | 输入 | FINAL_REQUIRED | 冻结方案 | `f34d8fa6c8f2318598ef9869e8a3c5e8093f4eae9e61647b1cafcbe18da34ac8` |
| `idu/evidence/summary/formal_index.json` | 证据 | FINAL_EVIDENCE | 75 Fault 汇总 | `c08b9196a6b799d9e8745b2b5afb799a4a9ef94ee0d9f256b4906e7bd7c5bd96` |
| `idu/evidence/summary/preflight_results.json` | 证据 | FINAL_EVIDENCE | 25 组预检 | `d9c82be3d936e0e6a9b6386cf9419c317dface97e0a65b04315d8f9a3c899931` |
| `idu/evidence/summary/Experiment_Inventory.csv` | 证据 | FINAL_EVIDENCE | 160 运行清单 | `30ee6e50524073d322518cca27e25caa71c0aadeab7ef5aa740f8079c080f0c5` |
| `idu/evidence/build_logs/build_idu_branch_final.log` | 证据 | FINAL_EVIDENCE | 成功编译日志 | `c7433f72871d115f7ae387e74d73729b0794a08a5c9cc26e1a65e692f548a96d` |
| `idu/workloads/build/idu_add_leaf` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `d08958064a760398500ff5453ccda7d606b8e92012106f22155ab0420f53f269` |
| `idu/workloads/build/idu_false_unknown_C01` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `0adacec6c15baf6b257b80e96c286a291c45604e30b2cdcf2227325f130d4a87` |
| `idu/workloads/build/idu_false_unknown_C02` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `a3e1d709f0e87f7b8f6d97b448a141342be90209d3ede65b3cfc999f41bcc201` |
| `idu/workloads/build/idu_false_unknown_C03` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `bb4947af92acb807d061ada3c0da96f466e012ebde610d5aa4814b8d8b13821c` |
| `idu/workloads/build/idu_false_unknown_C04` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `922d84f3ae922057b434ce5c79bb30b1d029162b946effbd63cee5bbe47ad075` |
| `idu/workloads/build/idu_false_unknown_C05` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `95e6cc8ca0872612729d944646339f84051e56fcd542651b5b711186b0855bff` |
| `idu/workloads/build/idu_ldp_wb` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `3aed53ee51077942fca731ffe1d0115dbb57258449fbbd52d170571e84332183` |
| `idu/workloads/build/idu_serialize` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `573c34a3d5b1c1d72e6af5542b48f257c7431b824a777573a1b261621c629e9c` |
| `idu/workloads/build/idu_src_desc` | Workload-ELF | FINAL_REQUIRED | 正式运行 ELF | `f0216564902eae0356a323005a8898c556511d1e4cb91b79a1c24eb653ef3fe9` |
| `idu/docs/IDU_Final_Reproduction_Guide.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `b9475c2bb8eb95dd55ecd9848cf75b2ce9e601d0e1deb6f1ad9d6fcfc9ebd113` |
| `idu/docs/IDU_单元总结.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `8e16ede7eb22db0a0013be8257682275e48298744a732c86da9c6307b5adfd20` |
| `idu/docs/M001_最终传播报告.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `a15c6127b3a1bd73bf4b08ad8f017a44cf911a618f47b7054c39f6f3aa38e453` |
| `idu/docs/M002-M005_证据审计汇总.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `3bfbdd85ec462ed475e55f5e8b21e26ddcc040d92cc26abedf92bb05e673ce88` |
| `idu/docs/M002_最终传播报告.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `7a15b5640b54677188c287417f5f12e295917ab740d34097b90816b18d9c3b80` |
| `idu/docs/M003_最终传播报告.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `9ba978157c6424684e53b4a18c7e9dc35287852b2c81306ec174b9240f3ff322` |
| `idu/docs/M004_最终传播报告.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `82e3a18f97dbda519f9c55720d18cc657b37c7078d51a262510ab7aeec05ac5a` |
| `idu/docs/M005_最终传播报告.md` | 文档 | FINAL_DOCUMENT | 最终文档 | `d8ea551282086a445d10dcaa1a80d11b4d57e6fd62b10a171801c71ea1a5eaae` |

## 证据规模

- 原始 Trace：135 个 JSONL，聚合 SHA256（按文件名排序逐文件哈希再哈希）：`17c65c6b37fb1d3035284ae7821866bf43f4d01702e630278d180d955aecdcfd`
- 每样本关键事件：75 个 JSON
- 运行输出（stdout/stderr/meta/terminal）：556 个文件
- 关键运行：75 Fault + 25 Control；预检 25 组；Pilot 10 个。
