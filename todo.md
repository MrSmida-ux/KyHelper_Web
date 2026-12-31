# Todo — KyHelper_Web 根本性修复

> 状态：`[ ]` 未开始 · `[~]` 进行中 · `[x]` 已完成（完成后同步记入 done.md）
> 当前阶段：**协议实时管道 + 救援战真实帧解码 + 本地引擎 wasm 只读桥均已打通（2026-12-26 17:2x）**。已验证：援助/发起全链路真实帧（含嵌套枚举、null 占位）、`M2C_UpdateRaidHelp`；`core/engine_bridge.py` 在玩家帧主世界拿到 1.07GB wasm Memory（`heap_stats/read_bytes/find_pattern` 实测可用）；全量单测 **145 条通过**（12-26 19:05：修复 `enter_story_page` 最后一次重试遇到转场后 `continue` 耗尽、没点 MAIN STORY 的假失败；12-26 18:40：修复扫荡数量加号/减号用实测圆心、主线收尾在详情页先返回再点首页；`paladin_gift`、`story_sweep` 已真实帧验证）。**下一步优先级（2026-12-26 晚梳理，详见文末「下一轮 T23–T30」）：先收口 `protocol_evidence` 模式语义 + 影子日志自动对账 + `M2C_UpdateStage`/登录类未映射语义，再接任务奖励/信件/派遣/竞技场和数量回读，最后用次日自然重置完整日常跑一次对比报告（不花宝石）。**

## P0 · 协议层（准确率的地基，先做）
- [x] **T1 web 版 typeCode 表**（2026-12-26 完成，13:05 补全）：`assets/protocol_types.json` 升级为 **1493 类型**（1201 类 + 290 枚举 + 2 结构体，399KB）；修复 dump 嵌套点号类型（如 `M2C_AccessoryDecompose.ResultType`）、过滤 metadata 混入的 static/const/private 字段、全表字段 token 可解析（0 未解析/0 占位），并补充 267 个枚举的成员名→值表；web `Nullable<T>` 哈希规范为 `System.Guid?`；6 个已知实帧 typeCode 全部命中、历史实帧仍 12/14 解码。
- [x] **T2 未知帧归因**（2026-12-26 完成）：已采集 14 帧（7 组）中服务器下行 6 类全部识别（CharacterAp/CharacterBp/CharacterResource/AccountResource/M2C_UpdateQuest/M2C_Response）；唯一未识别是客户端上行 `0xa196c8bc`（25B 单 Guid，疑似请求壳/心跳），不影响只读证据链，留作已知未解。
- [x] **T3 payload 解码器**（2026-12-26 完成）：`core/protocol_codec.py`（LZ4 block + 帧头 + ObjectSerializer 解码，支持原始类型/字符串(u16 大端长度)/DateTime/Guid/枚举/数组/嵌套对象/Nullable/null，新增 `enum_name()`）；真实样本 12/12 下行帧完整解码 0 尾随；嵌套点号枚举已闭合，全表字段 token 校验通过；`tests/test_protocol_codec.py` 10 条。
- [x] **T4 关键消息语义表**：已入库 `core/protocol_state.py`（语义提取 + `ProtocolState` 状态聚合 + `ShadowRecorder`）。真实帧验证过：`CharacterAp/Bp`、`AccountResource`、`CharacterResource`、`M2C_UpdateQuest`、`M2C_Response`、救援战全链路（`M2C_GetRaidList/GetRaidReportList/JoinRaid/CreateRaid/UpdateRaid/UpdateRaidHelp`；`M2C_CreateRaid.Result` 成功值是 **4**，`M2C_UpdateRaid.Result` 成功值是 **5**，`M2C_JoinRaid.Result` 成功值是 **1**，均按枚举名 `Success` 判定不猜 0）。其余（任务领取/信件/派遣/AP-BP恢复/活动登录/竞技场等）仍为离线 schema 语义，未全部实帧验证。`M2C_GetRaidReward` 两次完整报酬页均未出现，保持未验证。
- [x] **T5 采集样本扩充（只读）**：`tools/protocol_sniff.py` 用 CDP `Network` 域 attach 顶层页 + 游戏 wrapper target，无需注入即可拿到活 WS 帧；`core/protocol_stream.py::_connect` 对 wrapper `Target.setAutoAttach(flatten=True)` 兜底子 target 收帧。2026-12-26 已实采并解码：心跳 `C2M_SendUpdate`、援助（失败 `NoHp`=5 / 成功 `Success`=1、`M2C_UpdateRaid` 多帧、`CharacterAp/Bp/Resource`、`AccountResource`）、发起（`C2M_CreateRaid` 65B → `M2C_UpdateItem` + `M2C_CreateRaid` 5359B + `M2C_UpdateRaid` 多帧 + `M2C_UpdateRaidHelp`）。遗留：上行 `C2M_UpdateRaid` 尾随 129B、战斗上行 `BattleCommand` token mismatch（只影响上行旁观，不影响下行判定）。

## P0 · 运行时引擎桥（只读）
- [x] **T6 `core/engine_bridge.py`**（2026-12-26 17:2x 完成并现场实测）：根因是 wrapper 全局 `gameInstance` 恒为 null（`var gameInstance = null` 从未赋值），旧探针用 `contextId=4` 或 wrapper 主世界都没扫对；正确做法是在 wrapper target 上逐 `executionContextId` 试 `Runtime.queryObjects(WebAssembly.Memory.prototype)`，命中含 wasm Memory 的玩家帧主世界（当前 dynamic `contextId=4`）。
  - 已实现 `EngineBridge.connect()`（/json/list → attach wrapper → 扫 contextId → 拿 Memory/Instance）、`heap_stats()`（内存字节、memory 导出名、导出统计）、`read_bytes(addr,n)`（≤1MB/次）、`read_cstring(addr)`、`find_pattern()`（页面内扫描只回地址，默认上限 128MB）、`capabilities()`（只读，`write_memory/send_message/invoke_export` 全部 False）；连接失效自动重挂，每次访问重建 `Uint8Array` 视图防 buffer grow detach；
  - 现场实测：线性内存 **1,147,994,112 B**，612 导出（610 函数 + memory `bk` + table `Ak`）；读 16B ≈1ms，扫 64MB 找 `"Unity"` ≈0.01s、`"PS8"` ≈0.08s、无命中全扫 ≈0.19s；不调用 `Runtime.enable`（躲避 console 洪泛）、不调 wasm 导出函数、不写内存。
  - 单测 `tests/test_engine_bridge.py` 6 条（FakeCDP 离线覆盖上下文发现/读/扫描/上限/重挂）。遗留：把引擎桥接到实际业务状态读取（需先定位 IL2CPP 对象布局，不能硬编码导出名）。
- [x] **T7 WS 实时帧管道**（2026-12-26 完成）：`tools/protocol_sniff.py` 改用 CDP Network 域只读采集（`Network.webSocketFrameSent/Received` 含 base64 payload，无需页面 hook）；新增 `core/protocol_stream.py::ProtocolStream` 长期管道（自动重连、`wait_for(type, timeout, direction, since_seq)` 事件驱动等待、喂 `ProtocolState`/`ShadowRecorder`、统计/历史）；`decode_ws_event()` 共用；现场实测读到心跳帧并成功解码。
- [~] **T8 影子模式对账（守住「不比现在差」）**：`ShadowRecorder` 已落语义证据；13:15 新增 `core/shadow.py`（`shadow_session`，默认 `protocol_evidence: shadow`，`off` 可关，失败静默降级），已接入 `run.py cmd_run` 与 `gui_server.py _worker` 的 `run_jobs` 外层，任务照旧走模板路径，旁路落 `shadow_*.jsonl` 语义证据 + `frames_*.jsonl` 类型/长度摘要（含未映射下行类型统计）。2026-12-26 17:xx：救援战援助/发起真实帧离线回放已与 `evidence.match_response` 逐项对账一致（`raid_join` 成功 Success / 失败 NoHp、`raid_start` Success、`raid_help_set` 布尔回读），但因当日实测为手动流程、尚缺「一轮完整日常任务用 shadow 日志对账」的样本；剩余：下一轮真实运行后用影子日志与模板路径逐项对账（历史基线 21 任务/1427s，ok17/unknown2/skip1/fail1）；每日限次任务当天不重复实测（避免耗掉唯一机会），验收只用已有日志/离线单测/次日自然重置。**17:35–17:38 用户用 `启动.cmd` GUI 实跑**已产出两份真实影子样本（`logs/protocol-shadow/frames_20261226_173548.jsonl` 援助、`frames_20261226_173631.jsonl` 自建救援），证实 GUI 下旁路正常收帧并解出 `M2C_CreateRaid`/`M2C_UpdateRaid`×9/`M2C_RaidEnd`/`M2C_UpdateRaidContribution`/`M2C_UpdateItem`/AP/BP 等；两份日志补入 `extract_evidence` 后 `unmapped_down_types` 应清零（待下一轮日志验证）。

## P1 · 证据驱动执行（把准确率真正提上去）
- [x] **T9 `core/evidence.py`**：23 个动作的期望回执表（任务/信件/派遣/AP-BP恢复/活动登录/竞技场开局/救援战 7 项），`match_response()` 对账 + `wait_expectation(stream, action, timeout)` 事件驱动等待；枚举成功判定按 schema 成员名 `Success`（不猜 0）。真实帧已验证 9 项：`raid_list`、`raid_report_list`、`raid_join`、`raid_update`、`raid_start`（`M2C_CreateRaid.Result=4`）、`raid_help_set`、`raid_reward`（12-26 GUI 实跑确认走 `M2C_RaidEnd.endPlay`）、`raid_contribution`、`item_update`；`M2C_GetRaidReward` 两次实跑均未出现（保留在响应表里仅作兼容）。单测 `tests/test_evidence.py` 覆盖 verified 白名单与救援战正/反例。
- [~] **T10 接入执行器（可分开关回滚）**：**12-26 17:5x 已接入 4 条链路**——救援战（`M2C_JoinRaid`/`M2C_CreateRaid`/`M2C_UpdateRaid`/`M2C_RaidEnd`）、主线冒险（`M2C_SkipStageBattle.times` 回读实际扫荡次数、`M2C_CreateStageBattle` 失败提前停、`M2C_VerifyStageBattle` 结算）、圣骑士送礼（`M2C_GiftHeroFeel`/`M2C_AutoGiftHero`）、体力领取（`M2C_GetActivityDailyAp`/`M2C_FreeApRecovery`/`M2C_ApRecovery`）；协议流不可用时自动退回原模板逻辑。**待办**：
  - 先接 3 个高价值流程：任务领取/扫荡、信件全部领取、竞技场（或派遣）；
  - 按钮点击仍用现有模板定位；等待改为 `await_response` 事件驱动；超时/未匹配时回退现有模板判定并记 unknown；
  - 配置项 `protocol_evidence: shadow|on|off`（默认先 shadow，验收后 on）。
- [ ] **T11 数量/次数回读**：用协议响应回读 AP/BP、挑战券、剩余次数、邮件数量等，替代角标识别与猜测上限（修复计划文档里「游戏内数量未读取」问题）。

## P1 · 性能（不依赖协议、立即可做）
- [x] **T12 迷宫 `_match_all` 粗搜+复核**（2026-12-26 完成）：半分辨率粗搜（门槛 th-0.10、每尺度仍取前 per 个峰）→ 候选点回全分辨率原模板 ROI 精修复核（判定门槛 th、70px 去重与原实现一致）；加同帧灰度/降采样缓存与按尺度模板缓存。
  - 合成对拍（3 组布局、5 模板多尺度）：旧/新结果集合完全一致；耗时 5.94s → 1.51s（3.9×）。预期房间扫描 13–15s → ~3.5–4s，整轮迷宫省 ≈300s。
  - 未做（可选 T12b）：用 `maze_chest` 定位卡片 ROI 后再只在卡内找 clear/skull/person，可再省 ~20–25s/轮；因需放宽尺度集合、验证成本高，先不做。
- [~] **T13 固定停顿改事件驱动**：`tap` 后去掉 0.55–1.10s 无条件 sleep，改 `wait_new` + 目标锚点/协议响应；`wait_any` 内 `time.sleep(poll)` 换 `wait_new`；保留兜底超时与防重点账本。预计省 ≈60–70s/轮。
  - 已完成一小步：`tasks/yicezhan.py::close_results` 关完结算页后若已稳定回到列表（连续 3 轮 `on_list` 且无结算信号）提前结束，不再把 6s 等满（基线每次异策战约 6 个结算页、各白等 ~7s，合计 ~40s/轮）。
  - 剩余：全局 `tap` 后停顿仍保持 0.55–1.10s（有 161 处点击调用，需逐个评估「连点被吞」风险，留到协议证据上线后再动）。
- [ ] **T14 状态机收尾**：`core/ui_state.py` 全局模态优先（战斗/结算/CONNECTING/公告/AP 弹窗），一帧一次决策，避免 `ensure_home` 重复匹配。

## 准确率根因修复（2026-12-26 完成，均为局部加固、保留原有兜底）
- [x] **T18 结算浮层 `title_result`**：`core/flows.py` 的 `_known_overlay` 与 `RESULT_TITLE_SIGNALS` 加入 `title_result`（「挑战结果」标题）。证据：实拍 `logs/fails/072346_home_fail.png` 上 `title_result=0.995`、其它页面 ≤0.50；该页 `yice_close_word=0.998` 可点到[关闭]。修复前 `ensure_home` 认不出该模态只能反复按返回 → 救援战援助失败（基线 fail 1）。
- [x] **T19 救援清单防盲点**：`tasks/rescue.py::apply_filter` 点[筛选]后先比对画面签名确认面板真的打开（差异 <0.10 视为没打开 → 重点一次，两次仍无变化抛错停手，不再往清单行上盲点坐标）；[确定]后确认回到救援清单；`enter_rescue_list` 点[救援战]后轮询确认到清单（最多重点一次）。针对 12-26 07:22「筛选没开→误触进战斗→卡挑战结果模态」的连锁失败。
- [x] **T20 游戏登录任务抗弹窗**：新增内置任务 `task_23`（`tasks/daily.py` 改用 `tasks/login.py::job_login_bonus`，key/任务名不变，用户 selection.json / order.json 不用改；录制版 `task_23.yaml` 因 key 重复自动跳过）；新增模板 `assets/templates/title_event_login.png`（「活动登录奖励」标题：实拍 1.000、其它页面 ≤0.43），清弹窗循环识别到就点一下继续；`wait_first_screen`/`home_really` 同步把无按钮活动页算作弹窗。修复 12-26 07:13 录制任务卡在活动登录奖励页 → 结果未知（基线 unknown 之一）。
- [x] **T21 异策战结算早退**：`tasks/yicezhan.py::close_results` 关完一页后，若连续 3 轮（~1.5s）确认已回到活动列表且无结算信号即结束，不再白等满 6s。
- 未覆盖的旧问题（待协议证据）：`派遣`「点了『是』同队伍再派遣但没确认到加速按钮」→ 未知（基线 unknown 之一，无现场截图，需协议回执或补现场）。
- [x] **T22b 模板清理第二轮**（2026-12-26 完成）：动态拼名的 `chapter_row_*`/`chapter_XX_hard`/`maze_kind_*` 经复查在用而保留；实删 5 个无引用模板（`btn_chapter_left/right`、`btn_sweep_max`、`empty_hint`、`title_story_detail`）+ `maze_jiahu_title_generic.bak.png` + 废弃 `tasks/recipes/task_23.yaml`，同备份 zip，模板 574→563 条目。\n- [x] **T22 清理已删除任务的录制模板**（2026-12-26 完成）：按「21 个可加载任务的 needs + 代码非注释直接引用」为在用集合，备份到 `logs/backup/templates_deleted_20261226.zip` 后删除 122 个无引用 `rec_*` 模板（244 文件 / 5.48MB，含已删任务 raid战/自动周回/活动周回/boss扫荡/周回boss挑战/task_1/22/23/24/25/游戏登录 与 3 个旧步残留）；`tasks/.content-state.json` 补 38 个 `absent:<sha>` 防止热更新塞回；模板 818→574 条目，21 任务缺模板 0，75 条单测通过。遗留待确认：44 个非 `rec_` 旧模板（`chapter_*`、`maze_kind_*` 等）与 `task_23.yaml` 是否也删。
- [x] **T15 测试（本轮部分）**：新增 `tests/test_optimization_20261226.py` 9 条回归用例；`python -m unittest discover -s tests` 共 75 条全部通过（2026-12-26）。

## P2 · 工程与验收
- [~] **T15 测试（剩余）**：已补 `tests/test_protocol_codec.py` 11 条（含真实 `M2C_JoinRaid` 失败帧回归）、`test_protocol_state.py` 9 条、`test_protocol_stream.py` 5 条、`test_shadow.py` 4 条、`test_evidence.py` 5 条、`test_protocol_sniff.py` 4 条、`test_engine_bridge.py` 6 条、`test_rescue_reward_retry.py`、`test_story_chapter.py`、`test_sweep_adjust.py`、`test_optimization_20261226.py`、`test_story_nav.py` 等；全量 **145 条通过**（2026-12-26 19:05）。剩余：**模式开关隔离测试**（shadow 不改决策 / off 完全回退，见 T23）、剩余流程证据规则在真实流程的集成回归（等 T26/T30）。
- [x] **T16 文档**（2026-12-26 13:22）：README 第 225 节已更新为「OCR、协议只读证据与边界」（说明无 OCR、只读协议链路、`protocol_evidence: shadow|off` 开关与降级）；`docs/page-state-refactor-plan.md` 追加第 14 节记录现状；done.md 逐项记录实测数据与遗留风险。
- [ ] **T17 清理与交付**：临时探针脚本整理进 `tools/`（脱敏）或删除；确认不改动用户数据；给出最终对比报告。

## 下一轮（2026-12-26 晚新增，按证据驱动收口顺序）

> 依据：`logs/protocol-shadow/frames_20261226_{183007,190043,190518,192259}.jsonl` 与 `logs/run_20261226_{190514,191806}.log` 的最新实跑样本；以及 `todo.md` T4/T8/T10/T11 剩余项。原则不变：只读、不花宝石、不改用户数据、先离线对账再实跑。

- [x] **T23 [P0] `protocol_evidence` 模式语义收口（先补底线开关）**（2026-12-27 完成）
  - **现状风险**：`core/shadow.py` 文件头仍写「`shadow` 只旁听、`on` 预留」，但救援战/主线/体力/圣骑士 4 条链路在 `tasks/*.py` 中无条件调用 `protocol_mark/protocol_reply`，只要默认 `shadow` 开了流就会用协议回执影响 `Skipped/计次` 等决策；`mode_from_config` 的 `on` 与 `shadow` 启动路径也无行为差异。这会使「影子对账」与「失败退回旧路径」的验收口径不一致。
  - **动作**：明确三态语义并落代码/文档：`off` 不连流、不调用任何协议判定；`shadow` 只采集落盘、执行器忽略回执（严格零决策影响）；`on` 执行器才采用回执，缺失/未匹配/异常全部退回模板并记 unknown；`protocol_evidence` 默认值按用户确认后定（未确认前建议默认 `shadow`）。若业务确实要提前用回执，也必须把默认值改 `on` 并在 README 写清，而不是「shadow 却改决策」。
  - **验收**：新增模式隔离单测（FakeStream 回执下 `shadow` 决策输出与 `off` 完全一致；`on` 才生效；`off` 零收帧）；现有 145 条单测 + `compileall` 通过；文档与代码注释一致。
- [x] **T24 [P0] 影子日志自动对账（T8 收尾）**（2026-12-27 完成，报告 `docs/shadow-reconcile-20261227.md`）
  - 新增 `tools/reconcile_shadow.py`（只读离线）：输入 `logs/run_*.log` + `logs/protocol-shadow/{frames,shadow}_*.jsonl`，按任务/动作输出：模板结果 vs 协议回执 `matched/verified/fallback`、`unmapped_down_types` 计数、`decode_errors`、协议缺失/降级原因；输出 markdown 报告到 `docs/shadow-reconcile-20261226.md`。
  - 用已有真实样本回归：17:35 救援援助、17:36 自建救援、18:30/19:00/19:05/19:22 主线扫荡与登录启动样本；确认 19:22 `周回-结晶`（12s，ok）的 `story_sweep` 有回执匹配，且 `M2C_UpdateStage` 进入未映射明细。
  - **验收**：报告可一键复跑；每个已接入流程能列出「有回执 / 缺失回退 / 未验证」；作为 T10 `on` 与 T30 实跑的前置门禁。
- [x] **T25 [P0] 补 latest 实帧未映射语义（T4 续）**（2026-12-27 完成；`M2C_RewardMail` / Explore 系亦已补）
  - 实跑新暴露的未映射下行：`M2C_UpdateStage`（19:18/19:22 周回-结晶，1 条/次）、`CharacterLogin` / `M2C_UpdateActivity` / `M2C_CheckEvent`（19:00 登录启动，各 1 条）；`M2C_LoadMail` 已解码出 `mail_list` 语义但 `mail_load` 仍 `verified=False`。
  - 另：部分运行出现上行 `unknown typeCode 0x421b5d08`（37B，`decode_errors=1`），先用已有 `/tmp`/工作区样本与 web schema/`dump.cs` 对齐；若确认是请求壳/登录心跳，登记 known-unparsed 白名单并单列统计，不混入真正失败；若确属缺表则补 typeCode。
  - 动作：在 `core/protocol_state.py` 增 `M2C_UpdateStage`（关卡/扫荡后状态）、`CharacterLogin`、`M2C_UpdateActivity`、`M2C_CheckEvent` 提取器；`core/evidence.py` 把 `mail_load` 等按实帧升级 `verified`；补离线单测（脱敏字段/结构，不入库原始帧）。
  - **验收**：回放 `frames_20261226_{183007,190043,190518,192259}.jsonl`，上述未映射类型清零或进入有明确理由的 known-skip；`shadow_*.jsonl` 能产出 stage/login/mail 语义；`decode_errors` 不因已知上行壳误报。
- [x] **T26 [P1] 剩余高价值流程接入协议回执（T10b）**（2026-12-27 全量完成：20 个游戏内日常入口全部接入）
  - 12-27 实跑补齐：`M2C_RewardMail` 升 `mail_claim verified`；网页版派遣真实消息为 Explore 系（`M2C_UpdateExplore / M2C_FinishAllExplore(Success=0) / M2C_StartNextExplore(Success=0)`），已补提取器与 evidence；`tasks/dispatch.py` 仅对旧 Expedition 明确 ArriveDatas 允许直接跳过，Explore 系只记日志、列表仍由模板确认（不误跳底线）。
  - 12-27 第三轮补齐剩余 12 个入口：`login_enter`（游戏登录）、`guild_contribute_pray`（同盟捐拜）、`market_free_gift`、`summon_free_draw`、`arena3_coin/arena3_battle/arena1_coin/arena1_battle`、`story_sweep` 扩展覆盖遗迹/资源收集/周回、`yice_battle_start/yice_battle_verify/yice_skip/yice_ranking_load`、`maze_area_select/maze_reward_select/maze_skip/maze_battle_start/maze_battle_verify/maze_state`（迷宫手动+跳过配方）、`pass_claim`。`core/protocol_state.py` 同时补齐 Pvp 加载/开关与月度活动语义，离线对账 **未映射下行 0 类**；新增 `tests/test_protocol_coverage.py` 强制 20 入口均有协议钩子且 recipe action 已登记，全量 **165 条单测通过**。
  - **仍待真实帧复核**：`story_battle_start/verify`、`maze_battle_start/verify`、`expedition_load` 的 Explore Arrive 语义；`M2C_DrawCard` 字段解码 token mismatch（暂用 `M2C_UpdateDraw` 回执+模板兜底）；`stamina_claim` 今日未到领取时间无成功回执。
  - **12-29 暴露并修复接入缺口**：`tap_img` 新增 `protocol_action`（点击前 mark、点击后等回执、无回执且目标仍在自动重试、off/shadow 回退模板），PASS 配方改用它并加季節PASS 红点前置判断；`task_reward.py` 改为等任务页按钮加载（不再把未加载当灰显）、每批以 `M2C_GetAllQuestReward` 回执门控并循环到灰显（含完成数第 2 批）、任务入口模板重裁紧贴图标消除主页背景失配。详见 `done.md` 2026-12-29；全量 173 单测通过。
  - **12-30 实测四个任务再审计并修复**：① 派遣 `redispatch` 已收到 `M2C_StartNextExplore=Success`×3，却因 `btn_accel` 模板未认出被降级成「结果未知」→ 协议 Success 直接计数完成，模板只作补充确认；② 同盟捐拜 `protocol_mark` 原在点 `rec_02` 之后，而请求实际由点 `rec_02` 发出（06:45:46 `C2M_GuildContributeAndPray→M2C_GuildContributeAndPray=Success`）→ 改为 `tap_img rec_02` 带 `protocol_action: guild_contribute_pray`（点击前 mark、回执门控、`fallback_tap:false` 留给下一步点 `rec_03`）；③ 市场免费礼物先收到 `M2C_UpdateIap` 伴随推送，`protocol_reply` 抢先把无结果枚举的它当成回执，遮住后面的 `M2C_BuyFreeIap=Success` → `protocol_reply/wait` 优先返回带结果枚举的主回执，只在超时无主回执时退回伴随推送；④ 免费召唤失败是 `tab_summon` 模板含主页换背景区域，匹配 0.878 差 0.002 未过 0.88；异策战 `tab_adventure` 0.8575 未过 0.86 → 两张模板都重裁掉顶部背景（跨三张主页 0.995~1.000 / 0.910~1.000）。重启后补跑：免费召唤 2/2、异策战 6/6 成功（0失败0未知）；12-29 的 PASS/任务奖励回执门控亦在 12-30 自然重置后现场成功（`M2C_GetAllQuestReward=Success`、任务奖励 2 批）。全量 **178 单测通过**。详见 `done.md` 2026-12-30。
- [ ] **T27 [P1] 数量/次数回读（T11）**
  - 基于 `ProtocolState` 增只读查询接口（AP/BP/回满时间、免费点数、挑战券/次数、邮件数量、派遣状态/剩余时间、活动每日 AP/BP 领取状态）；接入扫荡数量上限、体力领取停止条件、任务/信件/派遣判断；回执缺失或陈旧时退回原模板计数并记日志。
  - **验收**：离线单测覆盖 AP/BP/邮件/次数读写与陈旧回退；在与界面同屏的安全任务中核对协议值与画面值一致；不因协议值异常提前停止（底线：结果不劣于模板路径）。
- [ ] **T28 [P1] 固定停顿第二波（T13b）**
  - 只改已有协议回执或页面锚点的链路：rescue / main_story / stamina / paladin / dispatch；点击后 `wait_any/wait_new` + 目标锚点或 `protocol_reply` 取代固定 sleep；保留原有超时兜底与 attempt_id 防重；不批量改 161 处点击。
  - **验收**：一轮内对比日志耗时（目标省 ≈60–70s/轮）；不出现「连点被吞」新增失败；若任一流程 unknown/fail 多于基线立即回滚该处。
- [ ] **T29 [P2] 引擎桥业务化可行性探针（T6 续，选项）**
  - 仅只读：用 `core/engine_bridge.py` 定位最少 1 个 IL2CPP 对象/字符串布局（优先邮件/任务/AP 数量），与 `ProtocolState` 字段对账；不调用 wasm 导出函数、不写内存、不注入；若布局不稳定或收益低于协议路线，输出明确「不做」结论并停止。
  - **验收**：新增只读探针脚本或文档说明；不影响主路径与启动耗时；无内存写/发送帧。
- [ ] **T30 [P0｜最终验收] 次日自然重置后完整日常实跑对比**
  - 前置：实跑前确认 `tasks/selection.json` / `tasks/order.json` 勾选完整日常任务集（当前本机 `selection.json` 只有 `task_21`，不能直接作为 21 任务全量对比）；用户数据由用户确认后再动。
  - 先完成 T23/T24，确保开关可回滚；在下一自然日重置后跑一次完整日常 21 任务（不花宝石、AP 不足按现有规则停）；与基线 `logs/run_20261226_071232.log`（21 任务 / 1427s / ok17 / unknown2 / skip1 / fail1）逐项对比，并用 T24 报告核对协议回执与模板结果。
  - **验收**：ok ≥ 17 且 unknown/fail ≤ 基线（任何回退先回滚对应改动并查因）；总耗时 ≤ 1427s（目标 ~1100s 量级）；全量单测（≥145 条 + 新增）与 `compileall` 通过；用户数据 mtime 未变；产出最终对比报告并收尾 T17 清理/提交清单。

## 风险 / 待确认
- R1 WebGL 版与 APK 版字段差异导致部分 typeCode 不匹配 → 用 web metadata 重算解决（T1）。
- R2 `ObjectSerializer` 格式为自研二进制（payload 中可见明文字符串与紧凑标签）→ 需样本辅助反推；若成本过高，先只解所需 M2C 消息子集，其余按 typeCode 做存在性/时序证据。
- R3 CDP 注入只存在于当前页面生命周期，刷新需重新挂钩 → T6/T7 自动重挂 + 可选持久化脚本注入。
- R4 已发生副作用：12:21 探针误用 1 天日志保留期，触发清理删除 56 个旧日志/截图（≈158.8MB，已被工具自身日志保留策略删除，不可恢复）；后续脚本一律不调用日志清理。
