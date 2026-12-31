# Done — 已完成记录（倒序）

## 2026-12-26

### 17:35–17:5x · 用户用 `启动.cmd` GUI 实跑救援战：发现并修复[下一步]被吞、补 RaidEnd/请求-响应判定
- **GUI 实跑现场**（`logs/run_20261226_173534.log` 0B、`logs/action-journal.jsonl`、`logs/protocol-shadow/frames_20261226_173548.jsonl` 援助 + `frames_20261226_173631.jsonl` 自建）：
  - `rescue_aid` 全流程成功（后段 17:36:15 点[下一步]→[解放]→[关闭] 同坐标连点均生效）；
  - `rescue_start` 在 17:37:06 点完[下一步]（现场截图 0.992 命中按钮 @(1270,1302)）后游戏没吃掉这一下，旧代码只点一次、死等 `title_reward` 20s 超时整场失败；随后旧清理逻辑反复找[关闭]/点左上角(70,70) 也出不去，表现为「一下没成功后面全崩」。
  - 助手用 wrapper CDP（CSS 635,651）核对并手动完成 下一步→解放→关闭：页面进入「报酬一览」→奖励物品页→回到救援战入口页，游戏未卡死、奖励已领（AP 19/162、BP 13/20、货币 23,640，未花宝石）。
- **修复**：
  - `tasks/rescue.py::collect_reward` 改为点[下一步]后回读：仍停在挑战结果页（`title_result` 仍命中）就重新定位按钮再点，最多 3 次；已切走则只多等一会不再补点；3 次失败才报错并留现场 `next_step_fail`。
  - 新增 `core/shadow.py::active_stream()`：影子旁路启动时登记当前只读协议流，供执行器按动作查下行回执（只读，绝不发帧）。
  - `tasks/rescue.py` 接入请求-响应判定：`join_fast` 点[参加]后查 `M2C_JoinRaid`（Success/NoHp/NoBp 等）；`fight` 点[挑战]后查 `M2C_CreateRaid`（发起）或 `M2C_UpdateRaid`（援助），协议明确失败直接按原因 `Skipped`，不再靠模板猜；`wait_result` 轮询期间读 `M2C_RaidEnd`/`M2C_UpdateRaid.battleEnd` 记录权威结算（贡献/奖励数/排名/返 BP），按钮定位仍保留模板兜底。
  - 协议语义补齐：`M2C_RaidEnd`（`endPlay: RaidBattleEndPlay` → `raid_reward`，实帧 409B/302B 均解码成功）、`M2C_UpdateRaidContribution`（107B → `raid_contribution`）、`M2C_UpdateItem`（84B/111B → `item_update`，含 SettingId 1003/数量 36 字段回归）；`core/evidence.py` 新增/升级这三条 `verified=True`，`raid_reward` 主响改为 `M2C_RaidEnd`（`M2C_GetRaidReward` 保留兼容）。
  - 新增单测 `tests/test_rescue_reward_retry.py`（被吞重试成功 / 3 次失败报错 / 无流与有流协议回执），`test_evidence.py` 与 `test_protocol_state.py` 补 RaidEnd/贡献/道具用例；全量 **127 条通过**、compileall 0。
- **17:50 追加·筛选难度三连点修复**：用户反馈救援战援助在筛选难度处反复点同一按钮。查 `logs/action-journal.jsonl`：17:36:01–04 在 (954,865) 连点 3 次 = `FLT_DIFF["lunatic"]`。根因：`apply_filter` 用 `_green_ratio(box) > 0.15` 回读难度是否选中，但游戏难度选中态只是绿色描边+绿色字，整块绿占比远低于 0.15，导致已选中的 Lunatic 被判定「没选中」并补点两次。修复：门槛降到 `0.03`，补点时打印实际绿占比与期望，仍不符打 warning；单测仍 127 条通过。
- **17:55 追加·主线冒险/圣骑士送礼/体力领取接入请求-响应**：
  - 主线冒险：`sweep_batch` 点[使用N个]/[确定]前记 `protocol_mark()`，扫荡确认后查 `M2C_SkipStageBattle`，用回执 `times` 作为服务器确认的实际扫荡次数（与界面设定不一致时以协议为准并 warning，缺回执退回模板计次）；`challenge_once` 查 `M2C_CreateStageBattle`（ResultType Success=6；失败如 ApError 直接取消 AP 购买框并 Skipped）与 `M2C_VerifyStageBattle`（Success=0，记录 player_win/奖励）。
  - 圣骑士送礼：`_send_candy` 点确定前记 mark，礼物列表回来后查 `M2C_GiftHeroFeel`/`M2C_AutoGiftHero`，Result=Success 记录羁绊 OldGp→Gp 与道具数量，失败枚举直接判失败不计数。
  - 体力领取：`job_stamina` 点「一并领取」前记 mark，轮询 `M2C_GetActivityDailyAp`/`M2C_FreeApRecovery`/`M2C_ApRecovery`：Success 记 getAP/getBP/recoveryNum 并 count_done；AlreadyGet/AlreadyRecovery/ApMax/NoReward/CantGet 按已领/无奖励停手；无回执退回原弹窗提示判断。
  - 协议语义新增 `M2C_SkipStageBattle`/`M2C_CreateStageBattle`/`M2C_VerifyStageBattle`/`M2C_GiftHeroFeel`/`M2C_AutoGiftHero` 提取；`core/evidence.py` 新增 `story_sweep`/`story_battle_start`/`story_battle_verify`/`paladin_gift`/`stamina_claim` 5 个动作（`verified=False`，待下一轮安全任务实跑核对后升级）；单测 131 条通过。
- **18:0x 修复体力领取 NameError**：实跑报 `NameError: name 'time' is not defined`，根因是 `tasks/daily.py` 新增的协议回执轮询用了 `time.time()` 但文件里原本没有 `import time`；已补导入，131 条单测通过。注意报错发生在点击「一并领取」之后，该次点击已发出，游戏内可能已领到 AP 并停在回复弹窗，手动点确认/关闭即可，不影响明天重置。
- **18:15 修复主线选章把第16章误认成第15章**：18:10–18:11 实跑日志出现「当前已在第15章，跳过选章」，但用户截图实际在 `16-3-3 (Hard)`，结果在原 16 章地图上扫了 16-3-3、统计却记成 15-3-3。实测根因：`chapter_15_hard` 与 `chapter_16_hard` 整条 470×120 横幅的模板互相匹配达 **0.9932**（>旧门槛 0.985），旧 `already_on_chapter` 单模板判断直接误判。修复：新增 `detect_top_chapter()`——先在左上区域用整条横幅粗筛前 4 名，再用中间文字区 `(150,35)-(240,85)` 精判（同章 1.000、相邻 0.84~0.89；并要求领先第二名 ≥0.03，认不准就不认、老实开下拉框）；`select_chapter` 选完后回读顶部标签确认章号，不符重试一次、仍不符返回 False 停止而不是扫错章；新增 `tests/test_story_chapter.py` 3 条合成画面回归（16→16、15→15、空白不认）。同轮实跑确认 `paladin_gift`（M2C_GiftHeroFeel=Success 11097→11098）与 `story_sweep`（M2C_SkipStageBattle times=1）真实帧有效，证据表升 `verified=True`；134 条单测通过。
- **18:20 优化选章无谓滑动**：`_select_chapter_once` 原逻辑每次开下拉框都先「下滑 6 次回顶」再「上滑 12 屏找目标」，即使目标章已在视口（或 Normal 列表首行就是第1章）也白耗十几秒。改为：先看目标章行是否已可见，可见直接点；Hard 不在视口时先判断 `_list_at_top()`（第1章行模板可见就说明已在顶部），已在顶部就省掉 6 次回顶；逐屏上滑时命中立即停不再刷满 12 屏；Normal 首次直接取可见首行，只有选错后的重试才滚到顶。新增 3 条滚动跳过单测，全量 137 条通过。
- **18:28 主线收尾直接点底部首页**：18:24 实跑扫完 1 次后日志显示 ensure_home 先点了 `btn_back_relic` + 两次左上角 (70,70)，第 4 轮才点到首页（多耗约 25s）；页面压暗时 `tab_home` 模板分低于 ensure_home 的 0.82 门槛所以被跳过。新增 `tasks/main_story.py::_finish_home()`：收尾先在左下导航区以 0.55 放宽阈值找 `tab_home`，找不到就直接点首页模板中心固定坐标 (310,1345)，等 `is_home`/CONNECTING 确认；失败才退回 ensure_home 兜底。同轮日志也确认选章修复生效：顶部识别第16章（0.994，次优第15章 0.888）→ 正确切到第9章 → 扫荡成功；新增 1 条收尾单测，全量 138 条通过。
- **19:05 修复「没能进入主线故事页」假失败（19:00 实跑）**：用户重启助手后实跑主线 2 次，8 秒即报失败 `total:0/2 没能进入主线故事页`。现场截图 `logs/fails/190046_story_enter_failed.png` 实测 `title_adventure=1.000`、`btn_mainstory_entry=0.961`，其实已经停在冒险页！根因：① 19:00:43 第一次点[冒险]被窗口最小化恢复吞掉；② 19:00:44 第二次点才进冒险页；③ 19:00:46 第 3 轮（最后一次）刚好在转场后看到冒险页，走 `else` 分支等到入口出现后 `continue`，`for attempt in range(3)` 次数用尽直接退出循环，根本没点 MAIN STORY。修复 `tasks/main_story.py::enter_story_page`：改为 45 秒内按页面状态推进的 `while` 循环，冒险页/MAIN STORY 入口出现后继续下一轮真正点入口；冒险最多重试 4 次、入口最多 3 次防死循环，点击入口后 12 秒内确认 `title_mainstory`，超时留现场再重试。新增 `tests/test_story_nav.py::StoryTransitionTests` 复现「最后一次重试遇到转场后仍会点 MAIN STORY」；全量 **145 条单测通过**、`compileall` 0。当前游戏已由助手收尾回到主页（AP 106/162，未消耗）。
- **18:40 修复主线扫荡数量只加到 1 + 收尾在详情页误点掉落物**（18:29 实跑用户反馈「点错，还是要先关闭弹窗，而且两次只执行了一次扫荡」）：
  - **问题① 数量调不上去**：日志 `set_count(2)` 点加号 (2210,845)/(2226,850)/(2196,840) 三次都没反应，误判「体力只够 1 次」，只扫了 1 次（`M2C_SkipStageBattle times=1`，AP 剩 96 实际体力充足）。实拍详情页并用模板实测：游戏区内部基准坐标下加号圆心是 **(2186,848)**、减号 **(1715,847)**、RESET **(1620,847)**、使用按钮 **(1986,873)**；旧写死坐标整体偏右 24~70px，点在了按钮外。修复 `tasks/sweep.py`：加号/减号/RESET/使用按钮及 `use_point()` 优先用 `dev.find` 返回的实测圆心（并保留修正后的兜底常量），数量回读框扩到整条按钮 `(1790,828,390,88)`。现场只读检查时用 CDP 在详情页实际点了加号圆心：使用数量 1→2、RESET 2→1，AP 始终 99/162 未消耗，证明圆心正确；随后已把数量归回 1 并回主页。
  - **问题② 收尾点错**：`_finish_home` 在关卡详情页直接点 (310,1345)，那里不是导航栏而是「掉落物·雷格币」，点开物品详情弹窗，随后兜底流程耗 76s 才回主页。修复 `tasks/main_story.py`：新增 `_on_story_detail()`；若还在详情页（`btn_story_teams`/`btn_story_sweep_once` 命中）先点一次 `dev.back()`（btn_back_relic）回到关卡列表，再宽松匹配/固定坐标点底部[首页]；两次返回仍离不开详情页就绝不盲点底部、直接交 `ensure_home` 兜底。补测试 `tests/test_story_chapter.py::FinishHomeTest` 三条（不在详情页直点首页、详情页先返回一次、卡详情页不盲点）。
  - **验证**：新增 `tests/test_sweep_adjust.py` 4 条（加号/ RESET 用实测圆心、use_point 用实测中心、无匹配走兜底）；全量 **144 条单测通过**、`compileall` 0。当日未重复消耗体力；诊断中曾误触 Normal 剧情关，已 SKIP 回主页（未扣 AP/宝石/扫荡券）。**注意**：当前运行的助手进程（18:29:53 启动）仍是旧代码，需关掉助手窗口重开 `启动.cmd`（游戏窗口不用关）才生效。
- **未完成/遗留**：T10 已接入救援战/主线冒险/圣骑士送礼/体力领取四条流程（点按钮前记 `stream.seq` → 等对应下行回执，失败退回模板），任务领取/信件/派遣/竞技场等其余流程仍走模板 + shadow；主线/送礼/体力新增的 5 个证据规则尚未用真实帧验证（`verified=False`）；每日限次任务当日未二次实测；新建 `tests/test_rescue_reward_retry.py` 尚未在 README 测试清单列出。

### 16:5x–17:30 · 救援战全链路真实帧 + T6 本地引擎 wasm 只读桥打通
- **schema/codec 重大修复**：
  - dump.cs 把嵌套枚举写成顶层 `M2C_JoinRaid.Result`，WebGL 运行时真实名是 `GameCore.Raids.M2C_JoinRaid+Result`，且类 typeCode 哈希依赖字段类型字符串。修正 `E:\Temp\ky_build_types.py`（nested alias + 仅对字段类型实际变化的类重算 typeCode），重建 `assets/protocol_types.json`（1493 类型，434,977B）。真实 `M2C_JoinRaid` 响应 typeCode=`0x826aa9e0`（旧值 `0x60fa8610`/`0x183ea184` 错误），枚举 token=`0x40233ef0`。
  - `core/protocol_codec.py`：`0xffffffff` 作为 null 占位扩展到数组/字符串；`enum_name` 支持 `+`/点号嵌套枚举名。
  - `core/protocol_stream.py::_connect`：对 wrapper `Target.setAutoAttach(flatten=True)`，使嵌套 player WS 帧可达（当前实测 wrapper 会话直接收到全部上下行帧）。
- **救援援助全流程实测（只读旁观 + 用户授权的游戏内点击）**：救援清单刷新 → 参加 → 编队 → 挑战。曾遇远端 BOSS 被讨伐回 `M2C_JoinRaid` result=5 `NoHp`（画面 toast「BOSS已被讨伐」）；换存活目标后成功：`C2M_JoinRaid`(66B) → `CharacterAp/Bp/CharacterResource/AccountResource` + `M2C_JoinRaid`(6815B) result=1 `Success`（完整 `RaidClient` 含 Dmgs/Helps/MainHero 解码 0 尾随）；随后 3 条 `M2C_UpdateRaid`（result=5 `Success`，raid HP 189403939→180766267→180646394，HelpNum 6/7）及上行 `C2M_UpdateRaidHelp`(52B) 解码成功。奖励页流程「下一步→解放→关闭」回清单，期间只看到 `C2M_SendUpdate`，未捕获 `M2C_GetRaidReward`。
- **发起自己的救援战全流程实测**：救援清单 → 首页 → 冒险 → 特殊关卡 → 救援战 → 火（Lunatic，BP 消耗 2）→ 挑战 → 编队页 → 最终点「挑战」：`C2M_CreateRaid`(65B) → `M2C_UpdateItem`(84B，道具 SettingId 1003 数量 36) + `M2C_CreateRaid`(5359B) result=4 `Success`（raid Id `3163df08ef545644040164b8a2205a19`，HP 200,000,000，HelpNum 1/20，ArriveId 1101）+ `M2C_Response`；战斗期间 6 条 `M2C_UpdateRaid` 与 `C2M_UpdateRaidHelp(52B)`→`M2C_UpdateRaidHelp(32B)`（friend/guild/worldHelp 全 True）解码成功；战斗结束画面「挑战结果」→「下一步」→ 报酬一览 →「解放」→ 奖励物品页 →「关闭」回清单，全程未再出现 `M2C_GetRaidReward`（报酬展示不依赖该下行帧）。
  - 本轮消耗：援助 BP 2 + 发起 BP 2（17→15? 画面最终 AP 12/162、BP 15/20、货币 23640 未变，未用宝石）。
  - 遗留上行：`C2M_UpdateRaid` 解码报 `trailing 129 bytes`；战斗上行 `GameCore.Battles.BattleCommand` token mismatch（`got 0xadb03df0 want 0x660dedd4` at 193）；均不影响下行判定。
- **证据表升级**：`core/evidence.py` 中 `raid_join`、`raid_update`、`raid_start`（result=4 Success）、`raid_help_set`（responses 加 `M2C_UpdateRaid`，布尔回读）标 `verified=True`；`raid_reward` 保持 False。`tests/test_evidence.py` 白名单更新 + 新增 CreateRaid/UpdateRaidHelp 用例。
- **T6 `core/engine_bridge.py` 完成并现场实测**：
  - 根因：wrapper 全局 `gameInstance` 在页面脚本里 `var gameInstance = null` 从未赋值；`unityFramework` 也为空；旧探针只在 wrapper 主世界/孤立世界 queryObjects 因此恒 0。改为在 wrapper target 上按 `executionContextId` 1..24 扫描，命中含 1 个 `WebAssembly.Memory` + 1 个 `WebAssembly.Instance` 的玩家帧主世界（当前 `contextId=4`）。
  - 实现只读 API：`heap_stats()`、`read_bytes(addr,n)`（单次上限 1MB）、`read_cstring(addr)`、`find_pattern(pattern,start,end,scan_bytes,max_hits,step)`（页面内扫描只回地址，默认最多扫 128MB，支持 hex/文本/字节模式）、`capabilities()`（`write_memory/send_message/invoke_export` 均 False）；不调用 `Runtime.enable`、不调 wasm 导出函数、不写内存；连接失效自动重挂，每次访问重建 `Uint8Array` 视图防 `memory.grow` detach。
  - 现场实测：线性内存 **1,147,994,112 B（≈1.07GB）**，wasm 实例 612 导出（610 函数 + memory 导出 `bk` + table 导出 `Ak`）；`read_bytes(0x100000,16)` 往返 ≈1ms；`find_pattern("Unity", scan_bytes=64MB)` 0.01s、`"PS8"` 0.08s、无命中全扫 64MB 0.19s。
  - 新增 `tests/test_engine_bridge.py` 6 条（FakeCDP 离线测试上下文发现/读取/扫描/上限/重挂/无页面报错）。
- **验证**：全量单测 **122 条通过**（原 116 + engine_bridge 6；codec/state/evidence 本轮补充用例），`compileall` exit 0；新增 `tools/verify_live.py` 现场只读体检（引擎桥内存/导出/读字节/找 `Unity` + 等待 `C2M_SendUpdate` 心跳，实测 PASS）；用户数据文件未改；未发送/重放/伪造协议帧，未改内存。原始帧样本仅留在 `E:\Temp\ky_raid_*.jsonl`（敏感，不入库）。
- **遗留**：① 引擎桥尚未接入业务状态读取（下一步需定位 IL2CPP 对象布局/字符串，才能替代模板判定）；② `raid_reward` 未验证；③ 上行 `C2M_UpdateRaid`/`BattleCommand` 解码未闭合；④ 除 6 个救援相关动作外，其余证据动作仍待真实帧对账。

### 13:05–13:22 · 协议链路突破：CDP Network 域读到活 WS + 嵌套类型/枚举名 schema + 影子旁路接入
- **现场只读突破（T5/T7）**：两级 iframe 的嵌套 player 拿不到 WS 引用；改为给外层 iframe target 打开 CDP `Network` 域后，Chrome 直接推送该 target 内 socket 的 `Network.webSocketFrameSent/Received` 事件（二进制 payloadData 为 base64），无需注入、无需页面上下文。实测 45s 内每约 30s 捕到一条客户端上行 `C2M_SendUpdate`（17B，0x650e4ad4），用 `core.protocol_codec` 解码成功；下行帧需游戏界面互动或下一轮任务运行时由旁路自动记录（本次未点游戏界面、未消耗次数/宝石）。
- **`tools/protocol_sniff.py`** 重写为 CDP Network 域只读采集（attach 顶层页 + 游戏 iframe target，去重、解码、落 JSONL，`--types-only` 保留），`decode_ws_event()` 抽到 `core/protocol_stream.py` 共用。
- **`core/protocol_stream.py`**：`ProtocolStream` 后台收帧管道（断线自动重挂、`wait_for(type, timeout, direction, since_seq)` 事件驱动并发等待、喂 `ProtocolState`/`ShadowRecorder`），配 5 条离线单测 + 现场心跳等待实测通过（`wait_for("C2M_SendUpdate", direction="up")` 在 30s 内命中 1 帧）。
- **schema 补全**：`assets/protocol_types.json` 升级为 **1493 类型**（1201 class + 290 enum + 2 struct，339KB→399KB）：
  - 修复 `dump.cs` 嵌套点号类型解析（`M2C_AccessoryDecompose.ResultType` 等，dump 共解析 1762 enum/981 struct）；字段类型全表可算 token（0 未解析、0 占位 `System.Object`）；
  - 按 APK dump 公开实例字段过滤 web metadata 混入的 static/const/private 字段（如 `PartySkillData.MAX_SLOT` 常量不再混进 schema）；
  - 新增 **267 个枚举成员名→值表**（如 `M2C_GetAllQuestReward.ResultType Success=1`、`M2C_GetQuestReward.ResultType Success=3`、`M2C_FinishExpedition.ResultType Success=9`，成功值不再猜 0）；`ProtocolTypes.enum_name()` 可按枚举类型+值查成员名；
  - 历史真实帧复验仍 **12/14** 成功（2 条未解仍是客户端上行 `0xa196c8bc` 25B）。
- **语义层扩充（T4）**：`core/protocol_state.py` 在已有 6 类真实帧消息外，离线补充：任务奖励（`M2C_GetQuestReward` / `M2C_GetAllQuestReward` / `M2C_LoadQuest`，统一任务归一与奖励回读）、信件（Load/GetMailItem/DeleteMail）、派遣（Load/Update/Start/Finish/Speed/Cancel）、活动登录（Load/UpdateActivityLogin）、AP/BP 恢复（Ap/Bp/FreeApRecovery、GetActivityDailyAp）、竞技场开局（CreatePvpBattle）、以及通用 M2C `Result/result` 回执提取（`result_name` + `success` 按枚举名 Success 判定）。`ProtocolState` 增加 `mail/expeditions/activity_login/latest/acks`；新提取器尚未用真实下行帧验证，文件头已明确标注，解码器严格 token 校验失败即报错降级。
- **证据期望表（T9）**：新增 `core/evidence.py`：16 个动作的回执期望清单（responses / success_rule / readback / verified=False），`match_response()` 对账回执并读回字段，`wait_expectation(stream, action, timeout)` 直接挂 `ProtocolStream.wait_for`；5 条单测（含所有期望响应类型必须在 schema 中存在的校验）。
- **影子旁路接入（T8）**：新增 `core/shadow.py`（`shadow_session` 上下文；默认 `protocol_evidence: shadow`，`off` 可关；协议流失败静默降级、不影响模板路径任何决策），已接入 `run.py cmd_run` 与 `gui_server.py _worker` 的 `run_jobs` 外层；落 `logs/protocol-shadow/shadow_*.jsonl`（语义证据）与 `frames_*.jsonl`（仅类型/长度摘要，不含字段值与原始字节，含未映射下行类型统计）。`config.yaml` 未改（默认走 shadow）。
- **验证**：全量单测 87→**112 条全过**（新增 codec 3、sniff 4、stream 5、shadow 4、state 4、evidence 5），`compileall` 通过，`import run, gui_server` 通过；用户数据 `config.yaml`/`tasks/selection.json`/`order.json`/`options.json` mtime 未变；未点游戏界面、未消耗次数/宝石；工作区敏感采样未入库。
- **遗留/风险**：① 新语义提取器与期望表尚未用真实下行帧逐条对账，等下一轮任务运行（默认自动开 shadow 旁路）或用户打开信件/派遣/任务页后按 `frames_*.jsonl` 未映射统计补证；② `dump.cs` 继承字段尚未合入 schema（如 `MailSaveData : MailData`、`ExpeditionSaveData : ExpeditionData`），当前只含声明字段，遇派生嵌套类型可能 token/字段不符而解码失败（严格报错降级、不会静默误判），待实帧确认继承字段是否上线再补；③ 上行 `0xa196c8bc`（25B）仍未知；④ 引擎桥 T6 未开始（本次在 wrapper 会话 `Runtime.queryObjects(WebAssembly.Instance.prototype)` 返回 0，player 闭包内 wasm 实例引用获取需再探；协议主线不受影响）。

### 13:02–13:25 · 协议语义层入库 + 每日限次约束（离线可验证部分）
- **约束确认（写入规则）**：部分任务每日只有 1 次机会，当天不能拿真实任务做完整复测；验收只用已有日志、离线合成/历史实帧单测与次日自然重置后的运行；**任何情况下不花宝石购买次数**。
- 新增 `core/protocol_state.py`（纯本地、只读）：
  - `extract_evidence(msg)`：把解码消息归一为语义结构，已覆盖 `CharacterAp`(AP/回满时间)、`CharacterBp`(BP/回满时间)、`AccountResource`(FreePoint/UsedFreePoint/29 条限时道具)、`CharacterResource`(Lv/Exp/Money/BattlePower/Flag/MainHeroId 等)、`M2C_UpdateQuest`(QuestData 列表)、`M2C_Response`(request_id)。
  - `ProtocolState`：线程安全累积最新只读状态（AP/BP/账户资源/角色资源/任务按 (CharacterId,SettingId) 合并/最近响应/各类型计数）。
  - `ShadowRecorder`：影子模式语义证据落盘（JSONL，不含原始 payload/token，带计数），供后续 T8/T9 对账复用。
- 新增 `tests/test_protocol_state.py` 5 条（AP/BP、账户限时道具、任务合并、角色资源+响应+未知消息忽略、影子落盘）；全量单测 **87 条通过**，`compileall` 通过。
- 只读现场确认：游戏仍停在本页主页且在线（只读截图核对，未消耗任何次数/宝石）；但当前会话是两级 iframe（`game_webgl.html` → `game_webgl_player.html`），`tools/protocol_sniff.py` 在 wrapper 上下文 `Runtime.queryObjects(WebSocket.prototype)` 拿不到 player 里的活 WebSocket（INSTALLED []，已加 WARN）；CDP `Input.dispatchMouseEvent` 的试探点击未生效、页面状态未变；`Network.enable` 未捕到 WS 帧（无有效流量触发，待下次适配后验证）。原生 WS hook 离线解码不受影响（已入库的 12 条历史下行帧照常解码）。

### 12:44–12:57 · 模板清理第二轮 + 协议只读解码器入库（T1/T2/T3）

**A. 模板清理第二轮（T22b）**
- 复查上一轮列的「44 个非 rec_ 旧核心模板」：其中 `chapter_row_{c:02d}_hard` / `chapter_XX_hard`（`tasks/main_story.py`）与 `maze_kind_{kind}`（`tasks/labyrinth.py::KING_TPL`）为动态拼名在用，**保留**。
- 实际删除 5 个确无引用模板（png+json）：`btn_chapter_left`、`btn_chapter_right`、`btn_sweep_max`、`empty_hint`、`title_story_detail`；另删备份残留 `maze_jiahu_title_generic.bak.png` 与已废弃录制 `tasks/recipes/task_23.yaml`（内置 `task_23` 已替代）。
- 备份仍在 `logs/backup/templates_deleted_20261226.zip`；基线缺失文件补写 `absent:<sha>` 防热更新回灌；`assets/templates` 574→563 条目。

**B. web 版协议类型表 + 只读解码器入库（根治「准确率低」的地基）**
- `assets/protocol_types.json`（339KB，schema=1）：**1272 个类型**（1201 个协议/嵌套类、69 个被引用枚举、2 个结构体）的 web 准确 typeCode → 字段 schema；仅类型名/字段名/类型，不含任何协议正文或账号内容。
  - 由 web `global-metadata.dat`（IL2CPP v29）的 18489 个 typeDef 与 APK `dump.cs`（9395 类型）按全名+字段对齐生成：对齐 3313 个类、952 个 typeIdx→类型映射；`C2M_*/M2C_*` 797 类全部覆盖（793 直接算出，4 个 web 多出静态常量的类回退 APK 字段），另扩到全部 1202 个 `ProtocolBase` 子类（1186 个算出）。
  - **关键发现**：web 版对可空类型规范化不同——`Nullable<Guid>` 在哈希串里是 `System.Guid?`（不是 APK 的 `GameCore.X.Nullable<Guid>`）。修正后 10 个含可空字段的类 code 与 APK 不同且与实帧吻合（含 `CharacterResource`: APK 0x5843577c → web **0xc19422c8**）。
  - 6 个已知实帧 typeCode 全部命中：`CharacterAp 0xeea5b5b8`、`CharacterBp 0x0a78c930`、`AccountResource 0xb88ead80`、`M2C_Response 0x472af2c0`、`M2C_UpdateQuest 0xb0720ed4`、`CharacterResource 0xc19422c8`。
- `core/protocol_codec.py`：纯本地只读解码器（LZ4 block 解压 + 帧头拆分 + ObjectSerializer 解码）：
  - 线格式实测确认并实现：`[u32 A][u32 B][u32 C][body]`；body B==C 明文否则 LZ4 block；payload = `u32 typeCode + u8 0x00 + 字段值…`；每个字段 `u32 类型token + 值`；对象 `token + 0x00 + 字段`；数组 `token(元素|1) + u32 数量 + 每项[元素token+值]`；枚举 `token + 底层原始类型`；`Nullable<T>` → 4 字节 0 表示 null，否则 `token(T)+值`；**字符串 = token + u16 大端长度 + UTF-8**（由 AccountResource.LimitedIaps[].ProductId 实帧确认：`00 0e "kyoWEB_time_AP"`）；DateTime = `u8 kind + u64 ticks`；Guid = 16B。
  - 用工作区真实采样 `ws_frames_task.jsonl` 验证：**12/14 帧完整解码且 0 尾随字节**——CharacterAp、CharacterBp、CharacterResource（18 字段含 Nullable<Guid>）、AccountResource（29 个 LimitedIap 含字符串/数组/DateTime/Boolean）、M2C_UpdateQuest（19 个 QuestData 含 QuestStatus 枚举/DateTime）、M2C_Response；未解的 2 帧是同一条 sent `0xa196c8bc`（25B，结构为 tc+00+Guid token+16B，疑似客户端请求壳/心跳，单 Guid 类均不匹配，保留 unknown 不阻塞）。
- `tools/protocol_sniff.py`：CDP 只读 WS 嗅探探针（与 `ws_probe.py` 同挂接方式，`send` 只被动旁观原样转发；二进制帧 → `core.protocol_codec` 解码 → 写 `logs/protocol-shadow/proto_*.jsonl`，控制台仅打类型摘要；`--types-only` 可只记类型长度）。尚未在本次运行（未点游戏界面），作为 T7 的可用入口。
- `tests/test_protocol_codec.py` 新增 7 条（原始 token/真实 typeCode 映射/合成往返 6 类含数组对象字符串可空/Nullable null/未压缩+LZ4 帧/错误路径/类型表不含敏感字段无关检查）；全量单测 **82 条全过**，无用户数据改动。

### 12:42–12:43 · 清理「已删除任务」的录制模板（T22）
- 背景：控制面板删任务时只删 `tasks/recipes/*.yaml`，模板按设计保留（`web/app.js`：「模板文件会保留」），于是删掉/替换掉的录制任务模板一直堆在 `assets/templates/`。
- 判据：收集 21 个当前可加载任务（内置 + 现存活录制 yaml）的 `needs`，加上 `tasks/*.py`、`core/*.py`、`tools/*.py`、`gui_server.py`、`run.py` 非注释代码里直接引用的模板名，作为「在用集合」；`rec_*` 模板不在集合内的视为已删任务遗留。
- 结果：备份 `logs/backup/templates_deleted_20261226.zip`（5.31MB，可随时还原）后删除 **122 个模板（244 个 png+json，5.48MB）**：
  - 已删除/已被内置任务取代的录制任务：`rec_raid战_*`（10）、`rec_task_1_*`（5）、`rec_task_22_*`（6）、`rec_task_23_*`（14，录制版游戏登录已被内置 `task_23` 取代）、`rec_task_24_*`（10）、`rec_task_25_*`（9）、`rec_周回boss挑战_261118_*`（17）、`rec_活动boss扫荡_261111版本_*`（15）、`rec_活动周回_1111版本_*`（10）、`rec_游戏登录_01`（1）、`rec_自动周回_*`（9）、`rec_自动周回_261125_*`（10）；
  - 存活任务里旧录制步残留：`rec_task_21_13..16`（4）、`rec_任务奖励领取_06`（1）、`rec_竞技场3v3快速战斗_10`（1）。
- 防回流：`tasks/.content-state.json` 热更新基线保持原样（已记录的 sha 会被 `core/hotupdate.py` 判成「用户删的，不塞回」）；基线里没有的 38 个 `rec_task_24/25` 文件补写 `absent:<sha>` 标记，同步检查也不会再下回来。
- 校验：`assets/templates` 剩 574 个条目（291 png）；21 个任务 `needs` 缺失模板 **0**；`selection.json` 的 21 个 key 全部可加载；`unittest` 75 条全过；`compileall` 通过。
- 未动（等确认）：44 个非 `rec_` 的旧核心模板（`chapter_*`/`chapter_row_*` 16+16、`maze_kind_*` 6、`btn_chapter_left/right`、`btn_sweep_max`、`empty_hint`、`title_story_detail`）与备份残留 `maze_jiahu_title_generic.bak.png`；它们不属于「已删除任务」，其中部分可能被旧的冒险/迷宫分支逻辑按前缀拼名用到，未敢一并删。录制版 `tasks/recipes/task_23.yaml` 仍在（每次加载提示「key 重复，跳过」），要不要一并删也可再定。

### 12:24–12:42 · 第一轮止血优化 + 基线失败根因逐个修复（已入库代码）
> 依据：基线日志 `logs\run_20261226_071232.log`（21 任务 / 1427s；迷宫任务 647s，其中 30 次房间扫描各 12–15s ≈ 400s）与 5 张实拍失败现场图（`logs\fails\`）。

1. **迷宫房间扫描提速（`tasks/labyrinth.py`）**
   - `_match_all` 从「每个尺度都在 2560×1440 全图 matchTemplate」改为「半分辨率粗搜（门槛 `th-0.10`，每尺度仍取前 `per` 个峰）→ 候选点回全分辨率、用原尺寸模板在小 ROI 里精修复核（判定门槛 `th` 与原实现相同）」，并加同帧灰度/降采样缓存（按 `cap.seq`）与按「模板×尺度」缓存。
   - 离线对拍（真实 maze 模板 × 3 组合成布局）：旧/新命中集合完全一致；5 模板×多尺度总耗时 **5.94s → 1.51s（3.9×）**。预计单次房间扫描 13–15s → ~3.5–4s，整轮迷宫省 **≈300s**（1427s → ~1100s 量级，实际以下一轮真实运行日志为准）。

2. **「挑战结果」模态识别（`core/flows.py`，基线 fail 根因）**
   - 07:23:46 现场图 `072346_home_fail.png` 是「挑战结果」模态（救援战·想），`title_result` 在该图 **0.995**、其它 6 张截图 ≤0.50；此前它不在 `_known_overlay` / `RESULT_TITLE_SIGNALS` 里 → `ensure_home` 只反复点左上角返回，8–9s 一轮空转，随后进救援清单也被它挡住 → 「救援清单右上角没找到[筛选]」失败。
   - 修复：把 `title_result` 加入结算浮层与结算信号；该页 `yice_close_word=0.998`、`btn_close_reward=0.998` 可准确定位[关闭]（实测匹配中心 (1281,1301)）。

3. **救援清单防盲点（`tasks/rescue.py`，基线 fail 连锁根因）**
   - 07:22:31 点[筛选]后 15s 困难勾选读数异常，随后一路盲点固定坐标（疑似筛选面板未打开，误触进救援战）→ 4 次返回无效 → 卡在挑战结果模态。
   - 修复：`apply_filter` 点[筛选]后比对开面板前后的画面签名（差异 <0.10 视为未打开：重点一次，两次仍无变化就抛 `NotFound` 并留现场图，绝不盲点坐标）；[确定]后 4s 内确认回到救援清单否则抛错；`enter_rescue_list` 点[救援战]后轮询确认到达清单，最多重点一次。

4. **游戏登录任务抗弹窗（`tasks/login.py` / `tasks/daily.py`，基线 unknown 根因）**
   - 07:13:10 实拍 `071317_timeout_rec_task_23_04.png` 停在「活动登录奖励」GET 盖章页（无 NEXT/关闭按钮），录制版 `task_23.yaml` 等第 4 步模板超时 → 结果未知。
   - 修复：把「游戏登录」由录制 yaml 换成内置 `tasks/login.py::job_login_bonus`（key 仍 `task_23`、任务名不变，用户 selection/order 不动；录制 yaml 因 key 重复自动跳过）；从实拍图裁出 `assets/templates/title_event_login.png`（活动页 **1.000**、其它页面 ≤0.43），清弹窗循环识别到它 → 等 1.2s 盖章动画后试点安全位置直到画面变化；`wait_first_screen` / `home_really` 同步把该无按钮页视为弹窗。

5. **异策战结算提前收尾（`tasks/yicezhan.py`）**
   - `close_results` 关完一页后若连续 3 轮（~1.5s）确认已在活动列表且无结算信号，立即结束，不再等满 6s（基线每次异策战约 6 个结算页、各白等 ~7s ≈ 40s/轮；日志里「下一页结算没等到」消失）。

6. **测试与回归**
   - 新增 `tests/test_optimization_20261226.py`（9 条：粗细匹配对拍/帧缓存/浮层识别与关闭定位/筛选面板签名判定/登录任务注册与活动页识别）。
   - `python -m unittest discover -s tests` → **75 条全部通过**（1.5s）。
   - 未改用户数据：`config.yaml`、`tasks/options.json`、`tasks/selection.json`、`tasks/order.json` 均未动；未调用日志清理。

7. **诚实记录未决项/风险**
   - 派遣「点『是』再派遣后 6s 内没认出 `btn_accel`」→ 未知（基线 unknown 之一，无现场图，未动代码，留给协议回执确认）。
   - 本轮提速只覆盖迷宫扫描与异策战早退；全局 `tap` 后 0.55–1.10s 停顿（≈80s/轮）未动（161 处调用，怕连点被吞反而降准确率）；协议全量解码（T1/T3）与引擎桥（T6/T7）仍是下一步主线。
   - 12:21 误删旧日志事故（R4）不可恢复，仍在 todo 风险里保留。

### 12:21–12:23 · 实测解出 WS 帧格式（只读）
- 在已登录的 player 页面安装只读 WS hook（被动 `message` + 包装 `send` 原样转发），通过工具自身 Device 点击一次「任务」页并返回「首页」，采集到 14 条帧（去重 7 条）。
- 帧结构确认：
  - `[u32 A][u32 B][u32 C][body]`，其中 `A = 8 + C`，`B = 解压后 payload 长度`，`C = body 长度`。
  - `body` 为 **LZ4 block**（无帧头）：`C=42→B=52`、`160→181`、`722→1989`、`494→1685` 解压后字节数全部等于 B；`B==C` 的心跳/小帧不压缩。
  - 解压后 payload **前 4 字节（小端）= 协议 typeCode**：实测 `d40e72b0 → M2C_UpdateQuest`、`c0f22a47 → M2C_Response`。
- 其余帧（0/2/4/6/8）首 4 字节未命中 APK 版 797 表 → 推断 web(1186) 与 APK(1223_127_1) 部分类字段签名不同，需要 web 端 metadata 重算（已列 T1）。

### 12:15–12:19 · 实测本地引擎可挂接（只读，无游戏副作用）
- 在 `game_webgl_player.html` 上下文验证：
  - `Runtime.queryObjects(WebAssembly.Instance.prototype)` 直接拿到活 wasm 实例：612 个导出（610 函数 + memory + table），内存 `bk` 741,474,304 字节（会 grow）；
  - 页面内 fetch 当前 `.../1186/webgl.framework.js` 得到映射：`memory=bk`、`_malloc=vk`、`_free=wk`、`_SendMessage=fk`、`_SendMessageString=ek`、`_SendMessageFloat=dk`、`___wasm_call_ctors=ck`（可运行时获取，无需写死）；
  - 调用 `vk(16)` 返回有效指针、`wk` 释放成功；`_SendMessage*` 存在但未调用；
  - 活 WebSocket：`wss://ps8eprodloadbalance.funyoursgames.cc/`（连接 state=1），可被 JS 侧只读挂钩。

### 12:10–12:15 · 离线确认 WebGL 构建与协议同源性
- 从 `web_cache\original\webgl.data` 提取 `Il2CppData/Metadata/global-metadata.dat`（14,460,744 字节，魔数 `af 1b b1 fa`，IL2CPP v29）到工作区临时文件。
- metadata 含 802 个 `C2M_*/M2C_*` 名称；与 APK `protocol_map` 的 797 个名称交集 **797/797**（APK-only 0，web-only 5 为字符串拼接伪名）。
- `webgl.wasm` 612 导出全为压缩短名（无 name section、无 il2cpp_* 反射导出）；`webgl.framework.js` 466KB 暴露 `Module.SendMessage` 等。

### 12:05–12:12 · 架构对照与基线量化（分析）
- 对照 Dustweave-Lite 源码：`SharpMonoInjector` 注入 + Harmony + `Canvas.willRenderCanvases` 每帧 Tick + `ExecuteEvents` 直接调按钮 + `Evidence.cs` 挂 `NetworkManager.Send` 回执 + `contract.json`（签名/方法体哈希绑定混淆符号）；全仓库 0 处模板匹配/OCR。
- KyHelper_Web 基线（`logs\run_20261226_071232.log`）：21 任务 / 1427s；~96 次点击、99 次匹配；ok 17 / unknown 2 / skip 1 / fail 1；≥3s 间隔合计约 1123s（~79%）；其中迷宫房间扫描 31 次 × 13–17s ≈ 430s（根因 `tasks\labyrinth.py::_match_all` 全图 2560×1440 × 7–11 尺度 × 5 模板 ≈ 39 次 `matchTemplate`/次）；点击后固定停顿 0.55–1.10s ≈ 80s。

### 12:00 前后 · 环境与工具链确认
- `F:\...\APP\_Reverse\symbols\dump.cs`（31MB）可用，`tools\protocol_map.py` 实际运行产出 797 个协议 typeCode。
- `.venv-build\Scripts\python.exe` 含 opencv/numpy/yaml，可直接运行项目模块。
- 用户手动登录游戏到主页（12:18 左右）；后续探针只读。

## 2026-12-27 第三轮 · 剩余 12 个日常入口全量接入协议请求-响应

### 背景
用户指出「我不是说要从根本上优化，你这样缺斤少两，以后还有问题」——上一轮只接了 8/20 个入口、且部分动作仍靠模板，确认不接受“跑通即完成”，本轮补齐全部入口。

### 代码改动
- `core/protocol_state.py` 新增语义提取器：`M2C_GuildContributeAndPray`、`M2C_BuyFreeIap/M2C_UpdateIap`、`M2C_DrawCard/M2C_UpdateDraw`、`M2C_CreateBigPvpBattle`、`M2C_GetPvpCoin/M2C_GetBigPvpCoin`、`M2C_CreateActivityLimitBattle/M2C_VerifyActivityLimitBattle/M2C_SkipActivityLimitBattle/M2C_LoadActivityLimitRanking`、`M2C_SkipSkyTowerBattle/M2C_CreateSkyTowerBattle/M2C_VerifySkyTowerBattle/M2C_SkyTowerAreaSelect/M2C_SkyTowerRewardSelect`（加护的 `SpellSuccess/CloneSuccess/TraderSuccess` 归一为 success=True）、`M2C_LoadSkyTower/UpdateSkyTower/UpdateSkyTowerHero`、`M2C_ReceiveBattlePassReward`、`M2C_LoadPvp/LoadBigPvp/LoadPvpSwitch/UpdateMonthlyActivity`。
- `core/evidence.py` 新增 25 个动作期望（`login_enter`、`guild_contribute_pray`、`market_free_gift`、`summon_free_draw`、`arena3_coin/battle`、`arena1_coin/battle`、`yice_battle_start/verify/skip/ranking_load`、`maze_area_select/reward_select/skip/battle_start/battle_verify/state`、`pass_claim`、`arena_load`、`monthly_activity_load` 等），`quest_claim_all` 升 `verified=True`。
- Recipe 接入（`protocol_mark` + `protocol_check`）：`同盟捐拜.yaml`、`竞技场3v3快速战斗.yaml`、`竞技场快速战斗.yaml`、`资源收集.yaml`、`task_21.yaml`、`领取pass奖励.yaml`、`_embedded/迷宫挑战_跳过.yaml`；`core/recipe.py` 日志补充新回读字段。
- 代码任务接入：`login.py`（GAME START → 登录回执）、`market.py`（`M2C_BuyFreeIap` 结果枚举，已领/未开放直接 Skipped）、`summon.py`（`M2C_DrawCard/M2C_UpdateDraw`，失败枚举跳过该池）、`ruins.py`（扫荡回执优先，协议成功但结算画面慢时不再误回退挑战防重复消耗；挑战接入开战/结算回执）、`yicezhan.py`（开战/Verify/SKIP 全接，SKIP 成功但结算画面没认出也能正确计成功）、`labyrinth.py`（扫荡/开战/结算/选门/选加护全接；协议确认扫荡成功后绝不改走挑战防重复消耗）。
- 测试：新增 `tests/test_protocol_coverage.py`（强制 20 个入口都有钩子 + recipe action 都在 manifest 登记，防以后缺斤少两）；`tests/test_protocol_state.py` 添加第三轮全部提取器断言；全量 **165 条单测通过**，`compileall` 通过。
- 对账：复跑 `tools/reconcile_shadow.py --out docs/shadow-reconcile-20261227.md` → **运行 29 / 影子 53 / 动作命中 37/51 / 未映射下行 0 类**。

### 实跑与边界
- 重启辅助加载新代码，按用户要求只在启动后执行一次 `zoom_100`（ok 2.6s），未反复缩放。
- `领取PASS奖励` 今日已领完，复跑时按钮已消失（6s 超时失败，未发生消耗/请求），随后 `task_23` 4s 回主页；说明该入口需下次自然刷新后有可领奖励时再实测协议钩子。
- 其余每日限次/已用完任务今天未二次实测（0 宝石、0 未授权消耗）；待下次自然重置完整验证 T30。
- 未决：`M2C_DrawCard` 字段解码 token mismatch（`DrawItemResult[]` schema 需修，当前用 `M2C_UpdateDraw` 回执）；`story_battle_start/verify`、`maze_battle_start/verify`、Explore `arrive_count` 待真实帧复核。

## 2026-12-27 · 协议主路径 + 完整日常顺序实跑

### 完成
- `protocol_evidence: "on"` 三态收口（`off/shadow/on`；修 YAML 裸 `on` 被解析成 bool 的 bug）。
- T24 离线对账工具与报告：`tools/reconcile_shadow.py`、`docs/shadow-reconcile-20261227.md`（22 运行 / 15 影子 / 19 of 30 动作命中 / 未映射 0 类 / 已知上行壳单列）。
- T25 新提取器：`CharacterLogin`、`M2C_CheckEvent`、`M2C_UpdateActivity`、`M2C_UpdateHero`、`M2C_UpdateHeroIllustration`、`M2C_UpdateStage`、`M2C_LoadMail` 计数、`M2C_RewardMail`、`M2C_LoadExplore`/`M2C_UpdateExplore`/`M2C_UpdateExploreHeroRecord`/`M2C_FinishAllExplore`/`M2C_StartNextExplore`。
- T26 协议回执接入：任务奖励领取、信件（`M2C_RewardMail`）、派遣（Explore 系）；通用配方支持 `protocol_mark`/`protocol_check`（无流/无回执自动回退模板）。
- 实跑中修低级 bug：`tasks/daily.py` 体力领取 `recovered` 未初始化导致 `NameError`；`tasks/rescue.py` 漏导入 `ensure_home/is_connecting/wait_connecting/cancel_ap_refill/dismiss_ads/is_home` 导致救援援助启动即 `NameError`。新增 `tests/test_static_names.py` 静态扫描 tasks/core 未定义全局名，防复发。
- 用户要求调整：`tasks/order.json` 已把「任务奖励领取」移到最后一项（mail 之后）；辅助启动缩放 100% 一次即可，不需要每个任务前重复缩放。
- 当天全量单测 **162 条通过**（含新增静态扫描），`compileall` 通过。

### 2026-12-27 日常顺序实跑记录（按 order.json，任务奖励领取最后）
- `zoom_100` ok（启动后一次）
- `task_23` 游戏登录 ok（已在主页/清弹窗）
- `stamina` 体力领取：首次实际执行点击「一并领取」，因 AP 未到指定领取时间/无回复弹窗，按已领取处理，不重复点击（用户确认当前未到时间领不到）；修复 NameError 复跑为 skip。
- `dispatch` 派遣领取：今日 07:53 已实际领取并同队再派遣成功（协议真实回执 `M2C_FinishAllExplore Success`、`M2C_StartNextExplore Success ×3`），但旧模板未认出 `btn_accel` 记 unknown；复跑确认列表无「已归来」→ skip（用户确认次数已用完，等下次完成）。
- `同盟捐拜` ok（6s）→ `market_free` ok 领取 1（16s）→ `free_summon` ok 2 次免费召唤（35s）
- `paladin_gift` ok 1/1（20s）→ `main_story` ok Hard 16-3-3 1 次（19s）→ `ruins` ok 结晶·魔·超级 1 次（22s）
- `竞技场3v3快速战斗` ok（37s）→ `竞技场快速战斗` ok（39s）→ `资源收集` ok（15s）
- `yicezhan` ok 6/6（248s）→ `rescue_aid` ok 2/2（100s）→ `rescue_start` ok 1/1（43s）
- `labyrinth` ok 1/1、5 层（333s）→ `task_21` ok（14s）→ `领取pass奖励` ok（5s）→ `mail` ok（0s，已领完）
- `任务奖励领取`（最后）ok，2 批全部领取（9s）
- 结论：今日日常能执行的均按顺序完成；唯 `dispatch` 次数已用完待下次、`stamina` 未到领取时间，二者不是失败。

### 下一步
- 下次派遣「已归来」真实帧复核 `M2C_UpdateExplore` 里 `FinishTime/NextFinishTime` 与 `arrive_count` 语义，再把 `expedition_load verified` 升 True；派遣成功后如模板未认出 `btn_accel`，可优先用 `M2C_StartNextExplore Success` 作为成功回执。
- 继续 T27 数量回读、T28 固定停顿第二波、T30 下次自然重置完整日常对比。

## 待办提示（详见 todo.md）
- 下一步：T1 解析 web `global-metadata.dat` 重算 typeCode 表；T3 反推 `ObjectSerializer` payload 格式；T6/T7 引擎桥与 WS 帧管道入库。
- 下一轮真实运行后：把运行日志耗时/ok-unknown-fail 与本轮基线（1427s / ok17 / unknown2 / skip1 / fail1）对比，确认提速与「救援/登录/异策战」准确率提升；若有回退按 todo 对应项回滚。
## 2026-12-29 · 修复 PASS 吞点击/协议游标错位 + 任务奖励页加载竞态/模板背景失配

### 现场与根因
- `领取PASS奖励` 等待 `rec_领取pass奖励_02` 超时 6s（`logs/fails/104933_timeout_rec_领取pass奖励_02.png`）：日志 seq 771–773 显示先点 `rec_领取pass奖励_01`，1s 后才 `protocol_mark [pass_claim]`；协议帧 `frames_20261229_102710.jsonl` 在点击后无任何 `C2M_GetAllQuestReward` 请求，说明点击落在回主页转场输入锁里被吞。另：旧配方把 `protocol_mark` 放在请求发出之后，即使点击成功也会把回执漏在游标前。
- `每日任务奖励领取` 报「完成」但实际没领：seq 774–779 全程仅 2.07s；点任务入口后旧 `wait_stable(3)` 在页面转场开始前提前返回，旧 `_claim_point` 在旧主页帧上找不到「全部领取」，把「页面未加载」误判成「按钮灰显」→ 0 次点击、0 次请求却 ok；且未处理第 2 批（完成数奖励）。
- 11:11 复跑又暴露模板问题：旧 `rec_任务奖励领取_01`（240×150，带大量主页背景）在主页立绘/背景切换后匹配掉到 0.835 且误配到相邻同盟图标 `(2078,1154)`，直接报「主页没找到 [任务] 入口」。

### 修复
- `core/recipe.py`：`tap_img` 新增 `protocol_action / protocol_wait / protocol_retries / fallback_confirm`；点击前自动 `protocol_mark()`，点击后等对应下行回执作为生效判据；明确失败枚举抛 `NotFound`；无回执且目标模板仍可见且无礼物弹窗 → 换新 `attempt_id` 安全重试；`off/shadow` 回退 `fallback_confirm` 旧模板路径；`protocol_check` 在旁路未启用时不再白等 timeout。
- `tasks/recipes/领取pass奖励.yaml`：`home` 后等 1.2s；`if_red` 区域 `[380,380,420,420] min 0.025` 判季節PASS 红 `!`（实测领前 5.31%/5.44%，领后 0%），无红点直接 `skip`；有红点用协议门控点 `rec_领取pass奖励_01`（重试 1 次，fallback `rec_领取pass奖励_02`），再由 `gift_ok` 关礼物弹窗。
- `tasks/task_reward.py`：新增 `_wait_task_page` 轮询等待亮/灰按钮出现（灰显区域限定右下 `(1750,900,2560,1320)`：实测灰 0.816/0.82、亮 0.996、主页不命中），等不到 10s 抛 `NotFound` 绝不按已完成处理；每批先 `protocol_wait(quest_claim_all)` 再确认，成功回执才算；无回执+无弹窗+按钮仍亮换新 `attempt_id` 重试一次；每批结束重扫按钮直到灰显（今日第 2 批完成数奖励 `晶石×90` 正是该循环领到的）；`_clear_confirm` 先确认 `title_gift` 弹窗再找确认键，二层弹窗以点击后重新计时。
- `assets/templates/rec_任务奖励领取_01.png/.json`：重裁为 120×140 紧贴任务图标 `(1825,1075)`，跨三种主页背景/角标实测 fail 0.952 / after 0.970 / now 1.000，任务页最高 0.521，不再误配相邻图标。

### 验证
- 离线：`tests/test_t26_protocol_flows.py` 新增 8 条（PASS 协议门控、被吞重试、无回执失败、off 回退；任务页未加载不跳过、轮询、第二批不跳过、被吞重试）；`tests/test_protocol_coverage.py` 接受 `tap_img.protocol_action` 钩子并校验 action 登记；全量 **173 条单测通过**、`py_compile` 通过。
- 今日现场补领：通过助手 `/api/tap` 在任务页点 `全部领取` → `确认` 共两批（第一批道具/金币等，第二批 `晶石×90`），任务页最终「全部领取」灰显、完成数 6/6、`每日` 红点消失；截图 `logs/shots/105907_manual.png`、`110028_manual.png`、`110052_manual.png`、`110316_manual.png`、`110333_manual.png`。PASS 免费奖励 50000 雷格币亦已现场手动点礼物图标+确认领取并核验红点消失（`logs/shots/105613_manual.png`）。
- 重启助手（游戏浏览器保持打开）加载新代码后实跑（未消耗每日次数）：
  - `领取pass奖励`：`红色占比 0.0%（门槛 2%）→ 没红点` → 按新跳过分支，不误点/不误报失败。
  - `每日任务奖励领取`：`找到 rec_任务奖励领取_01@(1885,1145) 0.996` → `任务页已加载，「全部领取」灰显` → 3s 完成回主页；protocol-shadow 正常收帧 7 条（含 `quests` 语义 1）。
- 待明日自然重置实测：PASS / 任务奖励的「真实未领 → 协议回执 Success → 关闭弹窗」全链路（今日奖励已领完，按约束不重复点、不花宝石补次数）；失败时优先查 `logs/protocol-shadow/frames_*.jsonl` 是否出现 `C2M_GetAllQuestReward` 与对应 `M2C_GetAllQuestReward`。

## 2026-12-30 · 按当天真实协议帧复核日常任务：派遣/同盟/市场/召唤/异策战

### 用户反馈与帧级证据
用户截图中：`派遣领取 结果未知`、`同盟捐拜 完成`、`市场免费礼物 完成`、`免费召唤 失败`。查当天 `logs/protocol-shadow/frames_20261230_064514.jsonl`、`shadow_20261230_064514.jsonl` 与 `logs/fails/064622_timeout_tab_summon.png`：

- **派遣领取（结果未知，实际成功）**
  - 06:45:26 收到 `M2C_FinishAllExplore`：`Result=Success`、`new_item_count=9`、`money=48000`，领取已成功。
  - 06:45:33–35 点「同队伍再派遣」后连续 3 次 `C2M_StartNextExplore` → `M2C_StartNextExplore`，三次均 `Result=Success`、`start_setting_id=403/503/603`、`hero_count=5`；页面其实已经派出 3 队。
  - 但 `redispatch()` 只看模板 `btn_accel`，11 秒后没认出就 `count_unknown`，把协议明确 Success 的动作降级成「结果未知」。另外日志把消息类型写死成 `M2C_FinishExpedition/M2C_StartExpedition`，与真实 `Explore` 系不一致。
- **同盟捐拜（完成，但协议游标记晚了）**
  - 06:45:46.273 点 `rec_同盟捐拜_02` 当场发出 `C2M_GuildContributeAndPray`；06:45:46.876 收到 `M2C_GuildContributeAndPray`：`result=0 Success`、`contribute=60`、`new_item_count=9`；06:45:46 角色金币从 168,598,651 → 168,584,851，确实扣了捐献。
  - 旧配方却把 `protocol_mark: guild_donate` 放在点 `rec_02` 之后（日志 seq 55 点击、seq 56 才记游标），随后点 `rec_03` 只是响应弹窗按钮，不再发请求，所以 `protocol_check` 永远收不到回执、日志写「按模板路径继续」。实际仍是模板判定完成。
- **市场免费礼物（完成，但回执匹配到伴随推送）**
  - 06:45:57 `C2M_BuyFreeIap` → 0.4s 后同一毫秒返回 `M2C_UpdateIap`（商品列表推送）和 `M2C_BuyFreeIap`（`result=1 Success`、`product_id=kyoWEB_free`、`free_point=10`）；`AccountResource.free_point` 24,596→24,606，实际领取成功。
  - `protocol_reply` 按时间顺序返回第一条 matched，先命中 `M2C_UpdateIap`（无结果枚举 `success=None`），日志变成「M2C_UpdateIap 已收到（?），按模板确认弹窗」，主回执 `M2C_BuyFreeIap=Success` 被遮住。
- **免费召唤（失败，未发任何请求）**
  - seq 85: 06:46:12 开始 → 06:46:22 `主页底部没找到[召唤]`；帧里 06:46 没有任何 `C2M_DrawCard`。
  - 失败截图 `064622_timeout_tab_summon.png` 是正常主页（粉发背景），实测 `tab_summon` 最高 0.878@(1897,1340)，阈值 0.88，差 0.002；模板顶部带了会随主页背景变化的区域。
- **异策战（失败，未发任何请求）**
  - 日志 seq 264：`底部导航没找到[冒险]`；同一张失败截图上 `tab_adventure` 最高 0.8575@(1285,1332)，阈值 0.86，差 0.0025；同属模板带背景漂移。

### 修复
- `core/shadow.py`：`protocol_reply` 收集游标后的所有匹配，优先返回带明确结果/枚举的主回执；`M2C_UpdateIap` 这类 `reason=no_result_enum` 伴随推送只作兜底。`protocol_wait` 在只收到伴随推送时继续轮询主回执到超时，超时才退回伴随推送，不再提前截断。
- `tasks/dispatch.py`：`redispatch` 收到 `expedition_start` 且 `success is True` 返回 `proto_ok`；`job_dispatch` 对 `proto_ok` 直接 `count_done`，`btn_accel` 只作为补充确认（认出打双证据，未认出也不降级）；日志打印真实回执类型 `rec['type']`，不再写死 `M2C_StartExpedition`。
- `tasks/recipes/同盟捐拜.yaml`：把协议门控移到真正发请求的 `rec_同盟捐拜_02` 点击上：`protocol_action: guild_contribute_pray`（`tap_img` 自动在点击前记游标）、`protocol_wait: 2.5`、`protocol_retries: 0`、`fallback_confirm: rec_同盟捐拜_03`、`fallback_tap: false`；`rec_03` 仍由下一步单独点击。
- `core/recipe.py`：`_protocol_gate_after_tap` 支持 `fallback_tap: false`：协议关闭/影子模式只确认 fallback 模板出现，不抢着点，留给配方下一步（保证 off/shadow 行为与旧流程一致）。
- 模板重裁（裁掉顶部会随主页背景变化区域，只留按钮图标+文字）：
  - `assets/templates/tab_summon.png/.json` → `(1795,1270,2005,1420)` 210×150；实测三张主页截图匹配 **1.000 / 0.9999 / 0.9954**（原 0.878/0.878/0.875），命中 @(1900,1345)。
  - `assets/templates/tab_adventure.png/.json` → `(1178,1282,1398,1400)` 220×118；实测 **1.000 / 1.000 / 0.9099**（原 0.8575/0.8576/未命中），命中 @(1288,1341)。
- 测试：`tests/test_shadow.py` 新增主回执优先/仅伴随推送兜底 2 条；`tests/test_t26_protocol_flows.py` 新增派遣协议 Success 不降级（redispatch + job_dispatch）2 条、`fallback_tap:false` 1 条；全量 **178 条单测通过**，`py_compile` 通过。

### 当前状态与待实测
- 当天 06:45 这一轮实际结果：派遣领奖+3 队再派遣、同盟捐拜、市场免费礼物 **都已实际成功**（由协议帧和资源变化确认）；免费召唤 0 抽（入口模板未过）、异策战 0 行动（入口模板未过）。
- 06:45 那轮在修复前（旧助手进程）跑完：`成功 13 · 部分 1 · 失败 2 · 未知 1`（938s）。期间 12-29 的修复已现场验证生效：`领取PASS奖励` 点 `rec_01@(174,711) 0.995` 后直接 `协议回执 M2C_GetAllQuestReward=Success（pass_claim）` 再关弹窗；`每日任务奖励领取` 循环领 2 批并识别「全部领取」灰显。
- 06:45 那轮结束后重启助手（PID 23120，Chrome 未动）加载 12-30 修复，仅补跑今天因模板失败而没消耗的 `免费召唤,异策战`：
  - `免费召唤`：`tab_summon@(1900,1345) 0.996` → 2 个带感叹号卡池都点免费抽（各收到 `M2C_UpdateDraw`；`M2C_DrawCard` 仍解码 token mismatch，模板结果页兜底）→ `summon:已完成 2`。
  - `异策战`：`tab_adventure` 入口进入活动列表 → 6/6 次（2 次开战 `M2C_CreateActivityLimitBattle=Success`，4 次 SKIP `M2C_SkipActivityLimitBattle=Success`，结算/回列表正常）→ `yice:已完成 6（安全上限 6）`。
  - 补跑统计：`成功 2 · 部分 0 · 跳过 0 · 失败 0 · 未知 0 · 291s`；游戏已回主页，助手空闲。
- 同盟捐拜/市场免费礼物今日已领，无法重复消耗验证新回执日志，待次日自然重置；派遣新逻辑今日无法再触发 `proto_ok`，仅离线单测覆盖。

## 2026-12-30 领取信件改造（不领折扣券选项 + 请求-响应）
- `tasks/mail.py` 新增 `skip_coupon` 勾选项（默认不勾选；不勾选=原底部全部领取，勾选=逐封打开领取并跳过 10%~40% 折扣券）。折扣券按固定「打折券」文字或票券「OFF」图标识别；每封领取等 `mail_claim` 回执，`M2C_RewardMail` 的 `IsGet=True`/`M2C_GetMailItem.Result=None` 明确成功才计完成，否则 unknown 停止。
- 新增模板 `mail_get_ribbon` / `mail_get_ribbon_multi`：已领行左侧 GET 飘带（含「包含复数礼物」遮挡形态），扫描时排除已领行，避免按钮仍显示「已确认」时误当可领、批量成功后空转第二轮。
- 修复 `gui_server.set_options` checkbox 保存分支；`/api/tasks/options` 保存后 `/api/state` 的 mail.selected 已确认为 `{"skip_coupon":["1"]}`；实跑已进入「逐封领取·不领折扣券」模式，因当前红点 0 正常跳过。
- 全量单测 **187 条通过**。真机记录：本次改造中途默认模式首跑误把当天剩余 4 封（含 20%OFF 折扣券 1 封）用底部全部领取消耗；后续已改为勾选选项生效后运行，待新邮件到达再完整实测逐封跳过折扣券的成功路径。

### 2026-12-31 信件 67 封后「结果未知」定位
- 日志 `logs/run_20261231_133647.log`：M2C_LoadMail 未领 67 封，逐封领取 67 封全部收到 `M2C_RewardMail claimed=1` 回执（67/67 成功，跳过折扣券 0 封）。
- 未知原因：领完 67 封后列表滚动偏移，顶部露出 y≈338 的半截行（左侧 GET 飘带被表头裁掉），其「已确认」按钮被当成未领行点击；该行不弹详情领取按钮，助手按规则记 unknown 并停止。实际没有额外消费或丢奖励。
- 修复：`tasks/mail.py` 在已领取数达到协议初始未领数时直接收尾，不再多扫；发现 y<400 的半截行先滑回顶部重扫并排除；`tests/test_mail.py` 新增 2 条回归（11 条通过）。

### 2026-12-31 录制模板编号防覆盖
- `core/recorder.py`：同 key 开始录制时先扫描已有 `rec_<key>_*` 最大编号，新模板从下一个编号继续并跳过已占用槽位；`_rename_templates` 遇目标文件已存在直接拒绝，不覆盖旧模板。
- `gui_server.py`：改名保存时 `_free_key` 同时检查 `rec_<key>_*` 残留模板，撞到就换空闲 key；保持当前 key 时只追加新编号。
- `tests/test_recorder.py` 新增 3 条回归通过；`py_compile` 通过。
