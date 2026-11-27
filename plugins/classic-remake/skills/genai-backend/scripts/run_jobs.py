#!/usr/bin/env python3
"""Entry point: python3 run_jobs.py {run,caps,check} ... (see genai/cli.py)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
