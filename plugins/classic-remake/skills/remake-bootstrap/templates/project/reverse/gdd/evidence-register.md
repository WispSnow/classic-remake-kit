# 《{{GAME_TITLE}}》证据登记

每条原版事实都在这里登记一个稳定 ID，原版 GDD（[`original-gdd.md`](original-gdd.md)）和设计合同通过 ID 引用它。
规模变大后，建议改为机器可读的 YAML／JSON 记录，再由脚本生成本表。

## 1. 记录格式

```yaml
id: BAT-001                # 前缀按系统分：BAT 战斗、MAP 地图、AUD 音频……
claim: 普通攻击伤害公式与取整顺序
confidence: confirmed      # confirmed / supported / hypothesis / unknown
sources:
  - kind: disassembly      # disassembly / data / runtime-capture / recording / manual
    location: <模块:偏移>
  - kind: runtime-capture
    artifact: captures/<文件>
consumers:
  - design/<系统合同>.md
unknowns: []
```

置信等级：

- `confirmed`：代码、数据或实机可以直接支持；
- `supported`：多项间接证据一致，但仍含人工解释；
- `hypothesis`：可测试的假设，不得直接成为默认玩法；
- `unknown`：尚未闭合。

规则：

- “发布版不可达”“原版本来如此”“没有增援”这类否定性结论必须有来源，并写明已排除的通道；
- 宣称“原版缺陷”之前要有第二份独立证据：实机截图、录像或另一条代码路径；
- 发现某条证据错了，不删除，把它标为被取代并链接新记录，同时检查它的全部消费者（合同、决定、玩家说明）。

## 2. 证据表

| ID | 结论 | 置信 | 来源 | 消费者 |
| --- | --- | --- | --- | --- |
| BAT-001 | （示例）普通攻击伤害公式与取整顺序 | `hypothesis` | （示例）反汇编位置 + 一段实机捕获 | 战斗系统合同 |

## 3. 内容覆盖矩阵

逐关、逐章节或多形态的游戏，每个角色、单位、事件或资源至少交叉检查下面这些通道。没有就写“无”，并写明怎样
排除的；否定性结论不能只根据开局画面或一张静态表推断。

| 内容 | 静态模板 | 名单／选择界面 | 回合事件 | 动态生成 | 击杀替补 | 形态转换 | 对白／肖像 | 结局统计 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [TBD] | | | | | | | | |
