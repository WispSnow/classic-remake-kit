# 选择生成后端

> 平台、价格和接口变化很快。本文的已核实事实都注明了日期；正式全量前，按 `remake-enhance` 的 E0 重新核实一遍。

## 1. 怎么选

1. 列出配方需要的能力（`references/capabilities.md`）。需要中间关键帧、运动上下文、参考视频复制或自定义节点的，
   只有档 A（或节点受支持的档 B）能原样跑。
2. 只要首帧／首尾帧视频和单图编辑的，档 C 最省事。
3. 选型阶段想比较画质，档 D 做一组 A/B，但别用它做需要复现的批量。
4. 同一份任务文件可以先在 `mock` 上跑通，再用 `caps` 看哪个后端能跑，最后 `--dry-run` 看估价。

## 2. 档 A：租 GPU 跑同一套 ComfyUI（默认推荐）

**为什么：** 工作流、自定义节点、LoRA、种子全部和本地一致；工作台只改 `base_url`。

**步骤：**

1. 在本地或第一台机器上把工作流跑通，导出 API 格式（见 `comfyui-workflows.md`），在工作台 `plan.md` 记下：
   ComfyUI 版本、每个自定义节点的仓库与提交、每个模型文件的名字和 sha256。
2. 选一家按小时计费的 GPU 平台（国际常见的有 RunPod、Vast.ai、Modal 等；国内也有按小时租用的平台）。
   显存按模型说明选；先用最小的一组任务确认不爆显存。
3. 把模型放在**持久卷**上：大模型每次重新下载既慢又贵。下载超过 1 GB 前先确认网络与配额。
4. 按 `plan.md` 的记录装同样的 ComfyUI 与自定义节点版本，不追最新。
5. **不要把 ComfyUI 暴露在公网端口。** 用 SSH 隧道访问：
   `ssh -N -L 18188:127.0.0.1:8188 <user>@<rented host>`，配置里写 `"base_url": "http://127.0.0.1:18188"`。
6. `run_jobs.py check --backend rented` 确认连通，再 `--dry-run`，再小样，再全量。
7. **跑完就停机。** 持久卷保留模型，实例按小时计费。

**费用：** 估算 = 预计 GPU 小时 × 时租。配置里填 `price_per_hour_usd` 后，旁注会记录每个任务按实际耗时折算的费用。
参考量级（本项目，按工作台运行记录推算）：动态肖像各轮相加约 27 GPU 小时，地图特效约 11 GPU 小时。

**注意：** 不同显卡、驱动或节点版本下，同一种子也不一定逐像素一致。已接受的成品以归档文件为准，不要依赖重跑。

## 3. 档 B：托管 ComfyUI

### Comfy Cloud（2026-11-26 按官方文档核实）

- 官方把 v1 Cloud API 标为已弃用，推荐 Comfy API v2；用代码跑工作流需要付费订阅。
- v1：基址 `https://cloud.comfy.org`，鉴权头 `X-API-Key`；提交 `POST /api/prompt`（body `{"prompt": <API 格式工作流>}`），
  状态 `GET /api/job/{prompt_id}/status`（终态 `success`、`error`、`non_retryable_error`、`lost`、`cancelled`），
  上传 `POST /api/upload/image`，下载 `GET /api/view` 返回 302 到签名链接——**不要带着 API key 跟随重定向**，
  签名链接本身不需要鉴权。输出文件名通过 WebSocket 的 `executed` 消息拿到，文档里没有 `/history` 端点。
- 自定义节点：只支持平台列出的常用节点，或在付费计划里用 Custom Build 打包自己的节点与模型。
- **本插件的 `comfyui` 后端不能直接对接 Comfy Cloud**（路径、状态和输出获取方式都不同），也没有内置适配器：
  v1 已弃用、v2 的端点细节本插件尚未核实。需要时按官方 v2 文档写一个 `Backend` 子类，接口见 `scripts/genai/base.py`。

### 其他托管 ComfyUI 主机

有些平台直接暴露标准的 `/prompt`、`/history/{id}`、`/upload/image`、`/view`，只在前面加一个令牌。
这类主机可以直接用 `comfyui` 后端：

```json
"hosted": {
  "type": "comfyui",
  "base_url": "https://<host>",
  "headers_env": { "Authorization": "Bearer ${COMFY_HOST_TOKEN}" },
  "templates_from": "local"
}
```

用之前先确认：它是否真的兼容这四个端点、是否允许你的自定义节点和模型、输入输出保留多久。

## 4. 档 C：托管模型 API

### fal（2026-11-26 按模型页核实）

- 调用方式：`POST https://queue.fal.run/<endpoint>`，头 `Authorization: Key $FAL_KEY`；返回 `request_id`、
  `status_url`、`response_url`；轮询状态 `IN_QUEUE → IN_PROGRESS → COMPLETED`；再取 `response_url`。
  `fal.py` 用提交时返回的链接，不自己拼路径。
- `fal-ai/qwen-image-edit-2511`：`prompt`、`image_urls`（列表，可放多张参考图）、`negative_prompt`、`image_size`、
  `num_inference_steps`（默认 28）、`guidance_scale`（默认 4.5）、`seed`、`num_images`（1–4）、`output_format`、
  `acceleration`；输出 `images[].url` 与 `seed`。标价每百万像素 0.03 美元。
- `minimax/h3/image-to-video`：`prompt`、`image_url`（首帧）、`end_image_url`（尾帧）、`duration`（5–15 秒）、
  `resolution`（480P、768P 为原生，2K、4K 由 768P 放大）、`seed`、`prompt_expansion_mode`（默认 `balanced`，
  会改写提示词）；输出 `video.url`。标价每秒 480P 0.05、768P 0.06、2K 0.13、4K 0.16 美元。
  `fal.py` 默认把 `prompt_expansion_mode` 设为 `disabled`：被悄悄改写的提示词无法复现。
- 限制：没有中间关键帧、运动上下文和参考视频复制；最短 5 秒，短片段要生成长一些再剪；
  原版像素画先放大再上传（本项目的做法是 EPX 放大后轻微模糊，再重绘）。
- 估算例子：本项目地图特效约 1,409 次 Qwen 重绘，按约 1 百万像素一张、每百万像素 0.03 美元粗算约 40 多美元。
  实际以平台账单为准。

### 其他

同一个 Qwen-Image-Edit-2511 也有别家托管（例如 WaveSpeed）；模型原厂和国内云平台也有各自的图像编辑与首尾帧视频接口。
本插件只内置了 fal 适配器；其他平台照 `fal.py` 写一个 `Backend` 子类即可，先核实输入输出字段、价格和条款。

## 5. 档 D：闭源商用 API

图像编辑和首尾帧视频都有闭源模型可选，画质可能更好，但通常没有固定种子、版本会更新、参数更少。
适合在 E1 小样里做 A/B；如果最后选它，就把“成品即真值”执行到底：每个接受的结果连同请求 ID 归档。

## 6. 本地与云混用

常见组合：静帧重绘用档 C（便宜、无运维），视频补间用档 A（需要关键帧控制），插帧、修补、语音识别留在本机。
`genai.json` 里同时配几个后端，按任务用 `--backend` 和 `--only` 分批跑；旁注会记下每个结果来自哪个后端。
