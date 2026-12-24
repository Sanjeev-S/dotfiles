"""Optional end-to-end repair validation using only the repository's offline fixtures."""
from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class ProofTests(unittest.TestCase):
    def test_watchdog_before_after_and_existing_suites(self):
        lib = runpy.run_path(str(ROOT / "dot_local/bin/executable_dot-repair"))
        files = {name: (ROOT / name).read_text() for name in lib["FILES"]}
        path = lib["TOOLS"] + "dotup"
        old = "run_step claude --timeout=1200 "
        new = old.replace("1200", "1500")
        # Recreate the prior state in memory even if the real fix has landed.
        files[path] = files[path].replace(new, old)
        proposal = {"tool": "dotup", "old": old, "new": new}
        path, updated, suite = lib["candidate"](proposal, files)
        reports = [{"steps": ["claude"], "codes": {"claude": 124}}]
        with tempfile.TemporaryDirectory() as scratch:
            result = lib["proof"](files, path, updated, suite, reports, Path(scratch))
            self.assertEqual(result, "passed")
