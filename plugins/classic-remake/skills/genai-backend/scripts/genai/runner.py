"""Resumable batch runner with sidecars, capability checks and a budget cap.

Layout under the output root:
  <root>/<job slug>/out_*.*            deliverable candidates
  <root>/<job slug>/sidecar.json       provenance (no secrets)
  <root>/_superseded/<slug>/<ts>/      previous results, moved there only once a changed recipe succeeded
  <root>/_partial/<slug>/              the attempt in progress (published only when complete)
  <root>/_state/<slug>.pending.json    a request the provider accepted but we have not collected yet
  <root>/_state/run.lock               one run per output folder at a time
  <root>/runs.jsonl                    one line per attempt

Job slugs never start with "_", so these folders cannot collide with a job.
"""

from __future__ import annotations

import copy
import datetime as _dt
import contextlib
import fnmatch
import json
import os
import shutil
import socket
import time
from dataclasses import dataclass, field
from typing import Any, Iterator

from .base import DEGRADATIONS, Backend, BackendError, Job, RemoteJobFailed, canonical_json, job_slug, redact, sha256_file
from .comfyui import ComfyUIBackend
from .fal import FalBackend
from .mock import MockBackend

TOOL_VERSION = "classic-remake genai 0.1.0"
SIDECAR_SCHEMA = "genai-sidecar/1"
BACKEND_TYPES: dict[str, type[Backend]] = {"comfyui": ComfyUIBackend, "fal": FalBackend, "mock": MockBackend}
PARTIAL_DIR = "_partial"
STATE_DIR = "_state"
SUPERSEDED_DIR = "_superseded"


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


def job_id_conflicts(ids: list[str]) -> list[str]:
    """Job ids whose output folders would clash: same folder, or one inside another.

    Compared case-insensitively, because the default macOS and Windows file systems are.
    """
    problems: list[str] = []
    owners: dict[str, str] = {}
    for job_id in ids:
        key = job_slug(job_id).replace(os.sep, "/").casefold()
        if key in owners:
            if owners[key] == job_id:
                problems.append(f"duplicate job id '{job_id}'")
            else:
                problems.append(f"'{owners[key]}' and '{job_id}' map to the same folder '{key}'")
            continue
        owners[key] = job_id
    for key, job_id in owners.items():
        parts = key.split("/")
        for depth in range(1, len(parts)):
            ancestor = "/".join(parts[:depth])
            if ancestor in owners:
                problems.append(f"'{job_id}' would sit inside the output folder of '{owners[ancestor]}'")
    return problems


def load_jobs(path: str) -> list[Job]:
    base_dir = os.path.dirname(os.path.abspath(path))
    with open(path, encoding="utf-8") as handle:
        if path.endswith(".jsonl"):
            records: Any = [json.loads(line) for line in handle if line.strip()]
        else:
            data = json.load(handle)
            if isinstance(data, dict):
                unknown = sorted(key for key in data if key != "jobs" and not str(key).startswith("_"))
                if unknown or "jobs" not in data:
                    raise ValueError(f"{path}: expected {{\"jobs\": [...]}} (unknown top-level keys {unknown})")
                records = data["jobs"]
            else:
                records = data
    if not isinstance(records, list):
        raise ValueError(f"{path}: 'jobs' must be a list")
    jobs = [Job.from_dict(record, base_dir) for record in records]
    ids = [job.id for job in jobs]
    duplicates = sorted({job_id for job_id in ids if ids.count(job_id) > 1})
    if duplicates:
        raise ValueError(f"{path}: duplicate job ids {duplicates}")
    conflicts = job_id_conflicts(ids)
    if conflicts:
        raise ValueError(f"{path}: job ids clash on disk: " + "; ".join(conflicts))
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
    # done | cached | failed | invalid | missing-capability | unsupported-task | over-budget | unknown-cost | planned
    status: str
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
    target = os.path.join(root, SUPERSEDED_DIR, slug, stamp)
    counter = 2
    while os.path.exists(target):
        target = os.path.join(root, SUPERSEDED_DIR, slug, f"{stamp}-{counter}")
        counter += 1
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(out_dir, target)
    return target


def _relpath(path: str, start: str) -> str:
    try:
        return os.path.relpath(path, start)
    except ValueError:  # Windows: different drives have no relative path
        return os.path.abspath(path)


def _write_sidecar(
    target_dir: str, final_dir: str, job: Job, backend: Backend, digest: str, result: Any, started: str
) -> None:
    """Write provenance into target_dir; input paths are recorded relative to where the result will live."""
    inputs = {
        name: {"path": _relpath(path, final_dir), "sha256": sha256_file(path) if os.path.exists(path) else None}
        for name, path in job.inputs.items()
    }
    outputs = [
        {"file": os.path.basename(path), "sha256": sha256_file(os.path.join(target_dir, os.path.basename(path)))}
        for path in result.files
    ]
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
    with open(os.path.join(target_dir, "sidecar.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _log(root: str, record: dict[str, Any]) -> None:
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "runs.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


# ----- accepted-but-not-collected requests ---------------------------------------
def _pending_path(root: str, slug: str) -> str:
    return os.path.join(root, STATE_DIR, slug + ".pending.json")


def _load_pending(root: str, slug: str, digest: str, backend_label: str) -> dict[str, Any] | None:
    """The saved request for this exact recipe on this exact backend, if any."""
    try:
        with open(_pending_path(root, slug), encoding="utf-8") as handle:
            pending = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if pending.get("job_hash") != digest or pending.get("backend") != backend_label:
        return None
    state = pending.get("state")
    return state if isinstance(state, dict) else None


def _save_pending(root: str, slug: str, record: dict[str, Any]) -> None:
    path = _pending_path(root, slug)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def _clear_pending(root: str, slug: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.remove(_pending_path(root, slug))


# ----- one run per output folder ------------------------------------------------
def _process_alive(pid: int) -> bool:
    if os.name == "nt":
        return True  # os.kill(pid, 0) would terminate the process on Windows; leave stale locks to the user
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextlib.contextmanager
def _run_lock(root: str) -> Iterator[None]:
    path = os.path.join(root, STATE_DIR, "run.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    me = {"pid": os.getpid(), "host": socket.gethostname(), "since": utc_now()}
    for attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                with open(path, encoding="utf-8") as handle:
                    holder = json.load(handle)
            except (OSError, json.JSONDecodeError):
                holder = {}
            stale = holder.get("host") == me["host"] and isinstance(holder.get("pid"), int) and not _process_alive(holder["pid"])
            if stale and attempt == 0:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(path)
                continue
            raise ValueError(
                f"another run is using {root} ({holder or 'unknown holder'}); wait for it, or delete {path} if it is gone"
            )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(me, handle)
        break
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


def run_jobs(
    jobs: list[Job],
    backend: Backend,
    out_root: str,
    budget_usd: float | None = None,
    dry_run: bool = False,
    only: str | None = None,
    echo: Any = print,
) -> Summary:
    conflicts = job_id_conflicts([job.id for job in jobs])
    if conflicts:
        raise ValueError("job ids clash on disk: " + "; ".join(conflicts))
    lock = contextlib.nullcontext() if dry_run else _run_lock(out_root)
    with lock:
        return _run(jobs, backend, out_root, budget_usd, dry_run, only, echo)


def _run(
    jobs: list[Job],
    backend: Backend,
    out_root: str,
    budget_usd: float | None,
    dry_run: bool,
    only: str | None,
    echo: Any,
) -> Summary:
    summary = Summary()
    stopped = False
    label = str(getattr(backend, "label", backend.name))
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
        try:
            problems = backend.validate(job)
            if not problems:
                digest = job_hash(job, backend)
                estimate = backend.estimate_cost(job)
        except (BackendError, OSError, ValueError) as error:
            problems = [str(error)]
        if problems:
            summary.outcomes.append(Outcome(job.id, "invalid", "; ".join(problems)))
            echo(f"[skip] {job.id}: " + "; ".join(problems))
            continue

        if _cached(out_dir, digest):
            summary.outcomes.append(Outcome(job.id, "cached"))
            continue

        pending = _load_pending(out_root, slug, digest, label)
        # A pending request was paid for when it was accepted; collecting it costs nothing new.
        new_spend = 0.0 if pending else estimate
        if budget_usd is not None and new_spend is None:
            summary.outcomes.append(
                Outcome(job.id, "unknown-cost", "no price for this job: add pricing (or _expected_s) to the config, or run without a budget")
            )
            echo(f"[skip] {job.id}: cost unknown, so the budget cannot cover it")
            continue
        if stopped or (budget_usd is not None and summary.spent_usd + summary.planned_usd + (new_spend or 0.0) > budget_usd):
            stopped = True
            summary.outcomes.append(Outcome(job.id, "over-budget", f"estimate {estimate}"))
            continue

        if dry_run:
            summary.planned_usd += new_spend or 0.0
            summary.outcomes.append(Outcome(job.id, "planned", "resume accepted request" if pending else "", cost_usd=new_spend))
            shown = "unknown" if new_spend is None else f"${new_spend:.4f}"
            echo(f"[plan] {job.id}  task={job.task}  estimate={shown}" + ("  (resume accepted request)" if pending else ""))
            continue

        partial = os.path.join(out_root, PARTIAL_DIR, slug)
        shutil.rmtree(partial, ignore_errors=True)
        accepted_now = False

        def checkpoint(state: dict[str, Any]) -> None:
            nonlocal accepted_now
            accepted_now = True
            _save_pending(
                out_root, slug, {"job_id": job.id, "job_hash": digest, "backend": label, "state": state, "accepted_at": utc_now()}
            )

        started = utc_now()
        clock = time.monotonic()
        try:
            result = backend.run(job, partial, resume=pending, checkpoint=checkpoint)
            _write_sidecar(partial, out_dir, job, backend, digest, result, started)
        except (BackendError, OSError, ValueError) as error:
            shutil.rmtree(partial, ignore_errors=True)
            charged = (estimate or 0.0) if accepted_now else 0.0
            summary.spent_usd += charged
            keep = (accepted_now or pending is not None) and not isinstance(error, RemoteJobFailed)
            if not keep:
                _clear_pending(out_root, slug)
            note = " (accepted request kept: the next run collects it instead of paying again)" if keep else ""
            summary.outcomes.append(Outcome(job.id, "failed", f"{error}{note}", cost_usd=charged or None))
            _log(
                out_root,
                {"job_id": job.id, "status": "failed", "error": str(error), "pending_kept": keep, "cost_usd": charged, "at": started},
            )
            echo(f"[fail] {job.id}: {error}{note}")
            continue
        # Publish only now: a failed rerun leaves the previous result where it was.
        if os.path.exists(out_dir):
            moved = _supersede(out_root, slug, out_dir)
            echo(f"[keep] {job.id}: recipe changed, previous result moved to {os.path.relpath(moved, out_root)}")
        os.makedirs(os.path.dirname(out_dir) or ".", exist_ok=True)
        os.replace(partial, out_dir)
        _clear_pending(out_root, slug)
        recorded = result.cost_usd if result.cost_usd is not None else (estimate or 0.0)
        cost = 0.0 if pending else recorded
        summary.spent_usd += cost
        summary.outcomes.append(Outcome(job.id, "done", "resumed" if pending else "", cost_usd=cost))
        _log(
            out_root,
            {
                "job_id": job.id,
                "status": "done",
                "request_id": result.request_id,
                "resumed": bool(pending),
                "cost_usd": cost,
                "elapsed_s": round(time.monotonic() - clock, 2),
                "at": started,
            },
        )
        echo(f"[done] {job.id}  {len(result.files)} file(s)  ${cost:.4f}" + ("  (resumed, already paid)" if pending else ""))
    return summary
