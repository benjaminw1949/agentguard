"""Run the repository's actual tests through the generic collector."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agentguard.collect import main

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    raise SystemExit(main(["--repo", str(ROOT), "--output", str(args.output), "--check", "unit-tests", "--expected-commit", commit, "--", sys.executable, "scripts/run_tests.py"]))
