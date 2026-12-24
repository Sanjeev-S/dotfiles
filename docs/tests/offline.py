"""Run the mocked suites with python3 -I -B docs/tests/offline.py [test_dotup ...]."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time


TESTS = Path(__file__).resolve().parent
SUITES = (
    "test_dotup", "test_machine_inventory", "test_scoped_secrets",
    "test_maintenance", "test_skill_sync", "test_incident",
    "test_supervise", "test_repair",
)
TIMEOUT = 90
EXTRA = ("test_proof_integration",)
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"


def run_suite(name):
    start = time.monotonic()
    # Keep child caches (including macOS xcrun_db) inside this suite's tree.
    with tempfile.TemporaryDirectory(prefix="offline-") as directory:
        root = Path(directory).resolve()
        home, tmp, tools = root / "home", root / "tmp", root / "bin"
        for path in (home, tmp, tools):
            path.mkdir()
        if name in ("test_dotup", "test_machine_inventory"):
            search = f"/opt/homebrew/bin:/usr/local/bin:{SYSTEM_PATH}:{Path.home()}/.local/bin"
            chezmoi = shutil.which("chezmoi", path=search)
            if not chezmoi:
                raise FileNotFoundError("chezmoi is required for offline template rendering")
            (tools / "chezmoi").symlink_to(chezmoi)
        env = {"HOME": str(home), "TMPDIR": str(tmp), "PATH": f"{tools}:{SYSTEM_PATH}"}
        args = [sys.executable, "-I", "-B", "-m", "unittest", "discover",
                "-s", str(TESTS), "-p", name + ".py"]
        with (root / "output").open("w+", encoding="utf-8", errors="replace") as log:
            with subprocess.Popen(args, env=env, cwd=root, start_new_session=True,
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=log) as child:
                try:
                    status = child.wait(timeout=TIMEOUT)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
            log.seek(0)
            output = log.read()
    match = re.search(r"^Ran (\d+) tests?\b", output, re.MULTILINE)
    count = int(match[1]) if match else 0
    error = "" if status == 0 and count else output.strip() or "No test results"
    return count, time.monotonic() - start, error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", nargs="*", metavar="SUITE", help=", ".join(SUITES + EXTRA))
    selected = list(dict.fromkeys(parser.parse_args().suites or SUITES))
    for name in selected:
        if name not in SUITES + EXTRA:
            parser.error(f"unknown offline suite {name!r}")
        if not (TESTS / (name + ".py")).is_file():
            parser.error(f"missing offline suite {name}")

    start = time.monotonic()
    total = failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(run_suite, name): name for name in selected}
        for job in as_completed(jobs):
            name = jobs[job]
            try:
                count, elapsed, error = job.result()
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(f"FAIL {name}  {exc}", flush=True)
                failed += 1
                continue
            total += count
            print(f"{'FAIL' if error else 'PASS'} {name}  {count} tests  {elapsed:.2f}s", flush=True)
            if error:
                failed += 1
                print(error, flush=True)
    print(f"{total} tests in {len(selected)} suites, {failed} suites failed, "
          f"{time.monotonic() - start:.2f}s elapsed")
    return int(bool(failed) or not total)


if __name__ == "__main__":
    sys.exit(main())
