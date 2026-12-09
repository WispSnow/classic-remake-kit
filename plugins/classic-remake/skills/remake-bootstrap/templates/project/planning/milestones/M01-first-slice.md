# M01：首个垂直切片

状态：`frozen`

更新日期：{{DATE}}

<!--
里程碑文件的写法（文档门禁按此解析）：
- 文件名以编号开头：`M<编号>-<短名>.md`，编号可带小数（M04.5 用于插入的收口里程碑）；
- 第一行 `# M<编号>：标题`，冒号是全角；
- 开头附近写 `状态：`<细状态>``，取值 frozen | specified | authorized | in-progress | implemented | verified | accepted；
- `STATUS.md` 里要有以同一编号开头的一行，状态写细状态本身或按 truth-layers.md §6.2 折算的粗状态；
- 同一时间最多一个里程碑处在 authorized、in-progress 或 implemented。
状态变化时，本文件头和 STATUS.md 那一行在同一次提交里一起改。
-->

## 目标

[TBD：这一切片要让玩家从普通入口体验到什么，成功标准和停止条件。]

## 输入

- 章程：[`../../AGENTS.md`](../../AGENTS.md) 的项目目标；
- 冻结边界：[`../../design/design-acceptance.md`](../../design/design-acceptance.md)。

## 范围

[TBD：启动 → 标题 → 剧情 → 准备 → 核心玩法 → 胜负 → 保存／路由中，本切片覆盖哪些。]

## 非范围

[TBD：明确不做的系统和关卡；它们保持冻结。]

## 授权

未授权。用户授权后把状态改为 `authorized`，在这里写明授权日期与范围。

## 验收

[TBD：自动门禁、视觉审计和普通入口的人工试玩各验什么。]

## 退出条件

- 普通入口冷启动通关、保存恢复；
- 第一份真实玩家目录本地预览；
- 用户接受。
