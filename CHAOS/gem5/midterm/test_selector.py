"""Run with Python 3 from any directory. Does not require a gem5 build."""
import ast
from pathlib import Path
import unittest
from run import HERE, PREFIX, UNITS, plan


class Selection(unittest.TestCase):
    def test_selector(self):
        self.assertEqual(len(set(UNITS) - {"off"}), 13)
        self.assertEqual(plan("off", False, 0, 1, "", HERE), ({}, {}))
        with self.assertRaises(ValueError):
            plan("off", True, 0, 1, "", HERE)
        for u in UNITS[1:]:
            models = {"lsu": ["CHAOSLSQFwd", "CHAOSLQ04", "CHAOSMD04",
                              "CHAOSAddrPath", "CHAOSL1DForward"],
                      "mmu-final": ["M01"]}.get(u, ["M001"])
            for m in models:
                for enabled in (False, True):
                    env, obj = plan(u, enabled, 4096, 2, m, HERE)
                    self.assertEqual(bool(env) + len(obj), 1)
                    if env:
                        self.assertTrue(all(k.startswith(PREFIX[u] + "_") for k in env))
                    for name, params in obj.items():
                        folder = {"CHAOSIDUFI": "CHAOSIDU",
                                  "CHAOSBPUFI": "CHAOSBPU"}.get(name, name)
                        path = HERE.parent / "src/cpu/o3" / folder / (name + ".py")
                        fields = {n.id for n in ast.walk(ast.parse(path.read_bytes()))
                                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                        self.assertFalse(set(params) - fields, (u, set(params) - fields))
                        for k in ("mutationEnabled", "faultEnabled", "mmuFaultEnable"):
                            if k in params:
                                self.assertEqual(params[k], enabled)
                        if "countOnly" in params:
                            self.assertNotEqual(params["countOnly"], enabled)


if __name__ == "__main__":
    unittest.main()
