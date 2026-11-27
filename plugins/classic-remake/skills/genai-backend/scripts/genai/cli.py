"""Command line: run / caps / check.

  python3 run_jobs.py run   --config genai.json --jobs jobs.json --out runs/ [--backend NAME]
                            [--budget-usd 20] [--dry-run] [--only 'portrait/*']
  python3 run_jobs.py caps  --config genai.json [--jobs jobs.json]
  python3 run_jobs.py check --config genai.json [--backend NAME]
"""

from __future__ import annotations

import argparse
import os
import sys

from .base import CAPABILITIES, BackendError
from .comfyui import ComfyUIBackend
from .runner import load_config, load_jobs, make_backend, run_jobs


def _cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    backend = make_backend(config, args.backend)
    jobs = load_jobs(args.jobs)
    budget = args.budget_usd if args.budget_usd is not None else config.get("budget_usd")
    summary = run_jobs(
        jobs,
        backend,
        args.out,
        budget_usd=float(budget) if budget is not None else None,
        dry_run=args.dry_run,
        only=args.only,
    )
    statuses = [
        "done", "cached", "planned", "failed", "invalid", "missing-capability", "unsupported-task", "over-budget", "unknown-cost",
    ]
    counts = ", ".join(f"{status} {summary.count(status)}" for status in statuses if summary.count(status))
    print(f"\nbackend={getattr(backend, 'label', backend.name)}  {counts or 'nothing to do'}")
    if args.dry_run:
        print(f"planned spend ≈ ${summary.planned_usd:.2f} (estimates; check current prices)")
    else:
        print(f"spent ≈ ${summary.spent_usd:.2f}")
    return 0 if summary.ok else 1


def _cmd_caps(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    backends = {name: make_backend(config, name) for name in config["backends"]}
    names = list(backends)
    width = max(len(cap) for cap in CAPABILITIES)
    print(" " * width + "  " + "  ".join(names))
    for cap in CAPABILITIES:
        marks = "  ".join(("✓" if cap in backends[name].capabilities else "·").center(len(name)) for name in names)
        print(f"{cap:<{width}}  {marks}")
    if args.jobs:
        print()
        for job in load_jobs(args.jobs):
            able: list[str] = []
            blocked: list[str] = []
            for name, backend in backends.items():
                if not backend.supports_task(job.task) or backend.missing(job):
                    continue
                # Files are not checked here (inputs may not exist yet); `run --dry-run` checks everything.
                problems = backend.validate(job, check_files=False)
                if problems:
                    blocked.append(f"  ✗ {name}: {problems[0]}")
                else:
                    able.append(name)
            print(f"{job.id}: {', '.join(able) if able else 'no configured backend can run this job'}")
            for line in blocked:
                print(line)
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    backend = make_backend(config, args.backend)
    if isinstance(backend, ComfyUIBackend):
        stats = backend.check()
        devices = [device.get("name") for device in stats.get("devices", [])] if isinstance(stats, dict) else []
        print(f"ComfyUI reachable at {backend.base_url}; devices: {devices or 'unknown'}")
        return 0
    key_env = getattr(backend, "key_env", None)
    if key_env:
        present = bool(os.environ.get(key_env))
        print(f"{backend.name}: {key_env} is {'set' if present else 'NOT set'} (no request sent)")
        return 0 if present else 1
    print(f"{backend.name}: nothing to check")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_jobs.py", description="Provider-neutral generation runner")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run (or plan) a batch of jobs")
    run.add_argument("--config", required=True)
    run.add_argument("--jobs", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--backend")
    run.add_argument("--budget-usd", type=float)
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--only", help="glob on job ids, e.g. 'portrait/D-1*'")
    run.set_defaults(func=_cmd_run)

    caps = sub.add_parser("caps", help="show the capability matrix")
    caps.add_argument("--config", required=True)
    caps.add_argument("--jobs")
    caps.set_defaults(func=_cmd_caps)

    check = sub.add_parser("check", help="probe a backend without generating")
    check.add_argument("--config", required=True)
    check.add_argument("--backend")
    check.set_defaults(func=_cmd_check)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, BackendError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
