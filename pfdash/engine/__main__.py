"""python -m pfdash.engine <project folder>: run (or continue) the pipeline for one project."""
import sys
from pathlib import Path

from .runner import Runner

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python -m pfdash.engine <project folder>")
    sys.exit(Runner(Path(sys.argv[1])).run())
