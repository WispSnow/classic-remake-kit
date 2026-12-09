# 《{{GAME_TITLE}}》重制版开发状态

更新：{{DATE}}

本文件是项目状态的唯一真值源。README、[`ROADMAP.md`](ROADMAP.md) 和任何仪表盘里的进度都应由它生成或与它核对，
不另行手写。风险见 [`RISKS.md`](RISKS.md)，冻结边界见 [`../design/design-acceptance.md`](../design/design-acceptance.md)。

## 状态取值

下表“状态”一列只能用以下七个取值（文档门禁会检查）：

- `planned`：已列入计划，可能已有纸面合同或已获授权，代码未开始；
- `in-progress`：正在实现；
- `verified`：约定的自动技术门禁和视觉审计已经通过，等待人工接受；
- `accepted`：用户从普通入口试玩并接受，或必要的产品决定已通过；
- `blocked`：被外部条件阻塞，备注写明原因；
- `frozen`：未授权，禁止实现；
- `cancelled`：已取消，备注写明原因和日期，保留这一行。

以里程碑编号开头的行（例如 `M01`）要和 [`milestones/`](milestones/) 里对应文件头的状态一致：写细状态本身，
或按 `frozen → specified → authorized → in-progress → implemented → verified → accepted` 折算成上面的取值
（`specified`、`authorized` 折算为 `planned`，`implemented` 折算为 `in-progress`）。同一时间最多一个里程碑在实现中。

`verified` 不等于 `accepted`：自动门禁只证明合同没有漂移，节奏、手感和最终接受要由人在普通入口试玩判断。
任何发布说明或 README 都不得把 `verified` 写成 `accepted`。

## 当前状态

| 项目 | 状态 | 证据与说明 |
| --- | --- | --- |
| P0 项目章程与可行性 | `in-progress` | 一页章程：目标、平台、忠实度、非目标、素材权限、首个切片 |
| P1 冻结原物与建立清单 | `planned` | 原物哈希、可重建工作副本、基线捕获、无原物的干净检出门禁 |
| P2 逆向编译管线 | `planned` | 只解析首个切片实际消费的格式 |
| P3 证据层 | `planned` | 证据登记、置信等级、内容覆盖矩阵 |
| P4 规则集与决定日志 | `planned` | 规则集政策表、决定编号分配与检查 |
| [M01 首个垂直切片](milestones/M01-first-slice.md) | `frozen` | 授权后改为 `planned`（里程碑文件写 `authorized`），并在备注写明授权日期与范围 |

## 最近变更

- {{DATE}}：项目骨架生成。
