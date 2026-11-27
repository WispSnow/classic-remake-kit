# 《{{GAME_TITLE}}》重制版设计

本目录定义玩家在重制版中应体验到的规则和产品选择。原版实际行为在 `reverse/`（见
[`../reverse/gdd/original-gdd.md`](../reverse/gdd/original-gdd.md)），当前实现在 `src/`；三者互不覆盖。

## 文件

- [`design-acceptance.md`](design-acceptance.md)：冻结边界、已授权的切片和解冻门槛，实施前必读；
- [`templates/system-spec.md`](templates/system-spec.md)：新系统的纸面合同模板；
- [`templates/stage-spec.md`](templates/stage-spec.md)：新关卡（章节、场景）的纸面合同模板；
- `systems/`、`stages/`：按模板写出的合同，随项目推进逐个新增；
- 规则偏离的依据在 [`../reverse/gdd/rule-decisions.md`](../reverse/gdd/rule-decisions.md)。

## 标签

每条规则标一个标签，并链接来源：

- `[OF]`：已确认的原版事实，链接证据 ID；
- `[SR]`：`stableRemake` 默认规则，链接决定编号；
- `[DD]`：明确的重制产品决定，链接决定编号或用户指示；
- `[H]`：需要试玩验证的假设；
- `[TBD]`：尚未闭合，禁止实现者自行猜测。

## 合同必须覆盖的内容

系统合同：玩家目的、触发与合法输入、取消边界与提交时点、校验／随机／取整／结算／状态更新的严格顺序、AI 是否
复用同一动作规则、UI 与音画反馈、保存读取与终局边界、规则集差异、Given／When／Then 验收、证据与决定链接、
资源加载失败与目标平台的非功能边界。

关卡合同按玩家时间轴覆盖：关前剧情、部署、初始棋盘、回合事件、敌方增援、胜负、终局、保存、路由、UI 状态、
表现设置独立性和下一个冻结边界。

## 玩家说明

玩家说明只保留一个来源。若游戏内有说明面板，按“Bug 修复／平衡性调整／功能增强”分页，并由它生成仓库里的玩家
文档；改回原版的条目不进说明，因为原版本来如此。
