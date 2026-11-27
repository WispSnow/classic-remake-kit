# ComfyUI 工作流：导出、模板、绑定与钉版本

## 1. 导出 API 格式

`comfyui` 后端只接受 **API 格式** 的工作流：一个以节点 ID 为键的对象，每个节点有 `class_type` 和 `inputs`。
在 ComfyUI 菜单里用 “Export (API)”／“Save (API)” 导出；界面格式（带 `nodes`、`links` 数组）会被拒绝。

## 2. 找节点 ID

打开导出的 JSON，按 `class_type` 找到要改的节点：

- 提示词：通常是 `CLIPTextEncode` 或模型专用的文本编码节点，输入名 `text`／`prompt`；
- 种子：采样器节点的 `seed`／`noise_seed`；
- 输入图：`LoadImage` 的 `image`；
- 输出：`SaveImage`、视频保存节点（例如 Video Helper Suite 的合成节点）。

绑定写成 `"节点ID.输入名"`。同一个值要写到多个节点时用列表：`"seed": ["3.seed", "17.seed"]`。

## 3. 模板与绑定表

```json
"templates": {
  "image_edit": {
    "graph": "graphs/image_edit_api.json",
    "bind": { "prompt": "6.text", "seed": "3.seed", "image": "10.image", "ref": "11.image" },
    "outputs": ["9"],
    "provides": ["image_edit", "multi_image_ref"],
    "expected_s": 25
  }
}
```

- `bind`：任务的 `inputs` 先上传（文件名按内容哈希命名，相同内容不重复、不同内容不冲突），再把返回的名字写进节点；
  `params` 直接写进节点。**没有绑定的参数会报错**（`run --dry-run` 和 `caps --jobs` 就能看到），避免“以为改了步数
  其实没改”；纯备注请以 `_` 开头。绑定写成 `null` 表示这个后端接受该参数但不用它（例如 `"resolution": null`，
  让同一份任务文件也能交给 fal）；参数照样计入任务哈希和旁注。
- `set`：任务里可以用 `"set": {"12.steps": 8}` 临时覆盖任意节点输入，不需要绑定。
- `outputs`：只收集这些节点的输出；不写就收集全部。`temp` 类型的预览默认跳过。
- `provides`：这个模板提供的能力，汇总成后端能力。
- `expected_s`：预计耗时，配合 `price_per_hour_usd` 做 `--dry-run` 估价。
- 输入形状不同就分开写模板（例如 `i2v_fl` 首尾帧、`i2v_keys3` 三个中间关键帧），
  不要让一个工作流里留着没被绑定、还挂着默认图的节点。

`task: "graph"` 的任务可以直接指定工作流文件（`params.graph`，相对任务文件），配合 `set` 与 `set_inputs` 用于临时实验；
进入批量前改成模板，让任务文件保持与后端无关。

## 4. 钉住版本

在工作台 `plan.md` 记录并随配方一起更新：

- ComfyUI 版本；
- 每个自定义节点的仓库与提交；
- 每个模型、LoRA 文件的名字与 sha256；
- 工作流文件本身——`runner.py` 把工作流的 sha256 算进任务哈希，工作流一改就重跑，新结果成功后旧结果移到
  `_superseded/`。

租用 GPU 时照这份记录安装，不追最新版本。换机器后先跑一两个已接受的任务对比，确认没有明显漂移。

## 5. 本项目用过的节点级技巧（示例）

- 视频补间：首帧作为 `first_frame`，其余每张原版帧按“起始 tick × 每 tick 帧数”逐个加引导；长度按模型的潜空间
  步长取整；只钉首帧的片段会提前到达终点后停住，需要在段尾重复钉上一张。
- 循环桥：先生成只钉首帧的自由片段，再以前段末尾若干帧作运动上下文、以目标段开头若干帧作尾端引导，生成过渡段，
  最后用原版帧替换近似复现的锚点并交叉淡化。
- 这些都依赖具体模型的自定义节点；换模型时重新做小样，不要假设参数可以照搬。
