# Spire Lite

让 AI Agent 用更少的上下文游玩《杀戮尖塔 1》。Spire Lite 是一个本地 Python MCP 服务，连接 [MCPTheSpire](https://github.com/ifree/MCPTheSpire)，将游戏状态整理成短文本，支持批量出牌和按需查牌。适用于 Codex 和支持 stdio 的 MCP 客户端。

**AI 负责决策，Spire Lite 负责传递状态和执行指令。** 出牌顺序、是否使用药水、奖励选哪张牌、走哪条路线都由 Agent 决定。Python 服务不调用模型，不需要 API Key，也不替换原版模组。

在 14 组游戏状态的[回放测试](#性能实测)中，连续操作平均每次返回 **52.5 个 token**。同一批样本里，原版轻量接口平均返回 300.8 个 token。这个结果只衡量状态文本。

[快速开始](#快速开始) · [调用示例](#调用示例) · [指令参考](#指令参考) · [工作原理](#工作原理) · [性能实测](#性能实测) · [故障排查](#故障排查)

## 快速开始

### 1. 准备游戏和模组

需要《杀戮尖塔 1》、Python 3.10 或更高版本，以及一个支持 stdio 的 MCP 客户端。Python 端只用标准库，无需安装 pip 依赖。下文以 Windows、Steam 和 Codex CLI 为例。

| 组件 | 实测版本 | 用途 |
| --- | --- | --- |
| [ModTheSpire](https://steamcommunity.com/sharedfiles/filedetails/?id=1605060445) | 3.30.3 | 加载游戏模组 |
| [BaseMod](https://steamcommunity.com/sharedfiles/filedetails/?id=1605833019) | 5.56.0 | 提供模组基础功能 |
| [MCP The Spire](https://steamcommunity.com/sharedfiles/filedetails/?id=3632714834) | 1.0.2 | 在游戏内提供状态查询和动作接口 |
| [Spire Lite](https://github.com/Quafather/spire-lite) | 1.1.0 | 压缩状态、转发动作、等待下一次决策 |

在 Steam 创意工坊订阅前三项。通过 ModTheSpire 启动游戏，勾选 BaseMod 和 MCP The Spire，等游戏进入主菜单。保留游戏窗口。本仓库只提供 Python 服务和测试，不包含游戏、模组 JAR 或存档。

### 2. 注册到 Codex

在 PowerShell 中运行以下命令。注册时使用绝对路径，之后从其他工作目录启动 Codex 也能找到服务。

```powershell
git clone https://github.com/Quafather/spire-lite.git
Set-Location spire-lite
python --version
$python = (Get-Command python.exe).Source
$server = (Resolve-Path .\server.py).Path
codex mcp add spire_lite -- $python -B -X utf8 $server
codex mcp get spire_lite
```

如果已经注册过同名服务，先运行 `codex mcp get spire_lite` 核对路径。路径正确即可跳过注册。迁移目录时，先用 `codex mcp remove spire_lite` 移除旧配置，再用新路径注册。

<details>
<summary>其他支持 stdio 的 MCP 客户端</summary>

把下面两个示例路径改成本机 Python 和仓库内 `server.py` 的绝对路径。各客户端的配置文件位置可能不同。

```json
{
  "mcpServers": {
    "spire_lite": {
      "command": "C:/Python312/python.exe",
      "args": ["-B", "-X", "utf8", "C:/projects/spire-lite/server.py"]
    }
  }
}
```

客户端负责启动 Python 进程。不要将客户端同时直连原版 HTTP 接口，否则 Agent 仍可能选择原版工具并得到大段 JSON。

</details>

### 3. 先验证读取，再选择是否让 AI 操作

打开一个新的 Codex 会话，先发一条只读指令。

> 请用 spire_lite 的 state 查看当前游戏状态，不要执行任何动作。

如果返回 `MAIN_MENU continue`，说明游戏有可继续的存档。如果返回 `MAIN_MENU start`，可以指定角色开始新局。已在游戏中时会直接返回决策画面。

**动作会真实改变当前游戏。** 想让 Agent 继续已有存档时，可使用下面的提示词。

> 使用 spire_lite 自动游玩《杀戮尖塔 1》。先读 state，有存档就 continue，已在局内就接着玩。没有存档时停下。尽量用 act 批量执行已经确定的动作，根据返回的新状态继续决策。需要额外信息时才查 detail。不要逐步复述画面，每幕结束时简报一次。遇到超时或部分成功时先读 state，不要重放整批操作。

## 调用示例

假设 Agent 读到以下战斗快照。为了展示指令，示例只列出与当回合有关的几行。

```text
F2 COMBAT HP80/80 金112
T2 E3/3 抽弃耗2/5/0
@1邪教徒 34/52 Ritual3 ATTACK6
p1痛击/2@攻8M2 p2,p3,p5防御/1防5 p4打击/1@攻6
```

第二回合有 3 点能量。敌人准备攻击 6 点。第 1 张痛击耗费 2 点能量，第 2、3、5 张均为 1 费防御，第 4 张是 1 费打击。Agent 如果决定先痛击，再打击，最后结束回合，可以只调用一次 `act`。

```json
{"steps":"p1@1 p4@1 end"}
```

模组按本批开始时的手牌编号找牌。即使打出第 1 张后手牌发生移动，`p4` 仍指原来的第 4 张。Spire Lite 在本机等待敌方行动和抽牌动画，随后返回下一决策画面。

```text
HP74/80
T3 E3/3 抽弃耗7/0/0
@1邪教徒 17/52 Ritual3 Vulnerable1 Strength3 ATTACK9
p1,p3打击/1@攻6 p2双重打击/1@攻5 p4痛击/2@攻8M2 p5防御/1防5
```

现在已进入第 3 回合，手牌编号重新计算。要查第 2 张牌的基础和升级效果，调用 `detail` 并传入 `{"query":"card p2"}`。无需先查询卡牌内部 ID。

## 指令参考

### 三个 MCP 工具

| 工具 | 参数示例 | 何时使用 |
| --- | --- | --- |
| `state` | `{}` | 首次连接、接管已有游戏、重新建立上下文或错误恢复。返回独立决策快照 |
| `act` | `{"steps":"p1@1 p4@1 end"}` | 执行动作并返回下一次决策所需的状态。成功后通常不需要再调用 state |
| `detail` | `{"query":"deck"}` | 按需查询牌组、地图、牌堆、卡牌、遗物或画面细节 |

### 如何读状态

| 标记 | 含义 |
| --- | --- |
| `F2`、`T3`、`E3/3` | 第 2 层、第 3 回合、当前能量与能量上限 |
| `抽弃耗7/0/0` | 抽牌堆 7 张、弃牌堆 0 张、消耗堆 0 张 |
| `@1`、`ATTACK5×3` | 第 1 个存活敌人，意图为每次 5 点伤害，共 3 次 |
| `p1,p3打击/1@攻6` | 手牌 1、3 都是 1 费打击，需要目标，牌面伤害为 6 |
| `!`、`耗`、`M2` | 模组当前报告不可用、打出后消耗、卡牌的效果数值为 2 |
| `c2 (5,1)Flaming elite` | 第 2 个可选项，坐标为 (5,1) 的燃烧精英节点 |
| `遗物变化` | 列表未变，只显示计数器有变化的遗物 |
| `c1 审判/1攻 24金` | 商店选项压缩：牌名/费用、类型（攻/技/能）、价格 |
| `c1 结末/1 群攻12; 结束回合` | 选牌奖励直接附压缩卡面，无需再查 detail |

牌面伤害可能受到易伤、格挡或其他效果影响。查图鉴得到的基础数值也可能与战斗中的当前值不同。

### 卡面压缩

`CARD_REWARD` 奖励牌和 `detail` 的 `card`/`relic` 说明会先压缩再返回。规则由全部 370 张卡的中文卡面归纳而来，按「清理排版 → 虚词/关键词 → 时序 → 攻防数值 → 状态 → 牌堆 → 费用」的固定顺序做保义替换；未命中的句子原样保留，升级版用 `→` 分隔。

**数值与资源**

| 符号 | 含义 |
| --- | --- |
| `攻5`、`攻3×4`、`群攻8` | 造成 5 点伤害；造成 3 点伤害 4 次；对所有敌人造成 8 点伤害 |
| `随机攻3×2`、`反2` | 随机对敌人造成 3 点伤害 2 次；对攻击者造成 2 点伤害 |
| `防8`、`失防2`、`防+2` | 获得 8 点格挡；失去 2 点格挡；额外获得 2 点格挡 |
| `疗5`、`失血3`、`上限+2`、`金2` | 回复 5 点生命；失去 3 点生命；永久获得 2 点最大生命；获得 2 金币 |
| `力2`、`敏1`、`集2` | 获得 2 点力量、1 点敏捷、2 点集中 |
| `失力2`、`失敏1`、`失集2`、`敌失力2` | 自己失去属性；使敌人失去 2 点力量 |
| `能+2`、`能-1`、`能+=耗能` | 获得 2 点能量；失去 1 点能量；获得与耗能相等的能量 |
| `易伤3`、`虚弱2`、`脆弱1`、`毒4`、`真言2`、`锁定2` | 给予敌人对应层数；获得 2 点真言；跟踪锁定 2 回合 |
| `自易伤2`、`自无实体1`、`自人工制品2`、`自多层护甲5` | 自己获得对应层数；不带 `自` 的层数默认给敌人（`真言` 只属于自己） |

**时序、姿态与条件**

| 符号 | 含义 |
| --- | --- |
| `回合初`、`回合末`、`每回合初`、`每回合末` | 在你的回合开始/结束时、每回合开始/结束时 |
| `本回合`、`本场`、`本局`、`下回合`、`下回合初` | 作用范围与延后时机 |
| `→怒`、`→静`、`→神`、`出姿`、`换姿` | 进入愤怒/平静/神性（神格），退出当前姿态，转换姿态 |
| `若`、`否则`、`且`、`再` | 如果、否则、并且、然后 |
| `固`、`虚`、`耗`、`留`、`不能打` | 固有、虚无、消耗、保留、不能被打出 |
| `仅当…可打` | 满足手牌或抽牌堆条件才能打出，例如 `仅当此牌为唯一攻牌可打` |
| `目标被攻时,防2` | 每当目标敌人受到攻击时，获得 2 点格挡 |
| `每换姿时`、`每得防时` | 每次转换姿态、每次获得格挡时 |
| `敌血≤30即杀`、`攻=当前格挡` | 目标生命值不高于 30 时击杀；伤害等于当前格挡 |
| `此牌` | 这张牌（自成长类卡面用 `此牌每打出1次…` 描述自身变化） |

**卡牌、牌堆与费用**

| 符号 | 含义 |
| --- | --- |
| `X到手`、`2张小刀到手`、`奇迹+到手` | 将 X / 2 张小刀 / 奇迹+ 加入手牌 |
| `X入抽牌堆`、`X入弃牌堆` | 将 1 张 X 放入抽牌堆或弃牌堆 |
| `弃牌堆1牌到手`、`抽牌堆选2牌到手`、`3选1随机牌到手` | 从弃牌堆或抽牌堆取牌；三选一获得卡牌 |
| `弃牌堆1牌→抽牌堆顶`、`手牌1牌→抽牌堆底` | 把牌放到抽牌堆顶或底 |
| `复制此牌到手`、`复制此牌×2到手`、`复制手牌1张攻/能牌` | 复制卡牌 |
| `抽2`、`弃1`、`弃全手牌`、`预见3`、`抽满手牌` | 抽牌、弃牌、预见、抽满手牌 |
| `回手`、`回抽牌堆`、`全未耗牌洗回抽牌堆` | 此牌回到手牌/抽牌堆；洗牌 |
| `手牌费→1`、`此牌本回合费0`、`费-1`、`费+1` | 耗能变化 |
| `群给虚弱2`、`群给毒2和虚弱2` | 给予所有敌人对应状态 |
| `球位+2`、`生2闪电球`、`清全球`、`激最右球×2` | 充能球栏位、生成、移除或激发充能球 |
| `A/1 攻5 … → A+/1 攻7 …` | 基础版与升级版，箭头前为当前卡面 |

#### 全量语料与压缩效果

- 语料位于 `data/results/cards_zh.json`：370 张卡，含四个职业各 75 张与无色/诅咒/状态牌 70 张，共 740 条基础与升级卡面（370 张各一条基础、一条升级后；修复前升级描述缺失者留空，只有 460 条）。文本取自游戏官方简体中文本地化，`!D!`/`!B!`/`!M!` 数值与升级数值从反编译的游戏源码抽取，详见[卡牌语料（data 目录）](#卡牌语料data-目录)。
- 规则从全部卡面子句的措辞频次归纳：`compact.PRE_RULES` 做排版、数字、虚词与关键词归一，`compact.TEXT_RULES` 按固定顺序做保义替换。数字、`X`/`X+1`、词间空格增减、半角句点/全角句号等写法都能命中。
- 实测 19,901 → 8,211 字符，保留 **41.3%**（减少 58.7%）；单条最长 29 字符；740 条中 0 条残留“获得 N 点”“造成 N 点”“抽 N 张”等未压缩模板。旧版只针对 12 张样板的局部规则约保留 67%，新版在旧版基础上再减少约 38% 的字符。
- 复查压缩效果可运行 `python data/scripts/eval_compress.py`；全量校验（数据结构、数值自洽、压缩数字/状态/能量保真、排版鲁棒性、运行时 `info()` 模拟）运行 `python data/scripts/validate_corpus.py`；离线单测用这 740 条语料做回归。

### act 的 steps

每批可传 1 到 16 步，以空格分隔。编号从 **1** 开始。

| 指令 | 行为 |
| --- | --- |
| `p1@2 p3 end` | 第 1 张牌指定第 2 个敌人，再打出第 3 张牌，然后结束回合 |
| `c2` | 选当前列表中编号为 2 的选项，例如地图节点、事件或商店物品 |
| `c1 c2` | 批量领取战利品，仅用于标签互不重复的 COMBAT_REWARD 界面 |
| `use1@2`、`use1`、`discard1` | 对敌人 2 使用第一槽药水、使用无目标药水、丢弃第一槽药水 |
| `drop1,3`、`keep2` | HAND_SELECT 中选中 1 和 3，或保留 2 并选中其余牌。单独调用，模组尝试确认 |
| `proceed`、`skip`、`confirm`、`cancel` | 使用当前可用的对应按钮 |
| `continue`、`save` | 继续存档、使用原生存档退出。实测战斗中重新读档会回到本场战斗开始 |
| `start IRONCLAD 0 12345` | 从允许开局的主菜单新开铁甲战士进阶 0、种子 12345 的游戏。进阶和种子可省略 |

可选角色为 `IRONCLAD`、`SILENT`、`DEFECT`、`WATCHER`。没有放弃存档的指令。

**批量操作的边界**

- 本批手牌号固定，敌人编号按每一步执行时的存活顺序计算。击杀后可能重新编号。
- 遇到抽牌、随机效果、选牌或可能击杀的动作，建议先看结果再决定后续动作。批内步骤不保证全部成功，也不会回滚。
- 结束回合或点击按钮必须放在批次末尾。商店、地图、事件、升级及同名选项应逐个选择。
- 只让一个会话操作游戏。不要同时手动出牌，避免画面在校验后、动作执行前变化。

### detail 的 query

| 查询 | 返回内容 |
| --- | --- |
| `deck` | 整副牌的名称与数量，合并同名牌 |
| `piles` | 抽牌堆、弃牌堆、消耗堆的名称与数量，不显示抽牌顺序 |
| `map` | 当前幕的路线，按 y 行列出节点的 x 坐标、房间类型和后继节点 |
| `screen` | 当前画面的额外信息，例如事件原文或商店详情，已去除 UUID |
| `ids` | 已知卡牌和遗物的名称与内部 ID 对照 |
| `card p1,p3`、`card c1,c2` | 上次快照的手牌或 CARD_REWARD 奖励牌。相同 ID 合并查询 |
| `card hand` | 整手牌的压缩卡面，一次调用即可回看当前所有手牌效果 |
| `card Bash`、`relic Burning Blood` | 按内部 ID 查压缩后的卡牌说明及升级版，或查遗物效果 |
| `more` | 获取上一条长结果的下一页，需在其他查询前使用 |

图鉴每次可查 1 到 8 项，用英文逗号分隔；`card hand` 可取当前整手牌（最多 10 张）。正文每页最多 1200 个字符，显示 `… detail more` 时还有后续内容。

## 工作原理

```mermaid
flowchart LR
    A["AI Agent<br/>决策和规划"] <-->|"MCP · stdio"| B["Spire Lite<br/>校验、等待、压缩"]
    B <-->|"本机 HTTP /mcp"| C["MCPTheSpire<br/>读取状态与执行动作"]
    C <--> D["杀戮尖塔 1"]
```

1. **读取。** 普通战斗从 `combat_state` 获取伤害、连击、格挡、能力和手牌。非战斗画面从 `get_screen_state` 获取选项和按钮。地图及整副牌单独查询。
2. **校验。** `act` 先重新读取状态，对比本进程上次展示给 Agent 的快照。状态已变时拒绝提交，并返回新画面。程序还会检查编号范围、目标和部分操作条件。具体出牌规则由游戏及模组判断。
3. **执行。** 出牌组合交给原模组的 `execute_actions`。单个选项调用 `choose`，避免上游批量接口按名称匹配时误选同名项目。
4. **等待。** 程序本地轮询 `ready_for_command`，跳过暂时显示为 `DEBUG` 的战斗意图。轮询间隔从 150 毫秒逐步增至 350 毫秒。较长的间隔可减少请求，有时也会稍晚发现动画结束。
5. **返回。** 合并相同的手牌显示，保留原始编号。战斗持续显示生命、能量、敌人和手牌。同一幕内省略未变化的遗物、药水和 Boss 信息。新楼层或数值变化时报告金币，商店始终显示金币。

原始状态和动画轮询结果在本机处理。MCP 客户端会收到精简结果及主动查询的详情。上次快照和续页只保存在当前 Python 进程内，重启后先读 `state`，按需再查 `deck` 和 `map`。长局仍会累积对话上下文。

## 性能实测

使用上表中的模组版本，在独立游戏目录运行中文铁甲战士，进阶 0，种子 `12345`。采集 14 组画面，包含涅奥事件、地图、两场战斗中的 7 个战斗状态、战斗结算和选牌。

同一批样本按相同顺序回放。连续模式先读取一次 `state`，后续按 `act` 的返回规则渲染。用 `o200k_base` 对紧凑 JSON 和返回文本计数。

| 返回方式 | 14 次总 token | 平均每次 | 仅战斗平均 |
| --- | ---: | ---: | ---: |
| 原版 `get_game_state` 默认参数 | 16611 | 1186.5 | 1548.3 |
| 原版 `get_screen_state` | 4211 | 300.8 | 404.1 |
| Spire Lite 1.0 连续操作 | 896 | 64.0 | 81.3 |
| Spire Lite 1.1 独立读取 | 1127 | 80.5 | 98.4 |
| **Spire Lite 1.1 连续操作** | **735** | **52.5** | **70.1** |

在这批样本里，1.1 连续操作的状态正文比原版轻量读取减少约 **83%**，比原版完整读取减少约 **96%**，比 1.0 连续操作减少约 **18%**。

这些接口提供的细节不同。统计只覆盖状态正文，不含模型推理、工具参数、聊天消息、额外详情查询和协议封装。样本量有限，UUID、角色、牌组和场景都可能改变结果，无法据此直接推算整局费用或耗时。

## 故障排查

| 现象 | 处理方法 |
| --- | --- |
| Codex 找不到工具 | 运行 `codex mcp get spire_lite`，检查解释器和脚本路径，再新开会话或重启客户端 |
| 无法连接 `127.0.0.1:8080/mcp` | 确认已用 ModTheSpire 启动游戏并勾选两个模组。核对端口，确认没有其他服务占用 |
| 提示“未执行，先核对当前状态” | 服务刚启动或当前画面已变化。按最新快照重新决策 |
| 等待超时、断线、批次只执行一部分 | 先调用 `state` 核对结果，避免重复执行已生效的动作 |
| 看不到卡牌描述或完整牌组 | 使用 `detail` 的 `card p1`、`card c1` 或 `deck` |
| 直接运行 server.py 没有输出 | 服务在等待标准输入上的 MCP 消息。通常由客户端启动，无需手动常驻 |

后端只连接 `127.0.0.1`。端口按以下顺序确定。

1. Python 服务进程的环境变量 `SPIRE_PORT`。
2. Windows 的 `%LOCALAPPDATA%\ModTheSpire\MCPTheSpire\config.properties` 中的 `port`。
3. 默认端口 `8080`。

更改端口后重启对应的游戏或 MCP 进程。原模组有控制游戏的能力，请保持本机访问。

**已知限制。** 适配目标为 [MCPTheSpire 1.0.2](https://github.com/ifree/MCPTheSpire/tree/28b0ee6)。该版在 HTTP 线程读取游戏对象，画面切换时仍可能报错。为绕开结局分数读取问题，服务只报告 `GAME_OVER`，不推断分数或胜负。未逐一验证所有职业、遗物、特殊事件及多选组合。

## 开发与测试

| 文件 | 职责 |
| --- | --- |
| [server.py](server.py) | MCP 消息处理、本地 HTTP 调用、动作解析与状态校验 |
| [compact.py](compact.py) | 战斗和选项渲染、全局卡面压缩规则、物品变化、地图、牌堆及图鉴整理 |
| [test_server.py](test_server.py) | 模拟模组返回值，覆盖编号、压缩、全量语料回归、状态变化、失败恢复和分页 |
| [data/](data/) | 全量中文卡面语料、原始数据、生成/校验/评估脚本（运行时不读取，见下节） |

在仓库根目录运行离线回归测试，无需连接游戏或登录 AI 客户端。

```shell
python -B -m unittest -v
```

## 卡牌语料（data 目录）

`data/` 保存《杀戮尖塔 1》全部 370 张卡的卡面文本，用于设计、评估和回归测试 `compact.py` 的压缩规则。Spire Lite 运行时不会导入这里的数据。

```text
data/
├─ raw/       原始数据（下载所得，只读不改）
├─ scripts/   生成、校验、评估脚本
└─ results/   生成结果（最终语料与中间数值表）
```

### 文件

**原始数据 `data/raw/`**

| 文件 | 说明 |
| --- | --- |
| `zhs_cards.json` | 官方简体中文本地化原文（`NAME` / `DESCRIPTION` / `UPGRADE_DESCRIPTION`），423 个键，含已废弃与衍生牌 |
| `eng_cards.json` | 官方英文本地化原文，用于保留英文名与对照 |
| `wiki_cards.json` | 结构化卡表原始下载（370 条，含职业、颜色、稀有度、类型、耗能、升级耗能、基础伤害/格挡、英文描述） |
| `aeubanks_sts.tar.gz` | 反编译的游戏源码压缩包（抽取数值用；`extract_source.py` 会自动临时解压，也可手动解压到 `data/_src/` 复用） |

**生成结果 `data/results/`**

| 文件 | 说明 |
| --- | --- |
| `src_numbers.json` | 从游戏源码抽取的每张卡基础/升级数值（伤害、格挡、magicNumber、耗能） |
| `cards_zh.json` | 最终中文语料：370 张卡、740 条基础/升级卡面（已填入真实数值、剔除废弃卡） |

**脚本 `data/scripts/`**

| 文件 | 说明 |
| --- | --- |
| `extract_source.py` | 解压 `raw/aeubanks_sts.tar.gz`（或复用 `data/_src/`）并从反编译源码生成 `results/src_numbers.json` |
| `build_cards.py` | 把 `raw/` 的本地化文本、结构化卡表与 `results/src_numbers.json` 合并成 `results/cards_zh.json` |
| `eval_compress.py` | 用根目录 `compact.py` 对全量语料计算压缩率、分颜色统计和最长输出 |
| `validate_corpus.py` | 全量校验：数据结构、数值/文本自洽、升级描述规则、压缩保真（数字/状态/能量）、排版鲁棒性、运行时 `info()` 模拟 |

`cards_zh.json` 字段：`id`（游戏内部 ID）、`name`、`name_en`、`character`、`color`、`rarity`、`type`、`cost`、`cost_up`、`desc`（填好数字的基础卡面）、`desc_up`、`desc_raw`、`desc_up_raw`、`desc_en`、`desc_up_en`、`keywords`、`availability`、`values`（`damage/damage_up/block/block_up/magic/magic_up`）。`src_numbers.json` 还记录每张卡是否 `upgrade_desc`（源码 `upgrade()` 是否真的把描述切到 `UPGRADE_DESCRIPTION`）。

### 数据来源

1. **中文/英文本地化原文**
   - 仓库：<https://github.com/bowans/slay-the-spire-zht-localization>
   - 文件：`localization/zhs/cards.json`、`localization/eng/cards.json`
   - 说明：从游戏 `desktop-1.0.jar` 导出的官方翻译文本，含全部卡牌描述与升级描述，但不含耗能、类型、稀有度。
2. **结构化卡牌元数据**
   - 仓库：<https://github.com/klottick/spire-gym>，路径 `data/cards/cards.json`
   - 目标版本：原版《杀戮尖塔 1》PC v2.3；370 条记录（四职业各 75 + 无色/诅咒/状态 70）。
   - 许可：CC BY-SA 4.0（Slay the Spire Wiki 贡献者），仅取用耗能、类型、稀有度、基础伤害/格挡与英文名，中文描述以第 1 项为准。
3. **卡牌数值（`!D!` / `!B!` / `!M!` 与升级后数值）**
   - 仓库：<https://github.com/aeubanks/sts>（CFR 反编译的 PC 版源码，`cards/{red,green,blue,purple,colorless,curses,status,tempCards}/*.java`）
   - 规则：`this.baseDamage/baseBlock/baseMagicNumber = N` 取基础值；`upgrade()` 中 `upgradeDamage(k)/upgradeBlock(k)/upgradeMagicNumber(k)` 取升级后 = 基础 + k；`upgradeBaseCost(c)` 取升级后费用。
   - 运行时计算或在 `applyPowers` 中改写的少数卡（停顿、小刀、遗传算法、仪式匕首、灭除之刃、灼热攻击）在 `extract_source.py` 的 `SPECIAL` 表里人工核对；`deprecated/` 下同名旧卡已跳过（否则“暴怒”会取到旧版的 18 点伤害）。
4. 三个来源的卡牌键名（`game_id`）一一对应，370 条全部匹配成功；本地化中名称含 `DEPRECATED` 或描述为 `DEPRECATED` 的废弃条目已剔除。
5. **升级描述规则以源码为准**：只有 `upgrade()` 里把 `rawDescription` 设为 `UPGRADE_DESCRIPTION` 的 79 张卡才采用本地化的 `UPGRADE_DESCRIPTION`；其余卡升级后仍显示 `DESCRIPTION`，只是数值换成升级后的值。
   - 本地化文件里有 8 张卡的 `UPGRADE_DESCRIPTION` 是旧版本残留、源码根本不用（`Pray`/`Evaluate` 写“洞见+”、`CarveReality` 写“惩恶+”、`DeceiveReality` 写“平安+”、`ReachHeaven` 写“以暴易暴+”、`Double Energy` 漏了“消耗”、`Insight`/`WheelKick` 与基础文本相同）——已全部忽略，回退为基础文本套升级数值。
   - `Grand Finale` 的 `UPGRADE_DESCRIPTION` 实际是“不能打出的提示语”，`Body Slam` 的是追加在基础文本后的动态伤害提示，都不是完整升级卡面——同样回退。
   - `Rupture`（撕裂）官方简中把“获得 1 点力量”写死、升级后仍显示 1，按源码（`baseMagicNumber=1`，升级 `+1`）在 `build_cards.py` 的 `UP_FIX` 里补成占位符，升级文本显示 2。
6. 修复前把所有缺失的升级描述写成了空串（460 条里只有 190 条有 `desc_up`），把 `!M!` 用兜底 2 填充（审判被写成 ≤2，实际 30/40）；现在 740 条齐全且数值全部来自源码。

### 已知限制

- Spire Lite 运行时以游戏 `get_card_info` 为准；本语料用于设计、评估与回归压缩规则。
- 少数数值是运行时动态计算的，语料给出静态初始值或默认展示值：`灭除之刃` 的 `X` 次数按 1 记，`遗传算法`/`仪式匕首` 的成长值取初始值，`精神护盾` 的 `!B!` 仅出现在动态附加文本中、不参与卡面。
- 游戏内动态文案（如“已打出 N 张牌”）与 `EXTENDED_DESCRIPTION` 未纳入语料，规则未匹配时原样保留。
- 卡面文本来自 PC v2.3 对应的本地化版本；若游戏更新，重新下载原始文件替换 `data/raw/` 的内容后，依次运行 `data/scripts/extract_source.py` 与 `data/scripts/build_cards.py` 即可核对差异。
- `Rupture` 的 `desc_up_raw` 是按源码修正的模板，不是游戏 `get_card_info` 原样返回的升级描述（游戏该卡升级后文案本身少写了 1 点力量）。
- 默认数量“1 张/1 个”按既有压缩约定省略（如“小刀到手”“洞见入抽牌堆”“触发最右球被动”），≥2 的张数一律保留。

### 复现与评估

```shell
# 重新生成数值与 cards_zh.json（extract_source.py 会自动临时解压源码包，无需手工解压）
python data/scripts/extract_source.py
python data/scripts/build_cards.py

# 压缩率、分颜色统计、最长输出
python data/scripts/eval_compress.py

# 全量校验（数据层 + 压缩层 + 运行时 info 模拟）
python data/scripts/validate_corpus.py

# 离线回归测试（含 740 条全量语料检查）
python test_server.py
```

当前基线（`eval_compress.py` 输出）：370 张卡 / 740 条文本，压缩前 19,901 字符，压缩后 8,211 字符，保留 41.3%；单条最长 29 字符；0 条残留未压缩的数值模板。`validate_corpus.py` 共 22 项检查全部通过。

## 致谢

感谢 [ifree/MCPTheSpire](https://github.com/ifree/MCPTheSpire)、[ModTheSpire](https://github.com/kiooeht/ModTheSpire) 和 [BaseMod](https://github.com/daviscook477/BaseMod) 的开发者。Spire Lite 是独立的客户端适配项目。
