"""fal.ai backend (tier C: hosted model APIs) over fal's queue REST API.

Submit:  POST {queue_url}/{endpoint}   header "Authorization: Key <FAL_KEY>"
Poll:    GET  status_url               IN_QUEUE -> IN_PROGRESS -> COMPLETED
Result:  GET  response_url
Inputs go up as base64 data URIs; outputs come back as CDN URLs, which are
downloaded WITHOUT the API key (never send the key to a storage host). The key
only goes to the queue origin: status/response URLs elsewhere are refused.

Model schemas checked against fal's model pages on 2026-11-26:
- fal-ai/qwen-image-edit-2511: prompt, image_urls[], negative_prompt, image_size,
  num_inference_steps (28), guidance_scale (4.5), seed, num_images (1-4),
  output_format, acceleration -> images[].url, seed
- minimax/h3/image-to-video: prompt, image_url (first frame), end_image_url
  (last frame), duration (5-15 s), resolution (480P/768P/2K/4K), seed,
  prompt_expansion_mode -> video.url
Re-check the pages before a full run: hosted schemas and prices change.
"""

from __future__ import annotations

import base64
import mimetypes
import os
import struct
import time
from typing import Any, Callable

from . import net
from .base import Backend, BackendError, Job, RemoteJobFailed, Result

Encoder = Callable[[str], str]

ADAPTER_CAPABILITIES: dict[str, set[str]] = {
    "qwen_image_edit": {"image_edit", "multi_image_ref", "fixed_seed"},
    "h3_i2v": {"i2v_first_frame", "i2v_first_last", "fixed_seed"},
    "generic": set(),
}


def data_uri(path: str) -> str:
    if not os.path.exists(path):
        raise BackendError(f"input file not found: {path}")
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def image_size(path: str) -> tuple[int, int] | None:
    """Width/height for PNG and baseline/progressive JPEG; None otherwise."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                width, height = struct.unpack(">II", head[16:24])
                return width, height
            if head[:2] == b"\xff\xd8":
                handle.seek(2)
                while True:
                    marker = handle.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        return None
                    if marker[1] in (0xC0, 0xC1, 0xC2):
                        handle.read(3)
                        height, width = struct.unpack(">HH", handle.read(4))
                        return width, height
                    (length,) = struct.unpack(">H", handle.read(2))
                    handle.seek(length - 2, os.SEEK_CUR)
    except (OSError, struct.error):
        return None
    return None


def collect_urls(value: Any) -> list[str]:
    urls: list[str] = []
    if isinstance(value, dict):
        url = value.get("url")
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            urls.append(url)
        for key, item in value.items():
            if key != "url":
                urls.extend(collect_urls(item))
    elif isinstance(value, list):
        for item in value:
            urls.extend(collect_urls(item))
    return urls


class FalBackend(Backend):
    name = "fal"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.queue_url = str(self.config.get("queue_url", "https://queue.fal.run")).rstrip("/")
        self.key_env = str(self.config.get("key_env", "FAL_KEY"))
        self.poll_interval = float(self.config.get("poll_interval_s", 2.0))
        self.timeout = float(self.config.get("timeout_s", 1800.0))
        self.models: dict[str, dict[str, Any]] = dict(self.config.get("models") or {})
        self.adapters: dict[str, Callable[[Job, Encoder], dict[str, Any]]] = {
            "qwen_image_edit": self._qwen_payload,
            "h3_i2v": self._h3_payload,
            "generic": self._generic_payload,
        }

    def default_capabilities(self) -> frozenset[str]:
        caps: set[str] = set()
        for model in (self.config.get("models") or {}).values():
            caps.update(ADAPTER_CAPABILITIES.get(str(model.get("adapter", "generic")), set()))
            caps.update(model.get("provides") or [])
        return frozenset(caps)

    def supports_task(self, task: str) -> bool:
        return task in self.models

    def _model(self, job: Job) -> dict[str, Any]:
        model = self.models.get(job.task)
        if not model:
            raise BackendError(f"job {job.id}: no fal model configured for task '{job.task}'")
        return model

    def identity(self, job: Job) -> dict[str, Any]:
        model = self._model(job)
        return {"backend": self.name, "endpoint": model.get("endpoint"), "adapter": model.get("adapter", "generic")}

    # ----- payloads --------------------------------------------------------
    @staticmethod
    def _public_params(job: Job) -> dict[str, Any]:
        return {key: value for key, value in job.params.items() if not key.startswith("_")}

    def _qwen_payload(self, job: Job, encode: Encoder) -> dict[str, Any]:
        params = self._public_params(job)
        if "image" not in job.inputs:
            raise BackendError(f"job {job.id}: image_edit needs an input named 'image'")
        if not params.get("prompt"):
            raise BackendError(f"job {job.id}: image_edit needs params.prompt")
        ordered = ["image"] + sorted(name for name in job.inputs if name != "image")
        payload: dict[str, Any] = {"prompt": params.pop("prompt"), "image_urls": [encode(job.inputs[n]) for n in ordered]}
        aliases = {"steps": "num_inference_steps", "guidance": "guidance_scale", "negative": "negative_prompt"}
        allowed = {
            "negative_prompt", "image_size", "num_inference_steps", "guidance_scale", "seed",
            "num_images", "output_format", "acceleration", "enable_safety_checker",
        }
        for key, value in params.items():
            key = aliases.get(key, key)
            if key not in allowed:
                raise BackendError(f"job {job.id}: param '{key}' is not accepted by qwen-image-edit-2511")
            payload[key] = value
        return payload

    def _h3_payload(self, job: Job, encode: Encoder) -> dict[str, Any]:
        params = self._public_params(job)
        if "keyframes" in params:
            raise BackendError(f"job {job.id}: hosted H3 has no mid keyframes (capability i2v_mid_keyframes)")
        if not params.get("prompt"):
            raise BackendError(f"job {job.id}: i2v needs params.prompt")
        payload: dict[str, Any] = {"prompt": params.pop("prompt")}
        if "first" in job.inputs:
            payload["image_url"] = encode(job.inputs["first"])
        if "last" in job.inputs:
            payload["end_image_url"] = encode(job.inputs["last"])
        extra = sorted(set(job.inputs) - {"first", "last"})
        if extra:
            raise BackendError(f"job {job.id}: H3 i2v takes inputs 'first'/'last' only, got {extra}")
        # A silently rewritten prompt cannot be reproduced; opt in explicitly.
        payload["prompt_expansion_mode"] = params.pop("prompt_expansion_mode", "disabled")
        allowed = {"duration", "resolution", "seed", "enable_safety_checker"}
        for key, value in params.items():
            if key not in allowed:
                raise BackendError(f"job {job.id}: param '{key}' is not accepted by H3 image-to-video")
            payload[key] = value
        duration = payload.get("duration", 5)
        if not isinstance(duration, int) or not 5 <= duration <= 15:
            raise BackendError(f"job {job.id}: H3 duration must be an integer 5-15 s; generate long and trim")
        return payload

    def _generic_payload(self, job: Job, encode: Encoder) -> dict[str, Any]:
        model = self._model(job)
        payload = dict(job.params.get("fal_args") or {})
        for name, field_name in (model.get("input_fields") or {}).items():
            if name in job.inputs:
                payload[field_name] = encode(job.inputs[name])
        return payload

    def payload(self, job: Job, encode: Encoder = data_uri) -> dict[str, Any]:
        adapter = str(self._model(job).get("adapter", "generic"))
        if adapter not in self.adapters:
            raise BackendError(f"unknown fal adapter '{adapter}'")
        return self.adapters[adapter](job, encode)

    def validate(self, job: Job, check_files: bool = True) -> list[str]:
        problems = super().validate(job, check_files)
        if job.task not in self.models:
            return problems + [f"no fal model configured for task '{job.task}'"]
        try:
            self.payload(job, encode=lambda path: path)  # input files are checked above; nothing is read here
        except BackendError as error:
            problems.append(str(error))
        return problems

    # ----- cost --------------------------------------------------------------
    def estimate_cost(self, job: Job) -> float | None:
        model = self.models.get(job.task) or {}
        price = model.get("price") or {}
        adapter = model.get("adapter", "generic")
        if "usd_per_request" in price:
            return float(price["usd_per_request"])
        if adapter == "qwen_image_edit" and "usd_per_megapixel" in price:
            megapixels = job.params.get("_megapixels")
            if megapixels is None:
                size = image_size(job.inputs.get("image", ""))
                megapixels = (size[0] * size[1] / 1e6) if size else 1.0
            count = int(job.params.get("num_images", 1))
            return round(float(price["usd_per_megapixel"]) * float(megapixels) * count, 4)
        if adapter == "h3_i2v" and "usd_per_second" in price:
            resolution = str(job.params.get("resolution", "2K"))
            per_second = (price["usd_per_second"] or {}).get(resolution)
            if per_second is None:
                return None
            return round(float(per_second) * int(job.params.get("duration", 5)), 4)
        return None

    # ----- run -----------------------------------------------------------------
    def _auth(self) -> dict[str, str]:
        key = os.environ.get(self.key_env)
        if not key:
            raise BackendError(f"environment variable {self.key_env} is not set")
        return {"Authorization": f"Key {key}"}

    def _queue_url(self, url: Any, what: str) -> str:
        url = str(url)
        if not net.same_origin(url, self.queue_url):
            raise BackendError(f"refusing to send the API key to {what} {url}: it is not on {self.queue_url}")
        return url

    def run(
        self,
        job: Job,
        out_dir: str,
        *,
        resume: dict[str, Any] | None = None,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> Result:
        started = time.monotonic()
        model = self._model(job)
        endpoint = str(model["endpoint"]).strip("/")
        auth = self._auth()
        if resume:
            request_id = str(resume["request_id"])
            status_url = self._queue_url(resume["status_url"], "status URL")
            response_url = self._queue_url(resume["response_url"], "response URL")
            requested_seed = resume.get("seed")
        else:
            body = self.payload(job)
            submitted = net.request_json("POST", f"{self.queue_url}/{endpoint}", headers=auth, body=body)
            if not (submitted.get("request_id") and submitted.get("status_url") and submitted.get("response_url")):
                raise BackendError(f"unexpected submit response: {submitted}")
            request_id = str(submitted["request_id"])
            status_url = self._queue_url(submitted["status_url"], "status URL")
            response_url = self._queue_url(submitted["response_url"], "response URL")
            requested_seed = body.get("seed")
            if checkpoint:
                checkpoint(
                    {"request_id": request_id, "status_url": status_url, "response_url": response_url, "seed": requested_seed}
                )

        deadline = time.monotonic() + self.timeout
        while True:
            try:
                status = net.request_json("GET", status_url, headers=auth)
            except BackendError as error:
                if error.http_status in (404, 410):
                    raise RemoteJobFailed(f"fal no longer knows request {request_id}: {error}") from error
                raise
            if status.get("status") == "COMPLETED":
                if status.get("error"):
                    raise RemoteJobFailed(f"fal request {request_id} failed: {status['error']}")
                break
            if time.monotonic() > deadline:
                raise BackendError(f"timed out waiting for fal request {request_id}")
            time.sleep(self.poll_interval)

        try:
            response = net.request_json("GET", response_url, headers=auth)
        except BackendError as error:
            if error.http_status in (400, 404, 410, 422):
                raise RemoteJobFailed(f"fal request {request_id} has no usable result: {error}") from error
            raise
        urls = collect_urls(response)
        if not urls:
            raise RemoteJobFailed(f"fal request {request_id} returned no file URLs")
        os.makedirs(out_dir, exist_ok=True)
        files = []
        for index, url in enumerate(urls):
            ext = os.path.splitext(url.split("?", 1)[0])[1] or ".bin"
            files.append(net.download(url, os.path.join(out_dir, f"out_{index:02d}{ext}")))
        seed = response.get("seed") if isinstance(response.get("seed"), int) else requested_seed
        return Result(
            files=files,
            seed=seed if isinstance(seed, int) else None,
            request_id=request_id,
            cost_usd=self.estimate_cost(job),
            elapsed_s=round(time.monotonic() - started, 2),
            endpoint=endpoint,
            extra={"expanded_prompt": response.get("expanded_prompt")} if "expanded_prompt" in response else {},
        )
