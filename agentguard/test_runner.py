"""Run discovered tests and refuse empty or entirely skipped suites."""
import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-directory", default="tests")
    args = parser.parse_args(argv)
    try:
        suite = unittest.defaultTestLoader.discover(args.start_directory)
    except (ImportError, OSError) as exc:
        print(f"Discovery failed: {exc}", file=sys.stderr)
        return 1
    if suite.countTestCases() == 0:
        print("No tests discovered", file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and result.testsRun > len(result.skipped) else 1

if __name__ == "__main__":
    raise SystemExit(main())
