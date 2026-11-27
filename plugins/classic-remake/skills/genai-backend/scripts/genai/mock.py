"""Mock backend: rehearse a batch (paths, budget, resume, review pages) for free.

It copies the first input file, or writes a small solid PNG whose colour is
derived from the job hash, so review tooling has something to show.

Rehearsal switches (config): `fail_ids` fail before submission,
`fail_after_submit_ids` fail after the "provider" accepted the request (the next
run resumes it), `remote_fail_ids` are reported failed by the "provider".
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import time
import zlib
from typing import Any, Callable

from .base import CAPABILITIES, Backend, BackendError, Job, RemoteJobFailed, Result


def write_png(path: str, width: int, height: int, rgb: tuple[int, int, int]) -> str:
    row = b"\x00" + bytes(rgb) * width
    raw = row * height

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(png)
    return path


class MockBackend(Backend):
    name = "mock"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.submitted: list[str] = []  # job ids in submission order (tests and rehearsals read it)

    def default_capabilities(self) -> frozenset[str]:
        return frozenset(CAPABILITIES)

    def estimate_cost(self, job: Job) -> float | None:
        return float(self.config.get("cost_per_job_usd", 0.0))

    def identity(self, job: Job) -> dict[str, Any]:
        return {"backend": self.name}

    def run(
        self,
        job: Job,
        out_dir: str,
        *,
        resume: dict[str, Any] | None = None,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> Result:
        if job.id in set(self.config.get("fail_ids") or []):
            raise BackendError(f"mock failure for {job.id}")
        if resume is None:
            self.submitted.append(job.id)
            if checkpoint:
                checkpoint({"request_id": f"mock-{job.id}"})
            if job.id in set(self.config.get("remote_fail_ids") or []):
                raise RemoteJobFailed(f"mock provider failed {job.id}")
            if job.id in set(self.config.get("fail_after_submit_ids") or []):
                raise BackendError(f"mock download failure for {job.id}")
        os.makedirs(out_dir, exist_ok=True)
        started = time.monotonic()
        source = next(iter(job.inputs.values()), None)
        if source and os.path.exists(source):
            target = os.path.join(out_dir, "out_00" + (os.path.splitext(source)[1] or ".bin"))
            shutil.copyfile(source, target)
        else:
            digest = hashlib.sha256(job.id.encode("utf-8")).digest()
            target = write_png(os.path.join(out_dir, "out_00.png"), 16, 16, (digest[0], digest[1], digest[2]))
        seed = job.params.get("seed")
        return Result(
            files=[target],
            seed=seed if isinstance(seed, int) else None,
            request_id=f"mock-{job.id}",
            cost_usd=self.estimate_cost(job),
            elapsed_s=round(time.monotonic() - started, 3),
            endpoint="mock",
        )
