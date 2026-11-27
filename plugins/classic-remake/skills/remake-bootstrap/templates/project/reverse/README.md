# 取证工作区

本目录把逆向分析产物和只读原物（`ref/original/`，见 [`../ref/README.md`](../ref/README.md)）隔开。这里记录的是
《{{GAME_TITLE}}》原版实际怎样运行，不是重制版的架构方案。

## 布局

| 路径 | 内容 | 是否进 Git |
| --- | --- | --- |
| `work/` | 可写的原版工作副本（模拟器在这里运行），随时可删可重建 | 否 |
| `manifests/` | 原物与关键生成物的 SHA-256 清单 | 是 |
| `tools/` | 格式检查、提取、解析和渲染脚本 | 是 |
| `captures/` | 截图、录像、音频、输入轨迹、存档样本 | 视权限而定 |
| `extracted/` | 按记录提取的原始载荷 | 否 |
| `parsed/` | 解码后的 UTF-8／JSON 机器产物 | 视权限而定 |
| `renders/` | 用来核验解码格式的预览图 | 否 |
| `notes/` | 按专题的取证笔记，链接证据 ID 与机器 JSON | 是 |
| `gdd/` | 原版 GDD、证据登记、规则决定日志 | 是 |

“视权限而定”的目录由 P0 的分发策略决定：公开仓库里不放受限内容，依赖它们的测试在干净检出中显式跳过。

## 数据流

```text
原始字节 → 提取的记录 → 解码结构 → 规范化机器 JSON → 核验渲染 → 生成的运行时内容
```

每个解析器都要：校验输入哈希与格式版本；严格检查长度、边界、枚举和引用；失败时指出记录号或偏移；
有代表性 fixture 或黄金摘要；重复运行不产生 diff；对未知字节保留原值，不急于命名。

## 真值文档

- [`gdd/original-gdd.md`](gdd/original-gdd.md)：只写证据支持的原版行为；
- [`gdd/evidence-register.md`](gdd/evidence-register.md)：证据记录、置信等级、内容覆盖矩阵；
- [`gdd/rule-decisions.md`](gdd/rule-decisions.md)：偏离原版的每个决定及其规则集归属。

## 重建命令

[TBD：生成 `work/` 副本、启动模拟器与调试器、提取全部记录、重建机器 JSON、核对清单哈希的命令。]

```bash
# [TBD]
```

## 建议的 .gitignore 片段

```gitignore
ref/original/
reverse/work/
reverse/extracted/
reverse/renders/
```
