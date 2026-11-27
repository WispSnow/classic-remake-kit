---
name: genai-backend
description: Run AI image/video generation for a remake workbench through a pluggable backend — local ComfyUI, a rented GPU running the same ComfyUI workflows, a ComfyUI-compatible host, or hosted model APIs such as fal — with resumable batches, provenance sidecars, budget caps and capability checks. Use when choosing where generation runs, when someone has no local GPU/ComfyUI, or when running a batch of repaint/video jobs. 生成后端、没有本地显卡、云平台、租用 GPU、ComfyUI、fal、批量生成、预算。
---

# 生成后端：本地、租用、托管、API

这个 skill 回答一个问题：工作台里的重绘、补间、外扩这些生成任务**在哪里跑、怎么跑才可复查**。
增强本身的方法（提案、小样、审阅、集成）在 `remake-enhance`；这里只管生成这一步。

## 先拆依赖：真正需要 GPU 的很少

| 步骤 | 典型工具 | 在哪跑 |
| --- | --- | --- |
| 音乐改编 | Suno 网页 | 本来就在云端（用户手动） |
| 语音 | MiniMax、ElevenLabs 等 TTS API | 本来就在云端 |
| 语音识别筛查 | whisper（whisper.cpp） | 本机 CPU 即可 |
| 插帧 | RIFE（rife-ncnn-vulkan 有 macOS 版） | 本机即可 |
| 小面积修补 | LaMa（如 IOPaint） | 本机 CPU／MPS，量小时可行 |
| **静帧重绘、外扩、视频生成** | Qwen-Image-Edit、FLUX Fill、图生视频模型 | **需要 GPU：本地或云** |

所以“没有本地 ComfyUI”只影响最后一行，换一个后端即可，方法不变。

## 四档后端

| 档 | 是什么 | 保真度 | 适合 |
| --- | --- | --- | --- |
| A | 租 GPU，跑同一套 ComfyUI 和工作流 | 与本地相同：同一份 API 格式工作流、自定义节点、种子 | **默认推荐**；需要节点级控制的配方 |
| B | 托管 ComfyUI（Comfy Cloud 或兼容主机） | 高，取决于节点支持 | 不想维护机器，且所需节点在平台支持范围内 |
| C | 托管模型 API（fal 等） | 中：只暴露常用参数 | 小样、静帧、首尾帧视频 |
| D | 闭源商用 API | 画质可能更高，种子和版本不可控 | 选型 A/B |

为什么默认 A：最有价值的配方依赖节点级控制——把每张原版帧钉在它的起始 tick（中间关键帧），
用“接续前段＋尾端锚定”做循环桥（运动上下文）。托管 API 通常只给首帧／尾帧。A 是唯一不用改配方的路线，
工作台只换一个地址。细节见 `references/backends.md`。

## 快速开始

脚本都在本 skill 目录（加载时显示的 Base directory）的 `scripts/` 下，只依赖 Python 3 标准库。

1. 复制 `templates/genai.example.json` 为工作台里的 `genai.json`，填后端；
   复制 `templates/jobs.example.json` 改成自己的任务。`remake-enhance` 的 `workbench_init.py` 会自动复制这两份。
2. 看能力矩阵：哪个后端能跑哪个任务
   `python3 <base>/scripts/run_jobs.py caps --config genai.json --jobs jobs.json`
3. 探测连接（不生成）：`python3 <base>/scripts/run_jobs.py check --config genai.json --backend rented`
4. 先演练、看估价：
   `python3 <base>/scripts/run_jobs.py run --config genai.json --jobs jobs.json --out runs --dry-run --budget-usd 20`
   演练会检查输入文件、工作流和绑定，有问题的任务标 `invalid`，不提交。
5. 小样只跑一小组：加 `--only 'portrait/P-0*'`；全量前必须有 `remake-enhance` 在 E1 退出时落成文件的用户授权
   （授权范围与预算）。
6. 结果进 `runs/<job id>/`，每个目录带 `sidecar.json`；用 `remake-enhance` 的 `review_page.py` 做对照页。

`mock` 后端免费演练整条流程（路径、预算、续跑、审阅页），先用它把任务文件跑通。

## 任务与配置

- **任务（job）** 只描述要什么：`id`、`task`（`image_edit`／`i2v`／`graph`）、`inputs`（名字→文件）、
  `params`（提示词、种子、时长……，`_` 开头的是备注）、`requires`（必需能力）。同一份任务文件可以换后端跑。
- **配置** 描述怎么跑：ComfyUI 后端把任务名映射到工作流模板和绑定表（`"prompt": "6.text"`），
  fal 后端把任务名映射到端点和适配器。`rented` 可以 `templates_from: "local"` 直接复用本地模板。
- 能力词表与缺能力时的降级做法见 `references/capabilities.md`；`run` 遇到缺能力会跳过并打印降级建议。
- 某个后端用不到的参数（例如只有托管端点才认的 `resolution`），在它的绑定表里写 `null`：接受并忽略，
  任务文件不用为不同后端分叉。
- 任务 ID 决定输出目录。两个 ID 落到同一目录（只差空格／符号或大小写），或一个在另一个的目录里
  （`hero` 与 `hero/idle`），读任务文件时就报错。

## 续跑与花费

- 提供方接受请求后，请求号立刻记进 `runs/_state/`。之后下载或网络失败，下次运行接着取这一单，不重新提交、
  不再计费；提供方报告失败或已经不认得这单（例如 ComfyUI 重启），才重新提交。
- 新一轮先写进 `runs/_partial/`，成功后才替换正式目录；新配方失败时，旧结果原地不动。
- 预算按“本次运行新提交的估价”累计：已被接受、随后失败的请求照样计入；续取不计。设了预算而估不出价格的任务
  （配置里没有价格或 `expected_s`）标 `unknown-cost`，不运行。
- 同一个输出目录同一时间只允许一个运行（`runs/_state/run.lock`）；进程意外退出留下的锁，同一台机器上会自动接管。

## 不可违反的规则

1. **密钥不进文件。** 配置里只写环境变量名（`key_env`、`headers_env`）；旁注自动去掉疑似密钥的字段。
2. **密钥不发给存储主机。** 结果文件的 CDN／签名链接一律不带鉴权头下载；重定向到另一个源时，脚本会去掉
   鉴权头；fal 的状态与结果地址不在队列主机上就拒绝发送密钥。
3. **先演练再花钱。** 全量前 `--dry-run` 看估价，设 `--budget-usd` 上限；价格写在配置里并标核实日期，过期就重查。
4. **成品就是真值。** 托管模型可能悄悄更新，固定种子也不保证将来能复现；接受的结果连同旁注归档，
   不靠“以后再跑一遍”。配方变了，新结果成功后旧结果移到 `_superseded/`，不覆盖。
5. **上传原版素材前读条款。** 平台是否拿输入训练、保留多久；模型许可（含地域条款）跟着输出走，
   不因为在云端跑就消失。见 `references/cloud-safety.md`。
6. **自动指标只筛查。** 后端换了，审阅标准不变：人看过才算数。

## 参考资料

| 需要 | 读 |
| --- | --- |
| 选后端、租 GPU 的步骤、Comfy Cloud 与 fal 的已核实事实、费用估算 | `references/backends.md` |
| 能力词表、本项目各配方需要什么、缺能力怎么降级 | `references/capabilities.md` |
| 版权、条款、许可、密钥、预算、网络 | `references/cloud-safety.md` |
| 导出 API 格式工作流、找节点 ID、写模板与绑定表、钉住节点和模型版本 | `references/comfyui-workflows.md` |

| 脚本 | 用途 |
| --- | --- |
| `scripts/run_jobs.py run/caps/check` | 批量运行（可续跑、旁注、预算）、能力矩阵、连接探测 |
| `scripts/genai/` | 后端实现：`comfyui.py`（本地／租用／兼容主机）、`fal.py`、`mock.py`、`runner.py` |
