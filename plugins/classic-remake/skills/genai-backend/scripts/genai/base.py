"""Provider-neutral job model, capability vocabulary and helpers.

Every workbench step describes WHAT it needs (a job with a task, inputs, params
and required capabilities); a backend decides HOW to run it. Swapping a local
ComfyUI box for a rented GPU or a hosted API changes only the config.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable

# Capabilities a recipe may require. Keep the keys stable: job files and
# config files refer to them.
CAPABILITIES: dict[str, str] = {
    "image_edit": "图像编辑／重绘：输入图 + 提示词",
    "multi_image_ref": "多张参考图（例如把渲染好的字卡作为第二张参考）",
    "inpaint": "按遮罩修补",
    "outpaint": "外扩画布",
    "i2v_first_frame": "首帧图生视频",
    "i2v_first_last": "首尾帧补间",
    "i2v_mid_keyframes": "在任意帧位钉中间关键帧",
    "motion_context": "接续前一段的运动上下文（循环桥）",
    "ref_video": "参考视频复制（同步副本，例如只改嘴型）",
    "frame_interpolation": "插帧",
    "fixed_seed": "同一模型版本下固定种子可复现",
    "custom_graph": "运行任意节点图（自定义节点、LoRA、私有工作流）",
    "lora": "加载 LoRA",
}

# What to do when the chosen backend lacks a capability. Printed by the runner
# and mirrored in references/capabilities.md.
DEGRADATIONS: dict[str, str] = {
    "i2v_mid_keyframes": "按相邻关键帧切段，逐段用首尾帧补间，再在关键帧处拼接；接缝用插帧平滑并用 loop_check 复查。",
    "motion_context": "循环改为首帧＝尾帧，接缝交叉淡化或插帧；要原配方就换档 A（租 GPU 跑同一份工作流）。",
    "ref_video": "改用口型同步模型，或保留原版式的逐帧切换嘴型。",
    "fixed_seed": "每条多出几个候选人工挑选；接受后的成品入库即真值，不依赖重跑复现。",
    "custom_graph": "换档 A：租 GPU 跑同一份 ComfyUI 工作流。",
    "lora": "换档 A，或换用该平台的 LoRA 端点（先核实许可）。",
    "inpaint": "本地 CPU／MPS 跑 LaMa（如 IOPaint），或换支持遮罩的托管端点。",
    "outpaint": "换支持外扩的端点，或先放大画布再用遮罩修补。",
    "frame_interpolation": "本地跑 RIFE（rife-ncnn-vulkan 有 macOS 版），不必上云。",
    "multi_image_ref": "把参考内容合成进单张输入图，或换支持多图的端点。",
    "i2v_first_last": "只用首帧生成，再在尾部交叉淡化回目标帧；或换支持首尾帧的端点。",
    "i2v_first_frame": "换支持图生视频的端点。",
    "image_edit": "换支持图像编辑的端点。",
}

SECRET_KEY_PATTERN = re.compile(r"(key|token|secret|authorization|password)", re.IGNORECASE)


# Inputs a capability cannot work without (checked before anything is submitted).
CAPABILITY_INPUTS: dict[str, tuple[str, ...]] = {
    "i2v_first_frame": ("first",),
    "i2v_first_last": ("first", "last"),
}

# Top-level keys a job record may carry; anything else is a typo that would silently drop settings.
JOB_FIELDS = {"id", "task", "inputs", "params", "requires"}


class BackendError(RuntimeError):
    """A backend failed in a way the runner should record and move past.

    If the provider had already accepted the request, the runner keeps its checkpoint and the next run picks
    the same request up again instead of paying for a second one.
    """

    http_status: int | None = None


class RemoteJobFailed(BackendError):
    """The provider reported the accepted request as failed, or no longer knows it: resubmit next time."""


@dataclass
class Job:
    """One unit of generation work.

    id       stable, path-like key, e.g. "portrait/D-13/still/s9001"
    task     "image_edit" | "i2v" | "graph" | any task a backend template maps
    inputs   name -> local file path
    params   prompt, seed, steps, duration ... (JSON-serialisable); keys that
             start with "_" are notes, never sent to a provider
    requires capability keys the recipe cannot do without
    base_dir folder that relative paths in params (e.g. a workflow file)
             resolve against; not part of the job's identity
    """

    id: str
    task: str
    inputs: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    requires: list[str] = field(default_factory=list)
    base_dir: str = "."

    @staticmethod
    def from_dict(data: Any, base_dir: str = ".") -> "Job":
        if not isinstance(data, dict):
            raise ValueError(f"a job must be an object, got {data!r}")
        if "id" not in data or "task" not in data:
            raise ValueError(f"job needs 'id' and 'task': {data!r}")
        unknown_fields = sorted(key for key in data if key not in JOB_FIELDS and not str(key).startswith("_"))
        if unknown_fields:
            raise ValueError(
                f"job {data['id']}: unknown fields {unknown_fields} (allowed: {', '.join(sorted(JOB_FIELDS))}; "
                "prefix a note with '_')"
            )
        raw_inputs = data.get("inputs") or {}
        params = data.get("params") or {}
        requires = data.get("requires") or []
        if not isinstance(raw_inputs, dict) or not all(isinstance(v, str) for v in raw_inputs.values()):
            raise ValueError(f"job {data['id']}: 'inputs' must map names to file paths")
        if not isinstance(params, dict):
            raise ValueError(f"job {data['id']}: 'params' must be an object")
        if not isinstance(requires, list):
            raise ValueError(f"job {data['id']}: 'requires' must be a list")
        inputs = {
            name: path if os.path.isabs(path) else os.path.normpath(os.path.join(base_dir, path))
            for name, path in raw_inputs.items()
        }
        unknown = [cap for cap in requires if cap not in CAPABILITIES]
        if unknown:
            raise ValueError(f"job {data['id']}: unknown capabilities {unknown}")
        return Job(
            id=str(data["id"]),
            task=str(data["task"]),
            inputs=inputs,
            params=dict(params),
            requires=list(requires),
            base_dir=base_dir,
        )


@dataclass
class Result:
    files: list[str]
    seed: int | None = None
    request_id: str | None = None
    cost_usd: float | None = None
    elapsed_s: float | None = None
    endpoint: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Backend:
    """Base class. Subclasses set `name`, compute `capabilities`, implement run()."""

    name = "base"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = dict(config or {})
        declared = self.config.get("capabilities")
        self.capabilities: frozenset[str] = frozenset(declared) if declared else self.default_capabilities()

    def default_capabilities(self) -> frozenset[str]:
        return frozenset()

    def supports_task(self, task: str) -> bool:
        return True

    def missing(self, job: Job) -> list[str]:
        return [cap for cap in job.requires if cap not in self.capabilities]

    def validate(self, job: Job, check_files: bool = True) -> list[str]:
        """Problems that would make run() fail, found without any network call.

        check_files=False skips everything on disk (inputs, workflow files) and only checks the job against
        the backend's mapping; `caps` uses that, `run` and `--dry-run` check everything.
        """
        problems = []
        for cap in job.requires:
            for name in CAPABILITY_INPUTS.get(cap, ()):
                if name not in job.inputs:
                    problems.append(f"requires {cap} but has no input '{name}'")
        if "multi_image_ref" in job.requires and len(job.inputs) < 2:
            problems.append("requires multi_image_ref but has fewer than two inputs")
        if check_files:
            for name, path in job.inputs.items():
                if not os.path.exists(path):
                    problems.append(f"input '{name}' not found: {path}")
        return problems

    def estimate_cost(self, job: Job) -> float | None:
        """Best-effort USD estimate from config pricing; None when unknown."""
        return None

    def identity(self, job: Job) -> dict[str, Any]:
        """What makes two runs of the same job comparable (goes into the job hash)."""
        return {"backend": self.name}

    def run(
        self,
        job: Job,
        out_dir: str,
        *,
        resume: dict[str, Any] | None = None,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> Result:  # pragma: no cover - interface
        """Generate into out_dir.

        Call checkpoint(state) as soon as the provider has accepted the request, with whatever is needed to
        fetch the result later (request id, status URL, seed). When resume is given, it is such a state from
        an earlier attempt: skip submission and pick that request up. Raise RemoteJobFailed when the provider
        says the request failed or is unknown, BackendError for anything that a later retry may get past.
        """
        raise NotImplementedError


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def job_slug(job_id: str) -> str:
    """Filesystem-safe folder path for a job id ("a/b c" -> "a/b_c")."""
    parts = [re.sub(r"[^\w.\-]+", "_", part).strip("._") or "_" for part in job_id.split("/")]
    return os.path.join(*parts)


def redact(value: Any) -> Any:
    """Drop anything that looks like a credential before it reaches a sidecar."""
    if isinstance(value, dict):
        return {
            key: ("<redacted>" if SECRET_KEY_PATTERN.search(str(key)) else redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def env_headers(mapping: dict[str, str] | None) -> dict[str, str]:
    """Build HTTP headers from {"Header": "ENV_VAR"}; values never live in config files.

    A value may carry a prefix, e.g. {"Authorization": "Bearer ${COMFY_TOKEN}"}.
    """
    headers: dict[str, str] = {}
    for header, spec in (mapping or {}).items():
        if "${" in spec:
            def substitute(match: re.Match[str]) -> str:
                name = match.group(1)
                if name not in os.environ:
                    raise BackendError(f"environment variable {name} is not set (needed for header {header})")
                return os.environ[name]

            headers[header] = re.sub(r"\$\{(\w+)\}", substitute, spec)
        else:
            if spec not in os.environ:
                raise BackendError(f"environment variable {spec} is not set (needed for header {header})")
            headers[header] = os.environ[spec]
    return headers
