"""Resumable batch runner with sidecars, capability checks and a budget cap.

Layout under the output root:
  <root>/<job slug>/out_*.*        deliverable candidates
  <root>/<job slug>/sidecar.json   provenance (no secrets)
  <root>/_superseded/<slug>/<ts>/  previous results when a job's recipe changed
  <root>/runs.jsonl                one line per attempt
"""

from __future__ import annotations

import copy
import datetime as _dt
import fnmatch
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Any

from .base import DEGRADATIONS, Backend, BackendError, Job, canonical_json, job_slug, redact, sha256_file
from .comfyui import ComfyUIBackend
from .fal import FalBackend
from .mock import MockBackend

TOOL_VERSION = "classic-remake genai 0.1.0"
SIDECAR_SCHEMA = "genai-sidecar/1"
BACKEND_TYPES: dict[str, type[Backend]] = {"comfyui": ComfyUIBackend, "fal": FalBackend, "mock": MockBackend}


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def load_config(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict) or not isinstance(config.get("backends"), dict) or not config["backends"]:
        raise ValueError(f"{path}: expected an object with a non-empty 'backends' map")
    config_dir = os.path.dirname(os.path.abspath(path))
    for name, backend in config["backends"].items():
        if backend.get("type") not in BACKEND_TYPES:
            raise ValueError(f"{path}: backend '{name}' has unknown type {backend.get('type')!r}")
        backend["_config_dir"] = config_dir
        # A rented GPU usually runs the very same workflows as the local box.
        source = backend.get("templates_from")
        if source:
            if source not in config["backends"] or "templates" not in config["backends"][source]:
                raise ValueError(f"{path}: backend '{name}' copies templates from unknown '{source}'")
            backend["templates"] = copy.deepcopy(config["backends"][source]["templates"])
    return config


def make_backend(config: dict[str, Any], name: str | None = None) -> Backend:
    chosen = name or config.get("default_backend") or next(iter(config["backends"]))
    if chosen not in config["backends"]:
        raise ValueError(f"backend '{chosen}' is not in the config (have: {', '.join(config['backends'])})")
    spec = config["backends"][chosen]
    backend = BACKEND_TYPES[spec["type"]](spec)
    backend.label = chosen  # type: ignore[attr-defined]
    return backend


def load_jobs(path: str) -> list[Job]:
    base_dir = os.path.dirname(os.path.abspath(path))
    with open(path, encoding="utf-8") as handle:
        if path.endswith(".jsonl"):
            records = [json.loads(line) for line in handle if line.strip()]
        else:
            data = json.load(handle)
            records = data.get("jobs", []) if isinstance(data, dict) else data
    jobs = [Job.from_dict(record, base_dir) for record in records]
    ids = [job.id for job in jobs]
    duplicates = sorted({job_id for job_id in ids if ids.count(job_id) > 1})
    if duplicates:
        raise ValueError(f"{path}: duplicate job ids {duplicates}")
    return jobs


def job_hash(job: Job, backend: Backend) -> str:
    """Identity of a recipe: task, provider-facing params, input bytes, backend recipe."""
    import hashlib

    inputs = {name: sha256_file(path) if os.path.exists(path) else None for name, path in job.inputs.items()}
    params = {key: value for key, value in job.params.items() if not key.startswith("_")}
    material = {"task": job.task, "params": params, "inputs": inputs, "identity": backend.identity(job)}
    return hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()


@dataclass
class Outcome:
    job_id: str
    status: str  # done | cached | failed | missing-capability | unsupported-task | over-budget | planned
    detail: str = ""
    cost_usd: float | None = None


@dataclass
class Summary:
    outcomes: list[Outcome] = field(default_factory=list)
    spent_usd: float = 0.0
    planned_usd: float = 0.0

    def count(self, status: str) -> int:
        return sum(1 for outcome in self.outcomes if outcome.status == status)

    @property
    def ok(self) -> bool:
        return all(outcome.status in {"done", "cached", "planned"} for outcome in self.outcomes)


def _cached(out_dir: str, digest: str) -> bool:
    sidecar = os.path.join(out_dir, "sidecar.json")
    if not os.path.exists(sidecar):
        return False
    try:
        with open(sidecar, encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return False
    if meta.get("job_hash") != digest:
        return False
    for output in meta.get("outputs", []):
        path = os.path.join(out_dir, output["file"])
        if not os.path.exists(path) or sha256_file(path) != output.get("sha256"):
            return False
    return True


def _supersede(root: str, slug: str, out_dir: str) -> str:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = os.path.join(root, "_superseded", slug, stamp)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(out_dir, target)
    return target


def _write_sidecar(out_dir: str, job: Job, backend: Backend, digest: str, result: Any, started: str) -> None:
    inputs = {
        name: {"path": os.path.relpath(path, out_dir), "sha256": sha256_file(path) if os.path.exists(path) else None}
        for name, path in job.inputs.items()
    }
    outputs = [{"file": os.path.basename(path), "sha256": sha256_file(path)} for path in result.files]
    meta = {
        "schema": SIDECAR_SCHEMA,
        "job_id": job.id,
        "job_hash": digest,
        "task": job.task,
        "backend": getattr(backend, "label", backend.name),
        "backend_type": backend.name,
        "endpoint": result.endpoint,
        "identity": backend.identity(job),
        "params": redact({k: v for k, v in job.params.items() if not k.startswith("_")}),
        "notes": redact({k: v for k, v in job.params.items() if k.startswith("_")}),
        "requires": job.requires,
        "inputs": inputs,
        "outputs": outputs,
        "seed": result.seed,
        "request_id": result.request_id,
        "cost_usd": result.cost_usd,
        "elapsed_s": result.elapsed_s,
        "extra": redact(result.extra),
        "started_at": started,
        "finished_at": utc_now(),
        "tool": TOOL_VERSION,
    }
    with open(os.path.join(out_dir, "sidecar.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _log(root: str, record: dict[str, Any]) -> None:
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "runs.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_jobs(
    jobs: list[Job],
    backend: Backend,
    out_root: str,
    budget_usd: float | None = None,
    dry_run: bool = False,
    only: str | None = None,
    echo: Any = print,
) -> Summary:
    summary = Summary()
    stopped = False
    for job in jobs:
        if only and not fnmatch.fnmatch(job.id, only):
            continue
        slug = job_slug(job.id)
        out_dir = os.path.join(out_root, slug)

        if not backend.supports_task(job.task):
            summary.outcomes.append(Outcome(job.id, "unsupported-task", f"backend has no mapping for task '{job.task}'"))
            echo(f"[skip] {job.id}: task '{job.task}' is not configured on this backend")
            continue
        missing = backend.missing(job)
        if missing:
            hints = "; ".join(f"{cap} → {DEGRADATIONS.get(cap, '见 references/capabilities.md')}" for cap in missing)
            summary.outcomes.append(Outcome(job.id, "missing-capability", hints))
            echo(f"[skip] {job.id}: missing {', '.join(missing)}\n       {hints}")
            continue

        digest = job_hash(job, backend)
        if _cached(out_dir, digest):
            summary.outcomes.append(Outcome(job.id, "cached"))
            continue

        estimate = backend.estimate_cost(job)
        if stopped or (budget_usd is not None and summary.spent_usd + summary.planned_usd + (estimate or 0.0) > budget_usd):
            stopped = True
            summary.outcomes.append(Outcome(job.id, "over-budget", f"estimate {estimate}"))
            continue

        if dry_run:
            summary.planned_usd += estimate or 0.0
            summary.outcomes.append(Outcome(job.id, "planned", cost_usd=estimate))
            shown = "unknown" if estimate is None else f"${estimate:.4f}"
            echo(f"[plan] {job.id}  task={job.task}  estimate={shown}")
            continue

        if os.path.exists(out_dir):
            moved = _supersede(out_root, slug, out_dir)
            echo(f"[keep] {job.id}: recipe changed, previous result moved to {os.path.relpath(moved, out_root)}")
        partial = out_dir + ".partial"
        shutil.rmtree(partial, ignore_errors=True)
        started = utc_now()
        clock = time.monotonic()
        try:
            result = backend.run(job, partial)
        except (BackendError, OSError, ValueError) as error:
            shutil.rmtree(partial, ignore_errors=True)
            summary.outcomes.append(Outcome(job.id, "failed", str(error)))
            _log(out_root, {"job_id": job.id, "status": "failed", "error": str(error), "at": started})
            echo(f"[fail] {job.id}: {error}")
            continue
        os.replace(partial, out_dir)
        result.files = [os.path.join(out_dir, os.path.basename(path)) for path in result.files]
        _write_sidecar(out_dir, job, backend, digest, result, started)
        cost = result.cost_usd if result.cost_usd is not None else (estimate or 0.0)
        summary.spent_usd += cost
        summary.outcomes.append(Outcome(job.id, "done", cost_usd=cost))
        _log(
            out_root,
            {
                "job_id": job.id,
                "status": "done",
                "request_id": result.request_id,
                "cost_usd": cost,
                "elapsed_s": round(time.monotonic() - clock, 2),
                "at": started,
            },
        )
        echo(f"[done] {job.id}  {len(result.files)} file(s)  ${cost:.4f}")
    return summary
