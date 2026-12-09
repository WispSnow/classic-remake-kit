---
name: remake-enhance
description: >-
  Round 2 of a classic game remake: add optional modern layers on top of a faithful, shipped remake without
  breaking it — remixed or orchestral music, AI voice-over, HD animated portraits, HD cutscenes and title screens,
  HD map/battle effects, re-encoding — using a git-ignored workbench, pilots, automated screening, human review
  rounds, manifests pinned to original asset identity, and licence checks before batch generation.
  经典游戏重制版第二轮“增强”：交响改编、AI 语音、高清肖像／剧情画面／特效、工作台、人工审阅、许可核查、素材清单与可选层集成。
---

# 第二轮：增强

一款忠实复刻已经能玩、已经发布之后，用生成式 AI 加入原版没有的内容，又不破坏复刻本身。本 skill 给出
流程、不变量、工作台规范和集成模式；具体用哪个模型，按立项当时的质量、许可和成本重新选。

文中“本项目”指《天使帝国 II》Web 重制版第二轮（2026-10-26 至 2026-11-25），只当示例，见
[`references/case-study.md`](references/case-study.md)。

## 1. 先分类：这项改动属于第二轮吗

| 类别 | 例子 | 会不会改变结算 | 走哪条流程 |
| --- | --- | --- | --- |
| 复刻 | 原版规则、像素、音乐、对白节奏 | 本身就是原版 | 第一轮（`remake-slice`） |
| 修复与平衡 | 证据冲突修正、关卡平衡 | 会 | 第一轮 |
| 怀旧开关 | 让玩家切回原版结算的设置 | 会，切回原版 | 第一轮 |
| 现代便利 | 自动配置、小地图拖曳、删除存档槽 | 不会 | 产品决定，按普通功能做 |
| 增强内容 | 改编音乐、AI 语音、高清画面与特效 | 不会，只换表现 | **本 skill** |

同一项改动只归一类。两条线可以在时间上并行，但会改变结算的东西不能借“增强”的名义进来。

## 2. 进入门槛

五条缺一条，增强就会变成重写。开工前逐条确认：

1. 原版可达内容全部可玩，已经对外发布过一段时间，存档迁移链完整；
2. 模拟与表现分离已经实际验证过：动画速度、声音、跳过演出都不改变战果；
3. 资源清单、私有素材仓库、按关分包、下载进度和解码门已就绪，增强素材全走这条供应链；
4. 原版素材的证据身份机器可读：图集哈希、逐帧时间线、对白分页和文字、旁白时长；
5. 有调试中心和实验室，能不打战役就直接看到某段对白、某个特效、某段剧情。

## 3. 九条不变量

每项增强必须同时满足。细节和反例见 [`references/invariants.md`](references/invariants.md)。

1. **可选，默认原版。** 设备级偏好，玩家显式打开；不写进存档，不改变保存身份；多个入口只存一份。
2. **只换表现。** 不碰模拟、随机数、存档和动作提交时点；控制器照原版逐帧等待，余韵由表现层自己播完。
3. **原版为锚。** 关键画面落在原版时刻，总长与原版相同；原版的画框、标志、文字、点阵字保留原样。
4. **关着就不存在。** 关闭时一个请求都不发；打开后按关、按画面按需下载，不抢必需资源的带宽。
5. **失败可见地回退。** 以完整单元为粒度（一张插图、一次施法、一页语音、一条肖像），在单元开始时决定，
   失败只提示一次；绝不悄悄换成原版让玩家误以为是增强版。
6. **原物一变就拒绝。** 清单钉住依赖的原版身份（原图哈希、旁白时长、帧起点）；原版证据一变，生成器拒绝生成。
7. **工作台在仓库外。** 生成工具、原始结果、对照页和挑选记录放在 git 忽略的工作台；仓库只收生成器、
   生成的运行时代码和测试；成品只进私有素材包，素材包里的清单是真值。
8. **人是验收者。** 自动指标只筛掉明显的坏结果；用户逐轮看、逐轮听，做最终选择，每轮意见落成文件。
9. **许可先行，来源公开。** 全量生成前读完模型和平台条款；研究用途的模型不进生产；游戏内写明来源。

## 4. 生命周期 E0–E7

```text
Proposal → Pilot → Decide → Batch → Screen → Review → Import → Integrate → Verify → Ship → Refine
```

- **E0 提案：** 写评估——范围与不做的部分、路线比较、原版锚、默认值与开关、下载与回退、体积、耗时、
  许可与平台条款、验收方法。模板：[`templates/enhancement-proposal.md`](templates/enhancement-proposal.md)。
- **E1 小样：** 只做最小一组，目的是尽早否决路线；用户看过或听过、选定路线、授权批量才退出。
- **E2 批量：** 工作台按计划文件生成；可续跑，每个结果带旁注，每个单元两到三个候选。
- **E3 筛查：** 按媒体选指标，只排序和报警，不做最终判断。
- **E4 审阅：** 原版与增强版按游戏合成方式同尺寸并排；最弱的排最前；意见写成修改项，下一轮逐项回应。
- **E5 导入：** 工作台导出交付件，仓库生成器 `--import` 读入并写出运行时代码，再更新资源清单。
- **E6 集成与验证：** 按可选层模式接入；测关闭零请求、按需下载、失败回退、开关不改战果；画面类人工看截图，
  并在 Safari 等非主力浏览器复查合成。
- **E7 发布与复审：** 素材仓库先推，再发布游戏；发布说明写素材、体积、清单身份和来源；上线后一到两轮复审，
  内容稳定后统一重编码。

每步的进入／退出条件和验收清单见 [`references/lifecycle.md`](references/lifecycle.md)。

## 5. 人与 AI 的分工

用户是 Creative Director：选路线、选角、逐轮审阅、决定取消。AI 承担评估、工作台、批量、筛查和集成，
但不替用户做审美判断。本项目里 AI 写的音乐提示词不如用户写的，AI 也看不出数值正常的唇定位失败。

- 每轮审阅前把候选做成对照页，让用户在页面上选，选择结果写回 `picks.json`；
- 用户的一句话往往改变整条路线（例如“程序特效是降级”），收到后先更新评估和计划文件，再动工作台；
- 取消也是结果：在决定日志、路线图和状态表里留痕，清掉试做产物，避免以后被重复提出。

## 6. 生成走 `genai-backend`

图像重绘、外扩、视频补间这些需要 GPU 的生成步骤，统一通过同插件的 `genai-backend` skill 调用：
它定义后端接口、能力矩阵、旁注格式和预算上限，支持本地 ComfyUI、租用 GPU 上的 ComfyUI 和托管模型 API。
帧插值、小面积修补和语音识别通常在本机就能跑，见那边的依赖拆分表。
本 skill 只规定“生成什么、怎样审、怎样接入”，不重复后端内容。没有本地 GPU 时，先读那边的后端选择和降级方案，
再回来写 E0 的路线比较。

## 7. 顺序

先做耦合最少的增强来跑通“可选层＋素材包＋下载门”这条链（本项目是改编音乐）；会产出数据给别人用的增强
排在消费它的增强之前（本项目语音的有声段驱动肖像口型）；与原版逐帧时间线耦合最深的放后面（本项目是地图特效）；
内容稳定后统一重编码一次。

## 8. 参考与脚本

| 需要 | 去哪里 |
| --- | --- |
| E0–E7 的进入／退出条件、单项验收清单、第二轮启动检查表 | [`references/lifecycle.md`](references/lifecycle.md) |
| 九条不变量的细节与反例 | [`references/invariants.md`](references/invariants.md) |
| 工作台目录、续跑、旁注、版本绑定、挑选、归档、导入链 | [`references/workbench.md`](references/workbench.md) |
| 运行时可选层：偏好、下载、回退、时钟、合成、清单钉住、媒体与音频的浏览器陷阱 | [`references/runtime-patterns.md`](references/runtime-patterns.md) |
| 按媒体的方法卡：音乐、语音、肖像、剧情画面、特效、编码 | [`references/method-cards.md`](references/method-cards.md) |
| AI 失真清单、审阅、否决与取消、许可、披露、归档 | [`references/review-and-licensing.md`](references/review-and-licensing.md) |
| 本项目的时间线、数字、返工和应当前移的工作 | [`references/case-study.md`](references/case-study.md) |
| E0 评估模板 | [`templates/enhancement-proposal.md`](templates/enhancement-proposal.md) |
| 增强素材清单示例 | [`templates/hd-manifest.example.json`](templates/hd-manifest.example.json) |

脚本只依赖 Python 3 标准库、Node 和 ffmpeg。`<base>` 是本 skill 的目录（加载时显示的 Base directory）；
命令在项目根目录或工作台目录里运行，不要切到插件目录，否则 `tmp/` 之类的相对路径会建到插件里：

| 命令 | 用途 |
| --- | --- |
| `python3 <base>/scripts/workbench_init.py <dir> --name <effect>` | 建一个 git 忽略的工作台：`tools/`、`runs/`、`review/`、`export/`、`archive/`、`plan.md`、`picks.json` |
| `python3 <base>/scripts/review_page.py --picks <picks.json> --out <review/index.html>` | 原版与候选并排的审阅页（图或视频，循环连播两遍，键盘切换，选择可导出 JSON） |
| `python3 <base>/scripts/loop_check.py <video> [--wrap-window 12] [--ratio 0.35]` | 循环接缝停顿、单帧闪烁、重复帧的提醒；只提醒，由人决定 |
| `node <base>/scripts/generate-from-manifest.example.mjs --manifest <hd-manifest.json> --root <project dir> --out <file.generated.ts>` | 生成器示例：原版 sha256 变了、交付件缺失或哈希不符、有没被引用的多余文件、时间字段非法就拒绝；不复制文件、不检查媒体，复制进项目后补齐 |

## 9. 完成一项增强前

- [ ] 评估写明范围、不做的部分、路线比较、许可、体积和验收方法；小样经用户审阅；
- [ ] 默认原版，偏好不进存档，关闭时零请求（端到端断言）；
- [ ] 清单钉住原版身份，生成器在原版变化、时长或帧数不符、有多余文件时拒绝；
- [ ] 下载或解码失败按完整单元回退并提示一次；开与关同一操作序列的战果完全一致；
- [ ] 原版像素层逐像素保留；至少一轮人工审阅意见已逐项处理并记录；非主力浏览器合成已复查；
- [ ] 游戏内来源说明已更新；素材仓库已推送，清单身份写进发布说明。
