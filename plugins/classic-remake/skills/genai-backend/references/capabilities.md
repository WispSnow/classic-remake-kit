# 能力词表与降级

任务用 `requires` 声明“没有就做不了”的能力；后端声明自己支持什么（ComfyUI 后端由模板的 `provides` 汇总，
fal 后端由适配器决定，也可以在配置里用 `capabilities` 覆盖）。`run_jobs.py caps` 打印矩阵，
`run` 遇到缺能力的任务会跳过并给出下表的降级建议。词表定义在 `scripts/genai/base.py`。

## 1. 词表

| 能力 | 含义 | 档 A（ComfyUI） | fal（档 C） |
| --- | --- | --- | --- |
| `image_edit` | 输入图＋提示词的编辑／重绘 | 看模板 | Qwen 2511 |
| `multi_image_ref` | 多张参考图 | 看模板 | Qwen 2511 |
| `inpaint` | 按遮罩修补 | 看模板 | 未内置 |
| `outpaint` | 外扩画布 | 看模板 | 未内置 |
| `i2v_first_frame` | 首帧图生视频 | 看模板 | H3 |
| `i2v_first_last` | 首尾帧补间 | 看模板 | H3 |
| `i2v_mid_keyframes` | 任意帧位钉中间关键帧 | 看模板 | 无 |
| `motion_context` | 接续前一段运动（循环桥） | 看模板 | 无 |
| `ref_video` | 参考视频复制（同步副本） | 看模板 | 无 |
| `frame_interpolation` | 插帧 | 看模板 | 无（本机跑） |
| `fixed_seed` | 同一模型版本下固定种子可复现 | 有 | 有（版本可能变） |
| `custom_graph` | 任意节点图、自定义节点 | 有 | 无 |
| `lora` | 加载 LoRA | 有 | 未内置 |

## 2. 本项目的配方需要什么

| 配方（来源：第二轮复盘） | 需要 | 无本地 GPU 时的建议 |
| --- | --- | --- |
| 肖像静帧重绘，渲染字卡作第二张参考 | `image_edit`、`multi_image_ref` | 档 C 直接可用 |
| 主图唇线修补 | `inpaint` | 本机 LaMa |
| 剧情插图外扩到宽屏 | `outpaint` | 档 A，或支持外扩的托管端点 |
| 待机循环：首尾帧都是主图 | `i2v_first_last` | 档 C 可用；接缝要复查 |
| 循环桥：接续前段＋尾端锚定 | `motion_context`、`i2v_mid_keyframes` | 档 A；否则降级（见下） |
| 嘴部同步副本：只改嘴、其余逐帧一致 | `ref_video` | 档 A；否则降级 |
| 地图特效：每张原版帧钉在起始 tick 补间 | `i2v_mid_keyframes` | 档 A；否则切段降级 |
| 去近重复帧、过渡嘴形 | `frame_interpolation` | 本机 RIFE |
| 语音筛查 | （不需要 GPU） | 本机 whisper |

## 3. 降级做法

| 缺的能力 | 降级 | 代价 |
| --- | --- | --- |
| `i2v_mid_keyframes` | 按相邻关键帧切段，每段首尾帧补间，在关键帧处拼接；接缝插帧平滑 | 接缝变多，每段要单独审；托管端点的最短时长可能远长于一段，要生成后重定时 |
| `motion_context` | 循环改为首帧＝尾帧；接缝交叉淡化或插帧 | 主图是动作的折返点，停顿或加速都看得出来——用 `loop_check.py` 并播两遍复查 |
| `ref_video` | 口型同步模型；或保留原版式的逐帧切换嘴型 | 前者姿势可能漂移，后者失去平滑口型 |
| `fixed_seed` | 每条多出几个候选人工挑；接受即归档 | 不能靠重跑复现 |
| `custom_graph`、`lora` | 换档 A | 需要维护机器 |
| `inpaint` | 本机 LaMa（CPU／MPS） | 慢，但修补量通常很小 |
| `frame_interpolation` | 本机 RIFE | 无 |

## 4. 写任务时

- `requires` 只写真正缺了就不能交付的能力；“有更好”不算。
- 同一个配方有降级版本时，写成两组任务（例如 `fx/fire-1/clip` 与 `fx/fire-1/segments/*`），在 `plan.md` 记录选了哪组、为什么。
- 换后端不改变审阅标准：降级产物照样走 `remake-enhance` 的审阅页和人工决定。
