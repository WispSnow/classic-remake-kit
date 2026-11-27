"""Tests for the genai backends against in-process fake servers (no network, no GPU)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "plugins", "classic-remake", "skills", "genai-backend", "scripts"))

from genai import Job, load_config, load_jobs, make_backend, run_jobs  # noqa: E402
from genai.cli import main as cli_main  # noqa: E402
from genai.mock import MockBackend, write_png  # noqa: E402


class FakeServer:
    """Run a handler class on 127.0.0.1:<random port> for the duration of a test."""

    def __init__(self, handler: type[BaseHTTPRequestHandler]) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.state = {"calls": [], "history_polls": 0, "status_polls": 0}  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def state(self) -> dict:
        return self.server.state  # type: ignore[attr-defined]

    def __enter__(self) -> "FakeServer":
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # silence test output
        pass

    def send_json(self, payload: object, code: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length", "0")))


class FakeComfy(QuietHandler):
    def do_POST(self) -> None:
        state = self.server.state  # type: ignore[attr-defined]
        data = self.body()
        if self.path == "/upload/image":
            name = re.search(rb'filename="([^"]+)"', data).group(1).decode()
            state["calls"].append(("upload", name))
            self.send_json({"name": name, "subfolder": "", "type": "input"})
        elif self.path == "/prompt":
            payload = json.loads(data)
            state["calls"].append(("prompt", payload["prompt"]))
            self.send_json({"prompt_id": f"p{len(state['calls'])}", "number": 1, "node_errors": {}})
        else:
            self.send_json({"error": "not found"}, 404)

    def do_GET(self) -> None:
        state = self.server.state  # type: ignore[attr-defined]
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/history/"):
            prompt_id = parsed.path.rsplit("/", 1)[1]
            state["history_polls"] += 1
            if state["history_polls"] % 2 == 1:
                self.send_json({})  # first poll: still running
                return
            self.send_json(
                {
                    prompt_id: {
                        "outputs": {
                            "9": {
                                "images": [
                                    {"filename": "ComfyUI_00001_.png", "subfolder": "", "type": "output"},
                                    {"filename": "preview.png", "subfolder": "", "type": "temp"},
                                ]
                            }
                        },
                        "status": {"status_str": "success", "completed": True},
                    }
                }
            )
        elif parsed.path == "/view":
            query = urllib.parse.parse_qs(parsed.query)
            state["calls"].append(("view", query["filename"][0]))
            self.send_bytes(b"OUT:" + query["filename"][0].encode())
        elif parsed.path == "/system_stats":
            self.send_json({"devices": [{"name": "fake-gpu"}]})
        else:
            self.send_json({"error": "not found"}, 404)


class FakeFal(QuietHandler):
    def do_POST(self) -> None:
        state = self.server.state  # type: ignore[attr-defined]
        payload = json.loads(self.body())
        state["calls"].append(("submit", self.path, self.headers.get("Authorization"), payload))
        base = f"http://{self.headers['Host']}"
        self.send_json(
            {
                "request_id": "r1",
                "status_url": f"{base}/requests/r1/status",
                "response_url": f"{base}/requests/r1",
                "cancel_url": f"{base}/requests/r1/cancel",
            }
        )

    def do_GET(self) -> None:
        state = self.server.state  # type: ignore[attr-defined]
        base = f"http://{self.headers['Host']}"
        if self.path == "/requests/r1/status":
            state["status_polls"] += 1
            self.send_json({"status": "IN_QUEUE" if state["status_polls"] == 1 else "COMPLETED", "request_id": "r1"})
        elif self.path == "/requests/r1":
            if state.get("video"):
                self.send_json({"video": {"url": f"{base}/files/clip.mp4"}})
            else:
                self.send_json({"images": [{"url": f"{base}/files/a.png", "width": 16, "height": 16}], "seed": 123})
        elif self.path.startswith("/files/"):
            state["calls"].append(("cdn", self.path, self.headers.get("Authorization")))
            self.send_bytes(b"FILE")
        else:
            self.send_json({"error": "not found"}, 404)


def write_graph(path: str) -> None:
    graph = {
        "3": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 20}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "ComfyUI"}},
        "10": {"class_type": "LoadImage", "inputs": {"image": "placeholder.png"}},
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(graph, handle)


def silent(*_args: object) -> None:
    pass


class ComfyUITests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        write_graph(os.path.join(self.dir, "edit_api.json"))
        self.image = write_png(os.path.join(self.dir, "in.png"), 4, 4, (10, 20, 30))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def backend(self, url: str):
        config_path = os.path.join(self.dir, "genai.json")
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "backends": {
                        "local": {
                            "type": "comfyui",
                            "base_url": url,
                            "poll_interval_s": 0.01,
                            "templates": {
                                "image_edit": {
                                    "graph": "edit_api.json",
                                    "bind": {"prompt": "6.text", "seed": "3.seed", "image": "10.image"},
                                    "outputs": ["9"],
                                    "provides": ["image_edit"],
                                }
                            },
                        },
                        "rented": {"type": "comfyui", "base_url": url, "templates_from": "local", "poll_interval_s": 0.01},
                    }
                },
                handle,
            )
        return load_config(config_path)

    def job(self, prompt: str = "repaint", **params: object) -> Job:
        return Job(
            id="portrait/P 01/still",
            task="image_edit",
            inputs={"image": self.image},
            params={"prompt": prompt, "seed": 42, "_why": "test", **params},
            requires=["image_edit"],
        )

    def test_runs_binds_downloads_and_writes_sidecar(self) -> None:
        with FakeServer(FakeComfy) as server:
            backend = make_backend(self.backend(server.url), "local")
            out = os.path.join(self.dir, "runs")
            summary = run_jobs([self.job()], backend, out, echo=silent)
            self.assertEqual([o.status for o in summary.outcomes], ["done"])
            prompts = [call[1] for call in server.state["calls"] if call[0] == "prompt"]
            self.assertEqual(prompts[0]["6"]["inputs"]["text"], "repaint")
            self.assertEqual(prompts[0]["3"]["inputs"]["seed"], 42)
            uploaded = [call[1] for call in server.state["calls"] if call[0] == "upload"][0]
            self.assertEqual(prompts[0]["10"]["inputs"]["image"], uploaded)
            views = [call[1] for call in server.state["calls"] if call[0] == "view"]
            self.assertEqual(views, ["ComfyUI_00001_.png"], "temp previews must be skipped")
            job_dir = os.path.join(out, "portrait", "P_01", "still")
            with open(os.path.join(job_dir, "sidecar.json"), encoding="utf-8") as handle:
                meta = json.load(handle)
            self.assertEqual(meta["seed"], 42)
            self.assertEqual(meta["notes"], {"_why": "test"})
            self.assertNotIn("_why", meta["params"])
            self.assertEqual(len(meta["outputs"]), 1)
            self.assertTrue(os.path.exists(os.path.join(job_dir, meta["outputs"][0]["file"])))

    def test_rerun_is_cached_and_changed_recipe_is_archived(self) -> None:
        with FakeServer(FakeComfy) as server:
            backend = make_backend(self.backend(server.url), "local")
            out = os.path.join(self.dir, "runs")
            run_jobs([self.job()], backend, out, echo=silent)
            second = run_jobs([self.job(_why="note changes do not rerun")], backend, out, echo=silent)
            self.assertEqual(second.outcomes[0].status, "cached")
            self.assertEqual(sum(1 for c in server.state["calls"] if c[0] == "prompt"), 1)
            third = run_jobs([self.job(prompt="repaint v2")], backend, out, echo=silent)
            self.assertEqual(third.outcomes[0].status, "done")
            superseded = os.path.join(out, "_superseded", "portrait", "P_01", "still")
            self.assertTrue(os.path.isdir(superseded) and os.listdir(superseded))

    def test_rented_backend_shares_templates_and_job_hash(self) -> None:
        with FakeServer(FakeComfy) as server:
            config = self.backend(server.url)
            out = os.path.join(self.dir, "runs")
            run_jobs([self.job()], make_backend(config, "local"), out, echo=silent)
            moved = run_jobs([self.job()], make_backend(config, "rented"), out, echo=silent)
            self.assertEqual(moved.outcomes[0].status, "cached", "same workflow on another box is the same recipe")

    def test_unbound_param_fails_loudly(self) -> None:
        with FakeServer(FakeComfy) as server:
            backend = make_backend(self.backend(server.url), "local")
            summary = run_jobs([self.job(steps=8)], backend, os.path.join(self.dir, "runs"), echo=silent)
            self.assertEqual(summary.outcomes[0].status, "failed")
            self.assertIn("param 'steps' has no binding", summary.outcomes[0].detail)

    def test_ui_format_workflow_is_rejected(self) -> None:
        with open(os.path.join(self.dir, "edit_api.json"), "w", encoding="utf-8") as handle:
            json.dump({"nodes": [], "links": []}, handle)
        with FakeServer(FakeComfy) as server:
            backend = make_backend(self.backend(server.url), "local")
            summary = run_jobs([self.job()], backend, os.path.join(self.dir, "runs"), echo=silent)
            self.assertIn("API-format", summary.outcomes[0].detail)

    def test_check_command(self) -> None:
        with FakeServer(FakeComfy) as server:
            self.backend(server.url)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = cli_main(["check", "--config", os.path.join(self.dir, "genai.json"), "--backend", "local"])
            self.assertEqual(code, 0)
            self.assertIn("fake-gpu", buffer.getvalue())


class FalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.image = write_png(os.path.join(self.dir, "in.png"), 16, 16, (1, 2, 3))
        os.environ["FAL_TEST_KEY"] = "testkey"

    def tearDown(self) -> None:
        os.environ.pop("FAL_TEST_KEY", None)
        self.tmp.cleanup()

    def backend(self, url: str):
        return make_backend(
            {
                "backends": {
                    "fal": {
                        "type": "fal",
                        "queue_url": url,
                        "key_env": "FAL_TEST_KEY",
                        "poll_interval_s": 0.01,
                        "models": {
                            "image_edit": {
                                "endpoint": "fal-ai/qwen-image-edit-2511",
                                "adapter": "qwen_image_edit",
                                "price": {"usd_per_megapixel": 0.03},
                            },
                            "i2v": {
                                "endpoint": "minimax/h3/image-to-video",
                                "adapter": "h3_i2v",
                                "price": {"usd_per_second": {"768P": 0.06}},
                            },
                        },
                    }
                }
            }
        )

    def test_image_edit_payload_auth_and_download(self) -> None:
        with FakeServer(FakeFal) as server:
            backend = self.backend(server.url)
            job = Job(
                id="still/a",
                task="image_edit",
                inputs={"image": self.image, "ref": self.image},
                params={"prompt": "repaint", "seed": 5, "steps": 20, "_megapixels": 1.0},
            )
            self.assertEqual(backend.estimate_cost(job), 0.03)
            summary = run_jobs([job], backend, os.path.join(self.dir, "runs"), echo=silent)
            self.assertEqual(summary.outcomes[0].status, "done")
            submit = [c for c in server.state["calls"] if c[0] == "submit"][0]
            self.assertEqual(submit[1], "/fal-ai/qwen-image-edit-2511")
            self.assertEqual(submit[2], "Key testkey")
            payload = submit[3]
            self.assertEqual(len(payload["image_urls"]), 2)
            self.assertTrue(payload["image_urls"][0].startswith("data:image/png;base64,"))
            self.assertEqual(payload["num_inference_steps"], 20)
            self.assertNotIn("_megapixels", payload)
            cdn = [c for c in server.state["calls"] if c[0] == "cdn"][0]
            self.assertIsNone(cdn[2], "the API key must not be sent to the file host")
            with open(os.path.join(self.dir, "runs", "still", "a", "sidecar.json"), encoding="utf-8") as handle:
                meta = json.load(handle)
            self.assertEqual(meta["seed"], 123)
            self.assertNotIn("testkey", json.dumps(meta))

    def test_h3_first_last_payload_and_duration_rule(self) -> None:
        with FakeServer(FakeFal) as server:
            server.state["video"] = True
            backend = self.backend(server.url)
            good = Job(
                id="idle/a",
                task="i2v",
                inputs={"first": self.image, "last": self.image},
                params={"prompt": "breathe", "duration": 5, "resolution": "768P", "seed": 9},
                requires=["i2v_first_last"],
            )
            self.assertAlmostEqual(backend.estimate_cost(good), 0.3)
            short = Job(id="idle/b", task="i2v", inputs={"first": self.image}, params={"prompt": "x", "duration": 3})
            summary = run_jobs([good, short], backend, os.path.join(self.dir, "runs"), echo=silent)
            self.assertEqual([o.status for o in summary.outcomes], ["done", "failed"])
            payload = [c for c in server.state["calls"] if c[0] == "submit"][0][3]
            self.assertIn("image_url", payload)
            self.assertIn("end_image_url", payload)
            self.assertEqual(payload["prompt_expansion_mode"], "disabled")
            self.assertTrue(os.path.exists(os.path.join(self.dir, "runs", "idle", "a", "out_00.mp4")))

    def test_missing_capability_is_skipped_with_a_degradation_hint(self) -> None:
        backend = self.backend("http://127.0.0.1:9")
        job = Job(id="fx/a", task="i2v", inputs={"first": self.image}, params={"prompt": "x"}, requires=["i2v_mid_keyframes"])
        summary = run_jobs([job], backend, os.path.join(self.dir, "runs"), echo=silent)
        self.assertEqual(summary.outcomes[0].status, "missing-capability")
        self.assertIn("按相邻关键帧切段", summary.outcomes[0].detail)

    def test_missing_key_fails_without_leaking(self) -> None:
        os.environ.pop("FAL_TEST_KEY", None)
        backend = self.backend("http://127.0.0.1:9")
        job = Job(id="still/b", task="image_edit", inputs={"image": self.image}, params={"prompt": "x"})
        summary = run_jobs([job], backend, os.path.join(self.dir, "runs"), echo=silent)
        self.assertEqual(summary.outcomes[0].status, "failed")
        self.assertIn("FAL_TEST_KEY is not set", summary.outcomes[0].detail)


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_budget_cap_and_dry_run(self) -> None:
        backend = MockBackend({"cost_per_job_usd": 1.0})
        jobs = [Job(id=f"j{i}", task="image_edit") for i in range(5)]
        plan = run_jobs(jobs, backend, os.path.join(self.dir, "plan"), budget_usd=2.5, dry_run=True, echo=silent)
        self.assertEqual([o.status for o in plan.outcomes], ["planned", "planned", "over-budget", "over-budget", "over-budget"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "plan", "j0")))
        real = run_jobs(jobs, backend, os.path.join(self.dir, "runs"), budget_usd=2.5, echo=silent)
        self.assertEqual(real.count("done"), 2)
        self.assertEqual(real.count("over-budget"), 3)
        self.assertAlmostEqual(real.spent_usd, 2.0)

    def test_failure_does_not_stop_the_batch(self) -> None:
        backend = MockBackend({"fail_ids": ["b"]})
        jobs = [Job(id=name, task="image_edit") for name in ("a", "b", "c")]
        summary = run_jobs(jobs, backend, os.path.join(self.dir, "runs"), echo=silent)
        self.assertEqual([o.status for o in summary.outcomes], ["done", "failed", "done"])
        with open(os.path.join(self.dir, "runs", "runs.jsonl"), encoding="utf-8") as handle:
            self.assertEqual(len(handle.readlines()), 3)

    def test_jobs_file_validation(self) -> None:
        path = os.path.join(self.dir, "jobs.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"jobs": [{"id": "a", "task": "x"}, {"id": "a", "task": "x"}]}, handle)
        with self.assertRaisesRegex(ValueError, "duplicate job ids"):
            load_jobs(path)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump([{"id": "a", "task": "x", "requires": ["telepathy"]}], handle)
        with self.assertRaisesRegex(ValueError, "unknown capabilities"):
            load_jobs(path)

    def test_example_config_and_jobs_load(self) -> None:
        templates = os.path.join(ROOT, "plugins", "classic-remake", "skills", "genai-backend", "templates")
        config = load_config(os.path.join(templates, "genai.example.json"))
        self.assertEqual(config["backends"]["rented"]["templates"], config["backends"]["local"]["templates"])
        jobs = load_jobs(os.path.join(templates, "jobs.example.json"))
        self.assertEqual(len(jobs), 3)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = cli_main(
                ["caps", "--config", os.path.join(templates, "genai.example.json"), "--jobs", os.path.join(templates, "jobs.example.json")]
            )
        self.assertEqual(code, 0)
        lines = {line.split(":")[0]: line for line in buffer.getvalue().splitlines() if line.startswith(("portrait/", "fx/"))}
        self.assertNotIn("fal", lines["fx/fire-1/clip/s7001"], "fal cannot pin mid keyframes")
        self.assertIn("fal", lines["portrait/P-01/idle/s9101"])


if __name__ == "__main__":
    unittest.main()
