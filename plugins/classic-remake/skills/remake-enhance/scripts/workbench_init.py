#!/usr/bin/env python3
"""Create a generation workbench inside the project's git-ignored scratch area.

  python3 workbench_init.py tmp/portrait-hd --name portrait-hd

Creates tools/ runs/ review/ export/ archive/ inputs/ plus plan.md, picks.json,
README.md, and copies the genai-backend example config/jobs when found. Never
overwrites existing files. Warns when the folder is not ignored by git: raw
generations, review pages and paid outputs must not enter the repository.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import subprocess
import sys

FOLDERS = ["tools", "runs", "review", "export", "archive", "inputs"]

PLAN = """# {name} 工作台计划

> 这份计划是工作台的真值。改了路线、种子或挑选，就写在这里并注明日期。

## 1. 目标与锚
- 要增强的内容：
- 原版锚（原图路径与哈希、帧时间线、时长）：
- 不可改变的部分（画框、文字、时序、结算）：

## 2. 路线与小样
| 轮次 | 日期 | 路线 | 样本 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | {date} | | | |

## 3. 生成后端
- 后端（genai.json 里的名字）与理由：
- 需要的能力（requires）与降级方案：
- 预算上限：

## 4. 批量运行记录
| 日期 | 命令 | 任务数 | 花费／GPU 时长 | 备注 |
| --- | --- | --- | --- | --- |

## 5. 审阅记录
| 轮次 | 审阅页 | 用户意见 | 处理 |
| --- | --- | --- | --- |

## 6. 导出与集成
- 导出命令：
- 导入命令（generate-from-manifest / 项目生成器）：
- 资源清单：
"""

README = """# {name} 工作台

此目录不进 git。约定：
- `inputs/`  预处理后的输入（放大、去网点、字卡）
- `runs/`    run_jobs.py 的输出，每个任务一个目录，带 sidecar.json
- `review/`  审阅页（review_page.py 生成）
- `export/`  交付给项目生成器的文件与 manifest
- `archive/` 被替换的成品与挑选记录，按日期归档，不删除
- `tools/`   本工作台专用脚本
- `picks.json` 当前挑选（审阅页的输入）
"""


def git_ignored(path: str) -> bool | None:
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", path], cwd=os.path.dirname(os.path.abspath(path)) or ".", capture_output=True
        )
    except FileNotFoundError:
        return None
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    return None  # not a git repository


def write_once(path: str, content: str, created: list[str]) -> None:
    if os.path.exists(path):
        return
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    created.append(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a git-ignored generation workbench")
    parser.add_argument("dir")
    parser.add_argument("--name", required=True)
    args = parser.parse_args(argv)

    root = os.path.abspath(args.dir)
    created: list[str] = []
    for folder in FOLDERS:
        path = os.path.join(root, folder)
        if not os.path.isdir(path):
            os.makedirs(path)
            created.append(path + "/")
    date = _dt.date.today().isoformat()
    write_once(os.path.join(root, "plan.md"), PLAN.format(name=args.name, date=date), created)
    write_once(os.path.join(root, "README.md"), README.format(name=args.name), created)
    write_once(
        os.path.join(root, "picks.json"),
        json.dumps({"title": f"{args.name} review", "items": []}, ensure_ascii=False, indent=2) + "\n",
        created,
    )
    templates = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "genai-backend", "templates")
    for source, target in (("genai.example.json", "genai.json"), ("jobs.example.json", "jobs.example.json")):
        source_path = os.path.normpath(os.path.join(templates, source))
        target_path = os.path.join(root, target)
        if os.path.exists(source_path) and not os.path.exists(target_path):
            shutil.copyfile(source_path, target_path)
            created.append(target_path)

    for path in created:
        print(f"created {os.path.relpath(path)}")
    if not created:
        print("nothing to create; workbench already exists")
    ignored = git_ignored(os.path.join(root, "plan.md"))
    if ignored is False:
        print(
            f"WARNING: {os.path.relpath(root)} is not git-ignored. Add it (e.g. 'tmp/') to .gitignore "
            "before generating: raw outputs and paid results must stay out of the repository.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
