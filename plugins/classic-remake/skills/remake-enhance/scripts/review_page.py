#!/usr/bin/env python3
"""Build a self-contained side-by-side review page: original vs candidates.

  python3 review_page.py --picks picks.json --out review/index.html

picks.json (paths relative to the folder that holds picks.json):
  {"title": "portrait round 3",
   "items": [{"id": "P-01", "original": "inputs/P-01.png",
              "candidates": [{"label": "s9001", "path": "runs/.../out_00.png"}],
              "note": "check the eye strip"}]}

Keys on the page: ←/→ previous/next item, 1–9 pick a candidate, 0 none is good
enough, R play every clip of the item exactly twice (seams show on the second
pass), S pause/resume. Choices and comments persist in this browser and export
as JSON for the workbench. Open the page over http (python3 -m http.server)
rather than file:// if your browser blocks local video.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys

PAGE ="""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ --bg: #f6f5f2; --fg: #1d1d1f; --muted: #6b6b70; --card: #ffffff; --line: #d9d7d0; --pick: #2f7d4f; --reject: #b3412e; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #141416; --fg: #ececee; --muted: #9a9aa2; --card: #1f1f23; --line: #34343a; --pick: #5cc287; --reject: #e0715f; }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg); font: 14px/1.5 system-ui, sans-serif; }}
header {{ position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; padding: 10px 16px; background: var(--card); border-bottom: 1px solid var(--line); }}
header h1 {{ font-size: 16px; margin: 0; }}
header .grow {{ flex: 1; }}
button {{ font: inherit; padding: 4px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--bg); color: var(--fg); cursor: pointer; }}
main {{ padding: 16px; }}
.meta {{ color: var(--muted); margin-bottom: 8px; }}
.grid {{ display: flex; flex-wrap: wrap; gap: 12px; }}
figure {{ margin: 0; padding: 8px; background: var(--card); border: 2px solid var(--line); border-radius: 8px; cursor: pointer; }}
figure.original {{ cursor: default; }}
figure.picked {{ border-color: var(--pick); }}
figure img, figure video {{ display: block; height: var(--h, 256px); width: auto; max-width: 100%; background: #000; }}
figure.original img {{ image-rendering: pixelated; }}
figcaption {{ margin-top: 6px; font-size: 13px; }}
.state-rejected .grid figure:not(.original) {{ opacity: .55; }}
.badge {{ display: inline-block; padding: 0 6px; border-radius: 4px; font-size: 12px; }}
.badge.pick {{ background: var(--pick); color: #fff; }}
.badge.reject {{ background: var(--reject); color: #fff; }}
textarea {{ width: 100%; min-height: 56px; margin-top: 12px; font: inherit; background: var(--card); color: var(--fg); border: 1px solid var(--line); border-radius: 6px; padding: 6px; }}
.help {{ color: var(--muted); font-size: 12px; }}
@media (max-width: 600px) {{ figure img, figure video {{ height: auto; width: 100%; }} }}
</style>
</head>
<body>
<header>
  <h1>{title}</h1>
  <span id="pos" class="meta"></span>
  <span class="grow"></span>
  <label class="help">高度 <input id="height" type="range" min="128" max="768" step="32" value="256"></label>
  <button id="prev">←</button><button id="next">→</button>
  <button id="twice">R 播两遍</button>
  <button id="export">导出 JSON</button>
</header>
<main id="main"></main>
<p class="help" style="padding: 0 16px 16px">←/→ 切换条目 · 1–9 选候选 · 0 都不合格 · R 每段播放两遍 · S 暂停／继续。选择保存在本浏览器，导出后交给工作台。</p>
<script id="data" type="application/json">{data}</script>
<script>
(() => {{
  const data = JSON.parse(document.getElementById("data").textContent);
  const key = "review:" + data.title;
  let state = {{}};
  try {{ state = JSON.parse(localStorage.getItem(key) || "{{}}"); }} catch (e) {{ state = {{}}; }}
  const save = () => {{ try {{ localStorage.setItem(key, JSON.stringify(state)); }} catch (e) {{}} }};
  let index = 0;
  const main = document.getElementById("main");
  const isVideo = (path) => /\\.(mp4|webm|mov|m4v)$/i.test(path);
  const media = (path, cls) => {{
    const el = document.createElement(isVideo(path) ? "video" : "img");
    if (el.tagName === "VIDEO") {{ el.muted = true; el.loop = true; el.playsInline = true; el.autoplay = true; }}
    else {{ el.alt = path; el.loading = "lazy"; }}
    el.src = path;
    return el;
  }};
  const render = () => {{
    const item = data.items[index];
    const choice = state[item.id] || {{}};
    main.innerHTML = "";
    main.className = choice.rejected ? "state-rejected" : "";
    document.getElementById("pos").textContent = `${{index + 1}} / ${{data.items.length}} · ${{item.id}}`;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = item.note || "";
    if (choice.pick) meta.insertAdjacentHTML("beforeend", ` <span class="badge pick">已选 ${{choice.pick}}</span>`);
    if (choice.rejected) meta.insertAdjacentHTML("beforeend", ` <span class="badge reject">都不合格</span>`);
    main.appendChild(meta);
    const grid = document.createElement("div");
    grid.className = "grid";
    const orig = document.createElement("figure");
    orig.className = "original";
    orig.appendChild(media(item.original));
    orig.insertAdjacentHTML("beforeend", "<figcaption>原版</figcaption>");
    grid.appendChild(orig);
    item.candidates.forEach((cand, i) => {{
      const fig = document.createElement("figure");
      if (choice.pick === cand.label) fig.classList.add("picked");
      fig.appendChild(media(cand.path));
      const cap = document.createElement("figcaption");
      cap.textContent = `${{i + 1}} · ${{cand.label}}`;
      fig.appendChild(cap);
      fig.addEventListener("click", () => choose(i));
      grid.appendChild(fig);
    }});
    main.appendChild(grid);
    const note = document.createElement("textarea");
    note.placeholder = "审阅意见（会一起导出）";
    note.value = choice.comment || "";
    note.addEventListener("input", () => {{ state[item.id] = {{ ...(state[item.id] || {{}}), comment: note.value }}; save(); }});
    main.appendChild(note);
  }};
  const choose = (i) => {{
    const item = data.items[index];
    const cand = item.candidates[i];
    if (!cand) return;
    state[item.id] = {{ ...(state[item.id] || {{}}), pick: cand.label, rejected: false }};
    save(); render();
  }};
  const reject = () => {{
    const item = data.items[index];
    state[item.id] = {{ ...(state[item.id] || {{}}), pick: null, rejected: true }};
    save(); render();
  }};
  const go = (delta) => {{ index = (index + delta + data.items.length) % data.items.length; render(); }};
  const playTwice = () => {{
    main.querySelectorAll("video").forEach((v) => {{
      let passes = 0;
      v.loop = false; v.currentTime = 0;
      v.onended = () => {{ passes += 1; if (passes < 2) {{ v.currentTime = 0; v.play(); }} else {{ v.onended = null; v.loop = true; }} }};
      v.play();
    }});
  }};
  const toggle = () => {{
    const videos = [...main.querySelectorAll("video")];
    const paused = videos.some((v) => !v.paused);
    videos.forEach((v) => (paused ? v.pause() : v.play()));
  }};
  const exportJson = () => {{
    const out = {{ title: data.title, exported_at: new Date().toISOString(), choices: state }};
    const blob = new Blob([JSON.stringify(out, null, 2)], {{ type: "application/json" }});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "review-choices.json";
    a.click();
    URL.revokeObjectURL(a.href);
  }};
  document.getElementById("prev").onclick = () => go(-1);
  document.getElementById("next").onclick = () => go(1);
  document.getElementById("twice").onclick = playTwice;
  document.getElementById("export").onclick = exportJson;
  document.getElementById("height").oninput = (e) => document.documentElement.style.setProperty("--h", e.target.value + "px");
  document.addEventListener("keydown", (e) => {{
    if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
    if (e.key === "ArrowLeft") go(-1);
    else if (e.key === "ArrowRight") go(1);
    else if (e.key === "0") reject();
    else if (/^[1-9]$/.test(e.key)) choose(Number(e.key) - 1);
    else if (e.key === "r" || e.key === "R") playTwice();
    else if (e.key === "s" || e.key === "S") toggle();
  }});
  if (data.items.length) render(); else main.textContent = "picks.json 里还没有条目。";
}})();
</script>
</body>
</html>
"""


def build(picks_path: str, out_path: str) -> dict:
    with open(picks_path, encoding="utf-8") as handle:
        picks = json.load(handle)
    base = os.path.dirname(os.path.abspath(picks_path))
    out_dir = os.path.dirname(os.path.abspath(out_path))
    missing: list[str] = []

    def rel(path: str) -> str:
        absolute = path if os.path.isabs(path) else os.path.join(base, path)
        if not os.path.exists(absolute):
            missing.append(path)
        return os.path.relpath(absolute, out_dir).replace(os.sep, "/")

    items = []
    ids = set()
    for item in picks.get("items", []):
        if item["id"] in ids:
            raise SystemExit(f"review_page: duplicate item id {item['id']!r}")
        ids.add(item["id"])
        items.append(
            {
                "id": str(item["id"]),
                "note": str(item.get("note", "")),
                "original": rel(item["original"]),
                "candidates": [
                    {"label": str(c.get("label") or f"#{i + 1}"), "path": rel(c["path"])}
                    for i, c in enumerate(item.get("candidates", []))
                ],
            }
        )
    data = {"title": str(picks.get("title") or "review"), "items": items}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(PAGE.format(title=html.escape(data["title"]), data=payload))
    return {"items": len(items), "missing": missing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a side-by-side review page")
    parser.add_argument("--picks", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    result = build(args.picks, args.out)
    print(f"wrote {args.out}: {result['items']} item(s)")
    for path in result["missing"]:
        print(f"  missing file: {path}", file=sys.stderr)
    return 1 if result["missing"] else 0


if __name__ == "__main__":
    sys.exit(main())
