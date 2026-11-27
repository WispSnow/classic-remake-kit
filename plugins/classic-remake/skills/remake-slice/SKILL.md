---
name: remake-slice
description: >-
  Round 1 of a classic game remake, from the original to 1.0: the evidence → decision → contract → generate →
  implement → verify → accept loop for each system or level, the first vertical slice, architecture audits after
  2–3 real variants, closing shared capabilities before batch level work, hardening and release, versioned
  post-release operation with playtest feedback and balance sweeps, and the 1.0 gate. Use when implementing,
  reviewing or planning faithful-remake work (rules, levels, saves, AI, balance, releases) of an old game.
  经典游戏重制第一轮“复刻”：取证 → 决定 → 合同 → 实现 → 验证 → 接受、垂直切片、共性能力收口、发布与版本化运营、平衡调整、1.0 门。
---

# 第一轮：复刻（从原物到 1.0）

把一款经典游戏忠实地重做出来：先证明“原版就是这样”，再决定重制版怎么做，最后才实现，并由人验收。
本 skill 给出两条循环、不可破坏的边界和分工；细节按需读 `references/`。

文中“本项目”指《天使帝国 II》Web 重制版第一轮（2026-07-13 至 2026-11-08），只当示例，见
[`references/case-study.md`](references/case-study.md)。还没有仓库骨架时先用 `remake-bootstrap`。

## 1. 外循环：项目阶段

```text
Baseline → Slice → Consolidate → Close Core → Scale → Harden → Ship → Operate → Learn
```

| 阶段 | 一句话 | 退出条件 |
| --- | --- | --- |
| P0 章程与可行性 | 范围、证据来源、素材权限、目标环境、预算、首个切片 | [phases.md](references/phases.md#p0) |
| P1 冻结原物 | 原物只读、哈希清单、可重建副本、基线捕获、干净检出门禁 | [phases.md](references/phases.md#p1) |
| P2 逆向编译管线 | 字节 → 记录 → 结构 → 机器 JSON → 核验渲染 → 运行时内容 | [phases.md](references/phases.md#p2) |
| P3 证据层 | 证据登记、置信等级、否定性证据、内容覆盖矩阵 | [phases.md](references/phases.md#p3) |
| P4 产品层 | 规则集与决定日志，立项就写规则集政策表 | [phases.md](references/phases.md#p4) |
| P5 规格先于解冻 | 系统与关卡合同，不留实施必需的 `[TBD]` | [phases.md](references/phases.md#p5) |
| P6 首个垂直切片 | 从启动到保存路由贯通，含冷启动、保存恢复和第一份玩家包 | [phases.md](references/phases.md#p6) |
| P7 扩展与共性收口 | 2–3 个变体 → 架构审计 → 能力矩阵 → 共性能力收口门 → 批量装配 | [phases.md](references/phases.md#p7) |
| P8 交付硬化与发布 | 资源、存档、输入、浏览器矩阵、玩家包、回滚 | [phases.md](references/phases.md#p8) |
| P9 版本化运营 | 试玩反馈、原版贴合、平衡；通过“1.0 门” | [phases.md](references/phases.md#p9) |
| P10 封版与学习 | 不可变版本对应、归档、复盘、更新蓝图 | [phases.md](references/phases.md#p10) |

首发不是终点：本项目首发后又用了约两个半月、140 个提交和 16 个版本，才走到 1.0。

## 2. 内循环：每个系统或关卡

```text
Evidence → Decision → Contract → Generate → Implement → Verify → Accept
证据       产品决定     纸面合同     生成内容      实现        自动验证    人工接受
```

1. **取证：** 定位原版入口，解析数据与代码路径，用实机或录像交叉验证，登记证据 ID 和未知项；
2. **决定：** 偏离原版的地方记成决定编号，写明进哪套规则、进玩家说明哪一页；
3. **合同：** 按模板写系统／关卡合同和 Given／When／Then 验收，获得用户的有界授权；
4. **生成：** 运行时内容由脚本从机器产物生成，不手抄；
5. **实现：** 先实现确定性模拟，再接表现与 UI；同时登记调试场景或实验室；
6. **验证：** 定向单元、浏览器流程和视觉审计，状态转为 `verified`；
7. **接受：** 用户从普通入口试玩接受，状态转为 `accepted`；更新状态表、风险、存档身份和下一个冻结边界。

步骤细节、工作包格式和每关固定检查面见 [`references/slice-loop.md`](references/slice-loop.md)。

## 3. 九条不可破坏的边界

1. 原版事实、重制产品决定和当前实现分别维护，不能互相覆盖；
2. 原始介质只读，所有实验都在可重建副本上进行；
3. 数值、地图、对白和资源目录由机器产物生成，不在设计与代码中手抄多份真值；
4. 实现者不能替产品决定 `[TBD]`，AI 之间的共识也不能代替证据；
5. 规则、随机、存档和 AI 属于可序列化模拟，渲染、动画、声音和 UI 不成为玩法真值；
6. 自动验证证明合同未漂移，人工试玩判断节奏、手感、可发现性和最终接受；
7. 维护者证据环境、无原物的干净检出、私有素材 CI、外部 PR 和发布环境分别定义能力，不假定任何机器都有
   本地原物、取证产物、凭证或专有素材；
8. 开发构建、测试夹具和实验室不是玩家包；只有可重建、可审计、可回滚并通过真实入口冒烟的发布产物才算交付；
9. 证据层本身也会错：提取器和取证笔记要像代码一样测试，宣称“原版 bug”之前要有第二份独立证据。

## 4. 人决定什么，Agent 做什么

| 由用户决定 | 由 Agent 完成 |
| --- | --- |
| 范围、非目标、素材与分发边界 | 列出需要决定的问题和各自的证据 |
| 每个 `[TBD]` 的产品取舍、平衡方向 | 取证、写解析器、登记证据、起草决定条目和合同 |
| 授权哪个切片解冻 | 在授权范围内实现、生成内容、补调试场景和测试 |
| 普通入口试玩后的接受 | 跑定向门禁、截图并人工查看、报告未验证项 |
| 发布与部署的授权 | 生成玩家包、审计、本地预览、按清单冒烟 |
| 规则改动是否值得做、怀旧开关要不要 | 用扫描和数字说明改前改后的差异 |

用户给出带分数或比例的要求时（例如“削掉三分之一”），先把具体数字读回给用户确认再实现：本项目曾把“削去
当前生命的 1/3”实现成“剩下 1/3”。

## 5. 每次交付必须说明

已完成、已验证（跑了哪些命令）、未验证、剩余的不确定项、范围外的发现、工作区状态。Agent 之间通过版本化
文件、测试结果和证据 ID 交接，不依赖上一段对话的记忆。

## 6. 读哪份参考

| 想知道 | 打开 |
| --- | --- |
| P0–P10 的入口、工作内容、退出条件和启动检查表 | [`references/phases.md`](references/phases.md) |
| 单个切片的完整步骤、工作包、每关检查面、共性能力收口门 | [`references/slice-loop.md`](references/slice-loop.md) |
| 冻结原物、逆向管线、证据登记、证据出错时怎么发现 | [`references/evidence.md`](references/evidence.md) |
| 规则集分层、改动归属、怀旧开关、决定条目写法 | [`references/rulesets.md`](references/rulesets.md) |
| 模拟与表现分离、确定性、输入、内容 ID、存档、调试与实验室 | [`references/architecture.md`](references/architecture.md) |
| 测试对象与证明方式、环境矩阵、门禁、定向还是全量 | [`references/testing-and-gates.md`](references/testing-and-gates.md) |
| 多个会话或 worktree 同时开发的规则、角色分工 | [`references/multi-session.md`](references/multi-session.md) |
| 交付硬化、发布、版本化运营、平衡、1.0 门 | [`references/release-and-operations.md`](references/release-and-operations.md) |
| DOS 游戏的取证技巧（压缩可执行文件、远调用、调色板、字体） | [`references/platform-dos.md`](references/platform-dos.md) |
| 本项目第一轮的实际经过、数字和教训 | [`references/case-study.md`](references/case-study.md) |

通过 1.0 门之后要加原版没有的现代内容，转到 `remake-enhance`。
