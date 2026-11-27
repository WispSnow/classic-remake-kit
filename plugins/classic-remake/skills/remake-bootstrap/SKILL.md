---
name: remake-bootstrap
description: >-
  Start or set up a classic game remake project: scaffold the repository with read-only originals, a
  reverse-engineering evidence layout, an evidence register, a rule-decision log, rule sets, a status table,
  design/stage/system spec templates, a collaboration file (AGENTS.md) and a docs gate. Use when beginning a
  remake of an old (e.g. DOS) game, or when an existing remake mixes original facts, product decisions and code.
  经典游戏重制／复刻立项：搭仓库骨架、原物只读、逆向取证目录、证据登记、决定日志、规则集、状态表、规格模板与文档门禁。
---

# 立项与仓库骨架

一款经典游戏的重制，第一件事不是选引擎，而是把“原版实际做了什么”“重制版决定怎么做”“代码现在怎么写”
分开存放，并让原物永远只读。本 skill 用一套模板把这个分层一次搭好，再接上自动门禁。

文中“本项目”指《天使帝国 II》Web 重制版，只当示例；它的经过见
`remake-slice` 的 `references/case-study.md`。

## 1. 什么时候用

- 新开一个经典游戏重制项目，还没有目录、协作规则和状态表；
- 已有代码，但原版事实、产品决定和实现混在一起，需要补真值分层；
- 准备进入 P0–P1（章程、冻结原物），需要现成模板。

不适合：已经在逐个系统或关卡推进，用 `remake-slice`；1.0 之后加入原版没有的现代内容，用 `remake-enhance`；
需要调用生成模型，用 `genai-backend`。

## 2. 先和用户确认的事（P0 一页章程）

搭骨架之前，用一页纸问清下面几件事。答案写进 `AGENTS.md` 的“项目目标”和 `planning/STATUS.md`：

- 为什么要重制、目标玩家是谁；
- 目标平台、输入设备、分辨率和浏览器／系统范围；
- 忠实度维度：规则、剧情、像素、音画时序、UI、存档与原版怪癖，各自做到什么程度；
- 明确的非目标，例如联网、移动端、Mod、新增内容；
- 原始素材、商标和音乐的来源与使用边界；原物进入任何计划公开的 Git 历史之前，先决定分发策略
  （公开仓库只放代码，原版素材走私有仓库或私有包）；
- 首个垂直切片是哪一段，成功标准和停止条件是什么。

没有答案的项写成 `[TBD]`，不要替用户填。

## 3. 步骤

### 3.1 生成骨架

先预演，再落盘。`<base>` 是本 skill 所在目录：

```bash
node <base>/scripts/scaffold.mjs --target <项目目录> --title "<游戏名>" --slug <短名> --dry-run
node <base>/scripts/scaffold.mjs --target <项目目录> --title "<游戏名>" --slug <短名>
```

脚本把 `templates/project/**` 复制进项目：已存在的文件一律跳过，不覆盖；`{{GAME_TITLE}}`、
`{{PROJECT_SLUG}}`、`{{DATE}}` 替换成实际值。生成的主要文件：

```text
AGENTS.md                      # 协作规范，代理工具与人共用的唯一一份
ref/README.md                  # 原物目录说明：ref/original/ 永久只读
reverse/README.md              # 取证工作区布局与重建命令
reverse/gdd/original-gdd.md    # 只写证据支持的原版事实
reverse/gdd/evidence-register.md
reverse/gdd/rule-decisions.md  # REMAKE-NNN 决定日志与规则集政策
design/README.md               # 重制版设计入口
design/design-acceptance.md    # 冻结边界与解冻门槛
design/templates/stage-spec.md
design/templates/system-spec.md
planning/STATUS.md             # 唯一的状态真值表
planning/ROADMAP.md
planning/RISKS.md
tests/README.md                # 源码到测试的责任映射
docs/release.md                # 发布骨架：渠道、版本、回滚
```

### 3.2 填写协作规范和真值文档

按这个顺序填，每份都只填已经知道的，其余标 `[TBD]`：

1. `AGENTS.md`：项目目标、技术栈、常用命令、目录职责。若所用代理工具读取其他文件名，用符号链接指向它，
   只维护一份；
2. `planning/STATUS.md`：把 P0、P1 和首个切片登记进去，状态用表里规定的取值；
3. `reverse/gdd/rule-decisions.md`：先把规则集政策表改成本项目的版本，再开始记决定；
4. `design/design-acceptance.md`：写清当前哪些内容冻结、哪个切片获授权；
5. `reverse/gdd/evidence-register.md`：P1 冻结原物后登记第一批证据。

### 3.3 接上文档门禁

```bash
node <base>/scripts/check-contracts.mjs --root <项目目录>
```

建议把脚本复制到项目自己的 `scripts/` 下，再接进 `package.json` 的 `docs:check` 和 CI，这样检出仓库的人
不必安装本插件。它检查决定日志的格式与编号、状态表的取值和文档内的相对链接；在 Git 仓库里，指向被忽略路径
（`reverse/work/`、`tmp/` 等）的链接也算错，因为干净检出里没有这些文件。具体规则以脚本输出为准。
门禁从第一天就跑，不要等到第一百条决定才补。

### 3.4 守住四条底线

1. **原物只读。** `ref/original/` 不作为任何工具或模拟器的写入目标；实验在 `reverse/work/` 的可重建副本里做。
2. **先证据，后代码。** 规则先进证据登记和原版 GDD，再进设计合同，最后才实现；代码不能反过来成为原版事实。
3. **标签保持原义。** `[OF]` 原版事实、`[SR]` 默认重制规则、`[DD]` 产品决定、`[H]` 待试玩假设、
   `[TBD]` 未闭合且禁止实现者猜测。
4. **冻结与有界授权。** 只有用户明确授权的切片解冻；完成一个切片不自动解冻下一个。

## 4. 下一步

- 骨架搭好、P0–P1 完成后，转到 `remake-slice`：按“证据 → 决定 → 合同 → 实现 → 验证 → 接受”做第一个
  垂直切片，一直走到 1.0；
- 通过 1.0 门之后要加交响改编、AI 语音、高清画面这类原版没有的内容，转到 `remake-enhance`。

## 5. 读哪份参考

| 想知道 | 打开 |
| --- | --- |
| 五层目录各管什么、标签的确切含义、冲突怎么记、状态词汇 | `references/truth-layers.md` |
| 骨架里每个文件的写法 | `templates/project/` 下对应文件，文件头有填写说明 |
| P0–P10 每个阶段的退出条件 | `remake-slice` 的 `references/phases.md` |
| 证据登记、置信等级、内容覆盖矩阵 | `remake-slice` 的 `references/evidence.md` |
| 规则集政策和怀旧开关 | `remake-slice` 的 `references/rulesets.md` |

## 6. 交付时说明

告诉用户：生成了哪些文件、跳过了哪些已存在的文件、门禁是否通过、哪些项留作 `[TBD]` 等用户决定。
