# 插件图标的来源

图标本身就是这套方法的一个小例子：左半是手绘规则生成的像素原画（锚），右半是以它为输入、由图像编辑模型重绘的
高清版，中间一条亮线像“前后对比”的滑块。成品在 `plugins/classic-remake/.claude-plugin/icon.png`（1024 × 1024）。

| 文件 | 作用 |
| --- | --- |
| `draw.py` | 生成 32 × 32 像素水晶 `crystal32.png`、最近邻放大的锚、给模型的输入（EPX ×4 后轻微模糊） |
| `crystal32.png` | 像素原画 |
| `qwen_edit_2511_api.json` | ComfyUI 工作流（API 格式）：Qwen-Image-Edit-2511 Q8 GGUF + Lightning 4 步 LoRA |
| `jobs.json` | `genai-backend` 的任务文件：同一提示词、种子 101–104 |
| `hd_s104.png` | 选中的重绘原始输出（种子 104），作为真值归档 |
| `sidecar_s104.json` | 这次运行的旁注（已去掉内网地址） |
| `composite.py` | 左半像素、右半高清、加分隔线，输出图标 |

## 模型与许可

- Qwen-Image-Edit-2511：Apache-2.0；
- Lightning 4 步 LoRA（lightx2v/Qwen-Image-Edit-2511-Lightning）：Apache-2.0；
- 工作流需要 ComfyUI-GGUF 自定义节点（`UnetLoaderGGUF`）。

许可于 2026-11-26 在 Hugging Face 核对。

## 挑选

四个种子都保住了轮廓和两颗星的位置。种子 103 在两侧出现矩形光带，种子 102 中央高光断开；种子 101 与 104 都可用，
104 的右半大块切面与像素原画的切面对应得更好，选它。

## 重新生成

```bash
python3 draw.py
```

```bash
python3 ../../plugins/classic-remake/skills/genai-backend/scripts/run_jobs.py run --config genai.json --jobs jobs.json --out runs
```

```bash
python3 composite.py runs/icon/crystal/s104/17_crystal_s104_00001_.png icon.png
```

`genai.json` 照 `genai-backend/templates/genai.example.json` 写一个 `comfyui` 后端，指向自己的 ComfyUI。
不同显卡或节点版本下同一种子未必逐像素一致，所以选中的输出以 `hd_s104.png` 为准。
