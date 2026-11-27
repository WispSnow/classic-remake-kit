"""ComfyUI backend: a local box, a rented GPU (tier A) or a ComfyUI-compatible host.

It speaks the standard ComfyUI server API: POST /prompt, GET /history/{id},
POST /upload/image, GET /view. Workflows must be exported in API format
("Save (API)" / "Export (API)" in the ComfyUI menu).

Two ways to use it:
- task "graph": the job names a workflow file and sets node inputs directly;
- a named task ("image_edit", "i2v", ...): the config maps it to a template
  workflow plus a binding table, so job files stay provider-neutral. A binding
  of null means "this backend accepts the param and ignores it" (for example a
  hosted-only `resolution`); it still counts towards the job hash.
"""

from __future__ import annotations

import copy
import json
import os
import time
import urllib.parse
import uuid
from typing import Any, Callable

from . import net
from .base import Backend, BackendError, Job, RemoteJobFailed, Result, env_headers, sha256_file

RESERVED_PARAMS = {"graph", "set"}


class ComfyUIBackend(Backend):
    name = "comfyui"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.base_url = str(self.config.get("base_url", "http://127.0.0.1:8188")).rstrip("/")
        self.prefix = str(self.config.get("api_prefix", "")).rstrip("/")
        self.poll_interval = float(self.config.get("poll_interval_s", 2.0))
        self.timeout = float(self.config.get("timeout_s", 3600.0))
        self.config_dir = str(self.config.get("_config_dir", "."))
        self.templates: dict[str, dict[str, Any]] = dict(self.config.get("templates") or {})

    # ----- capabilities -------------------------------------------------
    def default_capabilities(self) -> frozenset[str]:
        caps = {"custom_graph", "fixed_seed", "lora"}
        for template in (self.config.get("templates") or {}).values():
            caps.update(template.get("provides") or [])
        return frozenset(caps)

    def supports_task(self, task: str) -> bool:
        return task == "graph" or task in self.templates

    # ----- cost and identity -------------------------------------------
    def _price_per_second(self) -> float:
        return float(self.config.get("price_per_hour_usd", 0.0)) / 3600.0

    def estimate_cost(self, job: Job) -> float | None:
        rate = self._price_per_second()
        if rate <= 0:
            return 0.0
        expected = job.params.get("_expected_s")
        if expected is None and job.task in self.templates:
            expected = self.templates[job.task].get("expected_s")
        return None if expected is None else round(float(expected) * rate, 4)

    def _graph_path(self, job: Job) -> str:
        if job.task == "graph":
            graph = job.params.get("graph")
            if not graph:
                raise BackendError(f"job {job.id}: task 'graph' needs params.graph")
            return graph if os.path.isabs(graph) else os.path.join(job.base_dir, graph)
        template = self.templates.get(job.task)
        if not template:
            raise BackendError(f"job {job.id}: no ComfyUI template for task '{job.task}'")
        graph = str(template["graph"])
        return graph if os.path.isabs(graph) else os.path.join(self.config_dir, graph)

    def identity(self, job: Job) -> dict[str, Any]:
        path = self._graph_path(job)
        return {
            "backend": self.name,
            "task": job.task,
            "graph_sha256": sha256_file(path) if os.path.exists(path) else None,
        }

    # ----- HTTP ----------------------------------------------------------
    def _url(self, path: str, query: dict[str, str] | None = None) -> str:
        url = f"{self.base_url}{self.prefix}{path}"
        return f"{url}?{urllib.parse.urlencode(query)}" if query else url

    def _headers(self) -> dict[str, str]:
        return env_headers(self.config.get("headers_env"))

    def check(self) -> dict[str, Any]:
        """Cheap connectivity probe (no generation)."""
        return net.request_json("GET", self._url("/system_stats"), headers=self._headers(), timeout=15)

    # ----- run -------------------------------------------------------------
    def _load_graph(self, path: str) -> dict[str, Any]:
        with open(path, encoding="utf-8") as handle:
            graph = json.load(handle)
        if not isinstance(graph, dict) or not graph or not all(
            isinstance(node, dict) and "class_type" in node for node in graph.values()
        ):
            raise BackendError(f"{path} is not an API-format workflow; export it with 'Save (API)'")
        return graph

    @staticmethod
    def _set(graph: dict[str, Any], target: str, value: Any) -> None:
        node_id, _, input_name = target.partition(".")
        if node_id not in graph or not input_name:
            raise BackendError(f"binding target '{target}' does not exist in the workflow")
        graph[node_id].setdefault("inputs", {})[input_name] = value

    def _upload(self, path: str) -> str:
        if not os.path.exists(path):
            raise BackendError(f"input file not found: {path}")
        ext = os.path.splitext(path)[1].lower() or ".png"
        name = sha256_file(path)[:16] + ext
        response = net.multipart_post(
            self._url("/upload/image"),
            fields={"type": "input", "overwrite": "true"},
            files={"image": (path, name)},
            headers=self._headers(),
        )
        uploaded = str(response.get("name") or name)
        subfolder = str(response.get("subfolder") or "")
        return f"{subfolder}/{uploaded}" if subfolder else uploaded

    def _bindings(self, job: Job) -> dict[str, Any]:
        return dict(self.templates[job.task].get("bind") or {}) if job.task != "graph" else {}

    @staticmethod
    def _bound_params(job: Job) -> list[str]:
        return [
            name for name in job.params if not name.startswith("_") and name not in RESERVED_PARAMS and name != "set_inputs"
        ]

    def _targets(self, job: Job, bindings: dict[str, Any], name: str, is_input: bool) -> list[str] | None:
        """Binding targets for an input or param; [] when bound to null (ignored); None when unbound."""
        if name in bindings and bindings[name] is None:
            return []
        targets = bindings.get(name)
        if not targets and is_input:
            targets = (job.params.get("set_inputs") or {}).get(name)
        if not targets:
            return None
        return [targets] if isinstance(targets, str) else list(targets)

    def validate(self, job: Job, check_files: bool = True) -> list[str]:
        problems = super().validate(job, check_files)
        if job.task == "graph":
            if not job.params.get("graph"):
                return problems + ["task 'graph' needs params.graph"]
        elif job.task not in self.templates:
            return problems + [f"no ComfyUI template for task '{job.task}'"]
        graph: dict[str, Any] | None = None
        if check_files:
            path = self._graph_path(job)
            if not os.path.exists(path):
                problems.append(f"workflow not found: {path}")
            else:
                try:
                    graph = self._load_graph(path)
                except (BackendError, OSError, ValueError) as error:
                    problems.append(str(error))
        bindings = self._bindings(job)

        def check_targets(targets: list[str]) -> None:
            for target in targets:
                node_id, _, input_name = str(target).partition(".")
                if graph is not None and (node_id not in graph or not input_name):
                    problems.append(f"binding target '{target}' does not exist in the workflow")

        for name in job.inputs:
            targets = self._targets(job, bindings, name, is_input=True)
            if targets is None:
                problems.append(f"input '{name}' has no binding")
            else:
                check_targets(targets)
        for name in self._bound_params(job):
            targets = self._targets(job, bindings, name, is_input=False)
            if targets is None:
                problems.append(f"param '{name}' has no binding (prefix it with '_' to keep it as a note)")
            else:
                check_targets(targets)
        check_targets(list((job.params.get("set") or {}).keys()))
        return problems

    def _bind(self, job: Job, graph: dict[str, Any]) -> dict[str, Any]:
        bindings = self._bindings(job)
        applied: dict[str, Any] = {}
        for name, path in job.inputs.items():
            targets = self._targets(job, bindings, name, is_input=True)
            if targets is None:
                raise BackendError(f"job {job.id}: input '{name}' has no binding")
            if not targets:
                continue
            uploaded = self._upload(path)
            for target in targets:
                self._set(graph, target, uploaded)
            applied[name] = uploaded
        for name in self._bound_params(job):
            targets = self._targets(job, bindings, name, is_input=False)
            if targets is None:
                raise BackendError(
                    f"job {job.id}: param '{name}' has no binding (prefix it with '_' to keep it as a note)"
                )
            for target in targets:
                self._set(graph, target, job.params[name])
        for target, value in (job.params.get("set") or {}).items():
            self._set(graph, target, value)
        return applied

    def _seed(self, job: Job, graph: dict[str, Any]) -> int | None:
        if job.task == "graph":
            return None
        seed_target = (self.templates[job.task].get("bind") or {}).get("seed")
        if isinstance(seed_target, list):
            seed_target = seed_target[0] if seed_target else None
        if not isinstance(seed_target, str):
            return None
        node_id, _, input_name = seed_target.partition(".")
        value = graph.get(node_id, {}).get("inputs", {}).get(input_name)
        return value if isinstance(value, int) else None

    def _still_queued(self, prompt_id: str) -> bool | None:
        """True/False when /queue answers, None when the host does not offer it."""
        try:
            queue = net.request_json("GET", self._url("/queue"), headers=self._headers())
        except BackendError:
            return None
        if not isinstance(queue, dict):
            return None
        for key in ("queue_running", "queue_pending"):
            for item in queue.get(key) or []:
                if isinstance(item, list) and len(item) > 1 and str(item[1]) == prompt_id:
                    return True
        return False

    def _history(self, prompt_id: str) -> dict[str, Any] | None:
        history = net.request_json("GET", self._url(f"/history/{prompt_id}"), headers=self._headers())
        entry = history.get(prompt_id) if isinstance(history, dict) else None
        return entry if isinstance(entry, dict) else None

    def _wait(self, prompt_id: str, resuming: bool = False) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        while True:
            entry = self._history(prompt_id)
            if entry is None and resuming and self._still_queued(prompt_id) is False:
                # It may have finished between the two calls; otherwise the server has forgotten it (restart).
                entry = self._history(prompt_id)
                if entry is None:
                    raise RemoteJobFailed(f"ComfyUI no longer knows prompt {prompt_id} (server restarted?)")
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    raise RemoteJobFailed(f"ComfyUI reported an error for {prompt_id}: {status.get('messages')}")
                if status.get("completed", True):
                    return entry
            if time.monotonic() > deadline:
                raise BackendError(f"timed out waiting for {prompt_id}")
            time.sleep(self.poll_interval)

    def run(
        self,
        job: Job,
        out_dir: str,
        *,
        resume: dict[str, Any] | None = None,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> Result:
        started = time.monotonic()
        if resume:
            prompt_id = str(resume["prompt_id"])
            seed = resume.get("seed")
        else:
            graph = copy.deepcopy(self._load_graph(self._graph_path(job)))
            self._bind(job, graph)
            seed = self._seed(job, graph)
            submitted = net.request_json(
                "POST",
                self._url("/prompt"),
                headers=self._headers(),
                body={"prompt": graph, "client_id": uuid.uuid4().hex},
            )
            if submitted.get("node_errors"):
                raise BackendError(f"workflow rejected: {submitted['node_errors']}")
            if not submitted.get("prompt_id"):
                raise BackendError(f"no prompt_id in response: {submitted}")
            prompt_id = str(submitted["prompt_id"])
            if checkpoint:
                checkpoint({"prompt_id": prompt_id, "seed": seed})
        entry = self._wait(prompt_id, resuming=bool(resume))

        wanted = None
        if job.task != "graph":
            wanted = self.templates[job.task].get("outputs")
        include_temp = bool(job.params.get("_include_temp"))
        os.makedirs(out_dir, exist_ok=True)
        files: list[str] = []
        for node_id, output in (entry.get("outputs") or {}).items():
            if wanted and str(node_id) not in {str(item) for item in wanted}:
                continue
            for items in output.values():
                if not isinstance(items, list):
                    continue
                for item in items:
                    if not isinstance(item, dict) or "filename" not in item:
                        continue
                    if item.get("type") == "temp" and not include_temp:
                        continue
                    query = {
                        "filename": str(item["filename"]),
                        "subfolder": str(item.get("subfolder", "")),
                        "type": str(item.get("type", "output")),
                    }
                    target = os.path.join(out_dir, f"{node_id}_{os.path.basename(str(item['filename']))}")
                    files.append(net.download(self._url("/view", query), target, headers=self._headers()))
        if not files:
            raise RemoteJobFailed(f"{prompt_id} finished without downloadable outputs")

        elapsed = time.monotonic() - started
        rate = self._price_per_second()
        return Result(
            files=files,
            seed=seed if isinstance(seed, int) else None,
            request_id=prompt_id,
            cost_usd=round(elapsed * rate, 4) if rate > 0 else 0.0,
            elapsed_s=round(elapsed, 2),
            endpoint=f"{self.base_url}{self.prefix}",
        )
