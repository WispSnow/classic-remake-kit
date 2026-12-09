# classic-remake-kit

把一款经典游戏做成现代重制版的方法，打包成 Claude Code 插件。方法分两轮：

- **第一轮“复刻”**：从原版取证出发，逐个系统和关卡走“证据 → 决定 → 合同 → 实现 → 验证 → 接受”，
  经垂直切片、共性能力收口、发布和版本化运营，走到 1.0；
- **第二轮“增强”**：在已经发布的忠实复刻上，加入原版没有的可选现代内容（改编音乐、语音、高清肖像／剧情画面／特效），
  默认原版、只换表现、原物一变就拒绝，由人逐轮审阅。

方法提炼自《天使帝国 II》Web 重制版（2026 年 7 月至 11 月，两轮）。各 skill 的 `references/case-study.md`
记录了那个项目的实际经过、数字和教训，只当示例。

> English summary: a Claude Code plugin with four skills for remaking classic games — project bootstrap,
> the round-1 evidence-to-acceptance loop, round-2 optional enhancement layers, and pluggable AI generation
> backends (local ComfyUI, a rented GPU running the same workflows, ComfyUI-compatible hosts, or hosted APIs
> such as fal). Docs are in Simplified Chinese; scripts need only the Python 3 standard library and Node.

## 四个 skill

| Skill | 什么时候用 | 带的工具 |
| --- | --- | --- |
| `remake-bootstrap` | 新开一个重制项目；或已有代码但原版事实、产品决定和实现混在一起 | `scaffold.mjs` 生成仓库骨架（不覆盖已有文件）；`check-contracts.mjs` 文档门禁（可接入已有项目）；`next-id.mjs` 跨 worktree 分配决定编号；`setup-worktree.sh` 模板 |
| `remake-slice` | 第一轮：规则、关卡、存档、AI、平衡、发布、1.0 门 | P0–P10 阶段、切片闭环、证据、规则集、架构、测试、多会话、DOS 取证等参考 |
| `remake-enhance` | 第二轮：可选现代内容的提案、小样、批量、审阅、导入、集成 | `workbench_init.py`、`review_page.py`、`loop_check.py`、`generate-from-manifest.example.mjs` |
| `genai-backend` | 决定生成在哪里跑；没有本地显卡或 ComfyUI；批量跑重绘／视频任务 | `run_jobs.py`：可续跑、旁注、预算上限、能力矩阵；后端 `comfyui`／`fal`／`mock` |

### 没有本地 ComfyUI 怎么办

真正需要 GPU 的只有静帧重绘、外扩和视频生成；音乐、语音本来就在云端，插帧、修补和语音识别本机就能跑。
`genai-backend` 把生成任务和后端分开，同一份任务文件可以换后端：

| 档 | 后端 | 说明 |
| --- | --- | --- |
| A | 租 GPU 跑同一套 ComfyUI（`comfyui`，经 SSH 隧道） | 默认推荐：工作流、自定义节点、种子与本地一致 |
| B | 托管 ComfyUI | 兼容标准端点的主机可直接用 `comfyui`；Comfy Cloud 的 API 不同，需另写适配器 |
| C | 托管模型 API（`fal`） | 已内置 Qwen-Image-Edit-2511 与 MiniMax H3 图生视频（字段与价格 2026-11-26 核实） |
| D | 闭源商用 API | 适合选型 A/B |

缺少某项能力（如中间关键帧、运动上下文）时，`run_jobs.py` 会跳过任务并给出降级做法。

## 安装

在 Claude Code 里：

```text
/plugin marketplace add WispSnow/classic-remake-kit
/plugin install classic-remake@classic-remake-kit
```

修改本插件时，把第一行换成本地克隆的路径，就能直接试用未发布的改动。

装好后 skill 会按描述自动触发，也可以直接点名，例如 `/classic-remake:remake-bootstrap`。

## 依赖

- Node.js 18 或更新（`scaffold.mjs`、`check-contracts.mjs`、`next-id.mjs`、清单生成器示例）；
- Git 与 bash（`next-id.mjs` 扫描 worktree 和分支、`setup-worktree.sh`；不在 Git 仓库里时 `next-id.mjs` 只读决定日志）；
- Python 3.10 或更新，只用标准库（工作台、审阅页、生成后端）；
- ffmpeg（仅 `loop_check.py`）；
- 使用云端后端时，对应平台的账号与 API key（只放环境变量）。

## 仓库结构

```text
.claude-plugin/marketplace.json      # 本仓库即一个插件市场
plugins/classic-remake/
  .claude-plugin/plugin.json
  skills/
    remake-bootstrap/  SKILL.md  references/  templates/project/  scripts/
    remake-slice/      SKILL.md  references/
    remake-enhance/    SKILL.md  references/  templates/  scripts/
    genai-backend/     SKILL.md  references/  templates/  scripts/genai/
tests/
  python/   # 生成后端（假服务器）、工作台脚本
  node/     # 骨架与门禁、清单生成器、插件文档自检（链接、frontmatter、隐私扫描）
```

## 开发与测试

```bash
python3 -m unittest discover -s tests/python
```

```bash
node --test tests/node/
```

```bash
claude plugin validate plugins/classic-remake
```

参考项目每发布一个版本就同步一次，节奏和同步记录见 [`MAINTAINING.md`](MAINTAINING.md)。

测试不联网、不需要 GPU：ComfyUI 和 fal 都用进程内的假服务器模拟。

## 注意

- 本仓库不含任何原版游戏素材；示例里的路径、哈希和 ID 都是虚构的。
- 云平台的接口、价格和条款变化很快：文中的已核实事实都标了日期，正式使用前请重新核实。
- 上传原版素材到第三方平台、使用生成模型之前，先读平台条款与模型许可（含地域条款），见
  [`cloud-safety.md`](plugins/classic-remake/skills/genai-backend/references/cloud-safety.md)。

## 许可

[MIT](LICENSE)。许可只覆盖本仓库的代码、文档和模板；用这套方法做出来的重制版里，原版游戏的素材、商标和音乐
仍归原权利人，生成模型与平台的输出另受各自许可和条款约束。
