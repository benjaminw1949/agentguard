"""Compatibility wrapper for the packaged guarded unittest runner."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentguard.test_runner import main

if __name__ == "__main__":
    raise SystemExit(main())
