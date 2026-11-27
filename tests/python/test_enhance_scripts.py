"""Tests for remake-enhance scripts: loop_check, review_page, workbench_init."""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "plugins", "classic-remake", "skills", "remake-enhance", "scripts")
sys.path.insert(0, SCRIPTS)

import loop_check  # noqa: E402
import review_page  # noqa: E402
import workbench_init  # noqa: E402

SIZE = 64


def frame_with_square(cx: float, cy: float, value: int = 255) -> bytes:
    pixels = bytearray(SIZE * SIZE)
    for y in range(int(cy) - 4, int(cy) + 4):
        for x in range(int(cx) - 4, int(cx) + 4):
            if 0 <= x < SIZE and 0 <= y < SIZE:
                pixels[y * SIZE + x] = value
    return bytes(pixels)


def circle_loop(n: int = 48) -> list[bytes]:
    return [
        frame_with_square(32 + 16 * math.cos(2 * math.pi * i / n), 32 + 16 * math.sin(2 * math.pi * i / n))
        for i in range(n)
    ]


class LoopCheckTests(unittest.TestCase):
    def test_smooth_loop_has_no_warnings(self) -> None:
        report = loop_check.analyse(circle_loop())
        self.assertEqual(report["stalls"], [])
        self.assertIsNone(report["jump"])
        self.assertEqual(report["flashes"], [])

    def test_pause_at_the_seam_is_a_stall(self) -> None:
        frames = circle_loop()
        frames += [frames[-1]] * 6
        report = loop_check.analyse(frames)
        self.assertTrue(report["stalls"])
        self.assertTrue(report["duplicates"])

    def test_single_bright_frame_is_a_flash(self) -> None:
        frames = circle_loop()
        frames[20] = bytes([255]) * (SIZE * SIZE)
        report = loop_check.analyse(frames)
        self.assertEqual([item["frame"] for item in report["flashes"]], [20])

    def test_non_cyclic_motion_jumps_at_the_seam(self) -> None:
        frames = [frame_with_square(8 + i, 32) for i in range(48)]
        report = loop_check.analyse(frames)
        self.assertIsNotNone(report["jump"])

    def test_every_other_frame_motion_uses_moving_median(self) -> None:
        frames = []
        for frame in circle_loop(24):
            frames += [frame, frame]
        report = loop_check.analyse(frames, wrap_window=0)
        self.assertEqual(len(report["duplicates"]), 24)
        self.assertGreater(report["median_step"], 0)
        self.assertEqual(report["flashes"], [])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_end_to_end_with_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "loop.mkv")
            frames = circle_loop()
            frames += [frames[-1]] * 6
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{SIZE}x{SIZE}", "-r", "24",
                 "-i", "-", "-c:v", "ffv1", path],
                input=b"".join(frames),
                check=True,
            )
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = loop_check.main([path])
            self.assertEqual(code, 1)
            self.assertIn("stall near seam", buffer.getvalue())


class ReviewPageTests(unittest.TestCase):
    def test_paths_are_rebased_and_missing_files_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "inputs"))
            os.makedirs(os.path.join(tmp, "runs", "a"))
            for name in ("inputs/a.png", "runs/a/out_00.png"):
                with open(os.path.join(tmp, name), "wb") as handle:
                    handle.write(b"x")
            picks = {
                "title": "round </script> 1",
                "items": [
                    {
                        "id": "a",
                        "original": "inputs/a.png",
                        "candidates": [{"label": "s1", "path": "runs/a/out_00.png"}, {"label": "s2", "path": "runs/a/missing.mp4"}],
                        "note": "eyes",
                    }
                ],
            }
            with open(os.path.join(tmp, "picks.json"), "w", encoding="utf-8") as handle:
                json.dump(picks, handle)
            out = os.path.join(tmp, "review", "index.html")
            result = review_page.build(os.path.join(tmp, "picks.json"), out)
            self.assertEqual(result["missing"], ["runs/a/missing.mp4"])
            with open(out, encoding="utf-8") as handle:
                page = handle.read()
            self.assertIn('"original": "../inputs/a.png"', page)
            self.assertNotIn("round </script>", page, "data must not close the script tag")
            self.assertIn("<title>round &lt;/script&gt; 1</title>", page)


class WorkbenchInitTests(unittest.TestCase):
    def test_creates_layout_and_never_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "tmp", "fx-hd")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                workbench_init.main([target, "--name", "fx-hd"])
            for folder in workbench_init.FOLDERS:
                self.assertTrue(os.path.isdir(os.path.join(target, folder)))
            self.assertTrue(os.path.exists(os.path.join(target, "genai.json")))
            with open(os.path.join(target, "plan.md"), "w", encoding="utf-8") as handle:
                handle.write("my notes")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                workbench_init.main([target, "--name", "fx-hd"])
            with open(os.path.join(target, "plan.md"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "my notes")

    def test_warns_when_not_git_ignored(self) -> None:
        if not shutil.which("git"):
            self.skipTest("git not installed")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = workbench_init.main([os.path.join(tmp, "work"), "--name", "w"])
            self.assertEqual(code, 1)
            self.assertIn("not git-ignored", err.getvalue())
            self.assertFalse(os.path.exists(os.path.join(tmp, "work")), "nothing is created before the check passes")
            # Ignoring only part of the workbench is not enough.
            with open(os.path.join(tmp, ".gitignore"), "w", encoding="utf-8") as handle:
                handle.write("work/plan.md\n")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                self.assertEqual(workbench_init.main([os.path.join(tmp, "work"), "--name", "w"]), 1)
            self.assertIn("runs/", err.getvalue())
            self.assertNotIn("plan.md", err.getvalue())
            with open(os.path.join(tmp, ".gitignore"), "w", encoding="utf-8") as handle:
                handle.write("work/\n")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(workbench_init.main([os.path.join(tmp, "work"), "--name", "w"]), 0)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "work", "runs")))

    def test_scaffolded_project_ignores_the_workbench_folder(self) -> None:
        if not shutil.which("git"):
            self.skipTest("git not installed")
        template = os.path.join(
            ROOT, "plugins", "classic-remake", "skills", "remake-bootstrap", "templates", "project", ".gitignore"
        )
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            shutil.copyfile(template, os.path.join(tmp, ".gitignore"))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = workbench_init.main([os.path.join(tmp, "tmp", "portrait-hd"), "--name", "portrait-hd"])
            self.assertEqual(code, 0, "the documented workbench location must be ignored by the scaffold")


if __name__ == "__main__":
    unittest.main()
