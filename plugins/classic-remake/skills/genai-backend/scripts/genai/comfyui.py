"""ComfyUI backend: a local box, a rented GPU (tier A) or a ComfyUI-compatible host.

It speaks the standard ComfyUI server API: POST /prompt, GET /history/{id},
POST /upload/image, GET /view. Workflows must be exported in API format
("Save (API)" / "Export (API)" in the ComfyUI menu).

Two ways to use it:
- task "graph": the job names a workflow file and sets node inputs directly;
- a named task ("image_edit", "i2v", ...): the config maps it to a template
  workflow plus a binding table, so job files stay provider-neutral.
"""

from __future__ import annotations

import copy
import json
import os
import time
import urllib.parse
import uuid
from typing import Any

from . import net
from .base import Backend, BackendError, Job, Result, env_headers, sha256_file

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

    def _bind(self, job: Job, graph: dict[str, Any]) -> dict[str, Any]:
        bindings: dict[str, Any] = {}
        if job.task != "graph":
            bindings = dict(self.templates[job.task].get("bind") or {})
        applied: dict[str, Any] = {}
        for name, path in job.inputs.items():
            targets = bindings.get(name) or job.params.get("set_inputs", {}).get(name)
            if not targets:
                raise BackendError(f"job {job.id}: input '{name}' has no binding")
            uploaded = self._upload(path)
            for target in [targets] if isinstance(targets, str) else targets:
                self._set(graph, target, uploaded)
            applied[name] = uploaded
        for name, value in job.params.items():
            if name.startswith("_") or name in RESERVED_PARAMS or name == "set_inputs":
                continue
            targets = bindings.get(name)
            if not targets:
                raise BackendError(
                    f"job {job.id}: param '{name}' has no binding (prefix it with '_' to keep it as a note)"
                )
            for target in [targets] if isinstance(targets, str) else targets:
                self._set(graph, target, value)
        for target, value in (job.params.get("set") or {}).items():
            self._set(graph, target, value)
        return applied

    def _wait(self, prompt_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        while True:
            history = net.request_json("GET", self._url(f"/history/{prompt_id}"), headers=self._headers())
            entry = history.get(prompt_id) if isinstance(history, dict) else None
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    raise BackendError(f"ComfyUI reported an error for {prompt_id}: {status.get('messages')}")
                if status.get("completed", True):
                    return entry
            if time.monotonic() > deadline:
                raise BackendError(f"timed out waiting for {prompt_id}")
            time.sleep(self.poll_interval)

    def run(self, job: Job, out_dir: str) -> Result:
        started = time.monotonic()
        graph = copy.deepcopy(self._load_graph(self._graph_path(job)))
        self._bind(job, graph)
        submitted = net.request_json(
            "POST",
            self._url("/prompt"),
            headers=self._headers(),
            body={"prompt": graph, "client_id": uuid.uuid4().hex},
        )
        if submitted.get("node_errors"):
            raise BackendError(f"workflow rejected: {submitted['node_errors']}")
        prompt_id = submitted.get("prompt_id")
        if not prompt_id:
            raise BackendError(f"no prompt_id in response: {submitted}")
        entry = self._wait(str(prompt_id))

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
            raise BackendError(f"{prompt_id} finished without downloadable outputs")

        seed = None
        seed_target = None
        if job.task != "graph":
            seed_target = (self.templates[job.task].get("bind") or {}).get("seed")
        if isinstance(seed_target, list):
            seed_target = seed_target[0] if seed_target else None
        if isinstance(seed_target, str):
            node_id, _, input_name = seed_target.partition(".")
            value = graph.get(node_id, {}).get("inputs", {}).get(input_name)
            seed = value if isinstance(value, int) else None

        elapsed = time.monotonic() - started
        rate = self._price_per_second()
        return Result(
            files=files,
            seed=seed,
            request_id=str(prompt_id),
            cost_usd=round(elapsed * rate, 4) if rate > 0 else 0.0,
            elapsed_s=round(elapsed, 2),
            endpoint=f"{self.base_url}{self.prefix}",
        )
