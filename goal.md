# Goal — KyHelper_Web 根本性修复（本地引擎 + 协议权威证据）

## 一句话目标
把 KyHelper_Web 从「截屏 + 模板匹配猜状态」升级为「本地 Unity WebGL 引擎 / 服务器协议权威回执为主证据、视觉仅做定位兜底」，从根本上解决准确率低与慢的问题。

## 底线（不可突破）
- 准确率不得低于现状：任何优化后，同一轮日常的 ok 数、unknown/fail 数必须不劣于现有实现；先用「双证据 / 影子对比」跑通并验证后再切主路径。
- 只读原则：只被动观察（wasm 内存读、WS 收帧、页面锚点），**不发送/不重放/不伪造协议帧，不修改内存与游戏状态**；`SendMessage` 仅作为后续探索能力，不用于消耗性动作。
- 消耗性动作继续走既有安全账本（attempt_id 去重、消耗不重点），不得因新链路引入重复消耗风险。
- 异常/版本变化（协议表失配、桥接失败、帧解码失败）必须自动降级回现有模板匹配路径，并明确记录为 unknown，不允许静默误判成功。
- 不破坏账号/登录态；日志与样本脱敏（不落 token/账号）。

## 已确认的关键事实（2026-12-26）
- 游戏是 Unity WebGL，引擎确实本地运行在 Chrome（`game_webgl_player.html`）。
- 本地缓存 `web_cache\original\` 含 52MB `webgl.wasm`、110MB `webgl.data`（内含 14.46MB `global-metadata.dat`，IL2CPP v29）、`webgl.framework.js`。
- WebGL 版 `global-metadata.dat` 含 802 个 `C2M_*/M2C_*` 协议类型名，其中 **797/797** 与 APK `protocol_map` 完全重合（APK 版本 1223_127_1 与 web 版协议基本同源）。
- 运行时引擎桥（只读）：**2026-12-26 17:2x 已打通（T6 `core/engine_bridge.py`）**。关键不是 wrapper 的 `gameInstance`（页面脚本里恒为 `var gameInstance = null`，从没赋值），而是玩家帧主世界上下文（dynamic executionContextId，当前为 4）：在 wrapper target 上逐 contextId 试 `Runtime.queryObjects(WebAssembly.Memory.prototype)`，找到含 1 个 Memory + 1 个 Instance 的主世界，再用 `Runtime.callFunctionOn` 只读访问 `memory.buffer`。现场实测：
  - 线性内存 **1,147,994,112 B（≈1.07GB）**，wasm 实例 612 导出（610 函数 + 1 memory 导出 `bk` + 1 table `Ak`）；
  - `heap_stats()`、`read_bytes(addr,n)`、`read_cstring(addr)`、`find_pattern()` 实测可用（读 16B 往返 ~1ms；扫 64MB 找 `"Unity"` ~0.01s、`"PS8"` ~0.08s、无命中全扫 64MB ~0.19s）；
  - 不调用 `Runtime.enable`（游戏 console 洪泛会冲掉事件队列），也不调用任何 wasm 导出函数/写内存；`SendMessage` 只登记为不可用能力。
  - 历史记的 `_malloc=vk`、`_free=wk`、`_SendMessage=fk` 等导出名随版本变化（当前 1186 版导出名仍是混淆短名，内存导出为 `bk`），后续如要做 read_cstring/对象寻址应通过内存布局，而不是硬编码导出名。
- 活 WebSocket（`wss://ps8eprodloadbalance.funyoursgames.cc/`）**已用纯 CDP Network 域只读捕获（2026-12-26 13:10）**：两级 iframe（`cloud_game.html → game_webgl.html → game_webgl_player.html`）拿不到 JS 引用，但给外层 iframe target 打开 `Network.enable` 后浏览器直接推送 `Network.webSocketFrameSent/Received`（base64 payloadData），实测每 ~30s 捕到 `C2M_SendUpdate` 17B 心跳并解码成功；`tools/protocol_sniff.py` 与 `core/protocol_stream.py::ProtocolStream` 已封装（含 `wait_for` 事件驱动等待）；上行发送方向只旁观、绝不发送/重放/伪造。
  - 帧格式实测（历史任务页样本）：`[u32 A=8+C][u32 B=解压后长度][u32 C=实际body长度][body]`；body 为 **LZ4 block**（无帧头，解压后长度 == B：722→1989、494→1685、160→181、42→52）；解压后 payload 前 4 字节（小端）= 协议 typeCode（实测命中 `M2C_UpdateQuest`、`M2C_Response` 等）。
  - 类型表已升级：`assets/protocol_types.json` **1493 类型**（1201 类 + 290 枚举 + 2 结构体，含 267 个枚举成员名→值表），6 类下行实帧 12/12 完整解码（历史 14 帧中 2 条是未解上行），详见 done.md 12:44–12:57、13:05–13:22。
  - 2026-12-26 17:xx **救援战全链路真实帧已验证**：援助（`C2M_JoinRaid → M2C_JoinRaid` 失败/成功、`M2C_UpdateRaid` 多帧、`C2M_UpdateRaidHelp → M2C_UpdateRaidHelp`）＋发起（`C2M_CreateRaid → M2C_CreateRaid` result=4 Success，`M2C_UpdateRaid` 多帧）。修复嵌套枚举 `Namespace.Outer+Inner` 规范化重算 typeCode、null 数组/字符串 `0xffffffff` 占位、codec `enum_name` 支持 `+` 名。`raid_start`/`raid_help_set` 升至 verified；12-26 傍晚 GUI 实跑（援助+自建）补实：结算奖励走 `C2M_RaidEnd → M2C_RaidEnd.endPlay`（贡献/奖励数/排名/ReturnBp/FirstPass），不是 `M2C_GetRaidReward`，`raid_reward`、`raid_contribution`、`item_update` 已入库并升 verified；同日修复结算页[下一步]首击被吞的自动重试（最多 3 次）。

- 12-26 19:05 修复主线进入假失败：19:00 实跑「没能进入主线故事页」的现场截图实为已停在冒险页（`title_adventure=1.000`、`btn_mainstory_entry=0.961`）；根因是 `enter_story_page` 三次重试中第 3 次刚好遇到转场，等待识别后 `continue` 导致循环耗尽、从未点 MAIN STORY。改为 45 秒内按页面状态推进的 `while` 循环并加冒险/入口重试上限，新增转场回归测试，全量 145 单测通过、`compileall` 0。当前游戏仍在主页未消耗资源。

- 12-26 18:40 实跑回归修复：主线详情页扫荡数量调节的写死坐标偏右（加号实测圆心 2186,848；旧常量 2210/2226/2196 全落按钮外），已改为 `dev.find` 实测圆心点击；`_finish_home` 在详情页底部会点到「掉落物·雷格币」，已改为先 `dev.back()` 一次离开详情页再点底部[首页]，卡住则 `ensure_home` 兜底。全量 144 单测通过；现场用 CDP 实测加号 1→2、RESET 2→1，未消耗 AP，游戏已回主页（AP 99/162，数量归 1）。

## 2026-12-27 进展（协议主路径 + 日常顺序实跑）
- 协议旁路三态 `off/shadow/on` 已收口，`config.yaml` 设为 `"on"`；YAML bool 坑已修。
- 离线对账报告 `docs/shadow-reconcile-20261227.md`：未映射下行 0 类；已知上行壳单列。
- 补 `M2C_RewardMail`（mail_claim verified）与网页版 Explore 系派遣语义；任务奖励/信件/派遣已接回执，缺失自动回退模板。
- 实跑修复体力领取 `recovered` NameError、救援漏导入多个 flow 函数；新增静态未定义名扫描单测，防同类低级 bug。
- 2026-12-27 按 `order.json` 顺序完成当日可执行日常：除派遣次数已用完、体力未到领取时间外，其余 18+ 任务均 ok；`任务奖励领取` 已在最后执行并领完 2 批。
- 未决：Explore 的 `arrive_count` 需下次「已归来」实帧复核；派遣模板 `btn_accel` 识别可用 `M2C_StartNextExplore Success` 回执兜底。

## 2026-12-27 第三轮进展（全量接入，不接受缺斤少两）
- 20 个游戏内日常入口（除浏览器本地 zoom_100）已全部接入只读协议请求-响应：8 个既有入口补全 + 12 个缺失入口全部补齐；recipe 使用 `protocol_mark/protocol_check`，代码任务统一 `protocol_mark/protocol_wait/reply`。
- `core/evidence.py` 51 个动作、`core/protocol_state.py` 语义覆盖全部日常消息；离线对账未映射下行 **0 类**；新增 `tests/test_protocol_coverage.py` 固化覆盖验收；全量 **165 条单测通过**。
- 关键安全强化：协议明确失败枚举不再虚报成功；遗迹/迷宫扫荡协议确认成功但结算画面慢时绝不回退挑战（防重复消耗）；迷宫加护 `*Success` 正确归一为成功。
- 待下次自然重置实测：登录/同盟/市场/召唤/竞技场/异策战/迷宫注入后的端到端日志；另 `M2C_DrawCard` 字段解码 token mismatch 待修（当前先用 `M2C_UpdateDraw` 回执+模板兜底）。

## 验收标准（Definition of Done）
1. 运行时引擎桥（只读）+ WS 解码链路稳定：重载/重建连接后可自动恢复挂钩；采帧延迟满足事件驱动等待（目标 < 100ms 接入）。
2. web 版 typeCode 表覆盖 `C2M_*` / `M2C_*`，对实测帧的识别率可量化；未知帧有明确记录与回退。
3. 至少 3 个核心流程（任务/扫荡、信件领取、竞技场或迷宫等）以「协议回执 + 页面锚点」双证据判定成功/失败，结果与模板路径逐项对账一致，且未知结果显著下降。
4. 性能：迷宫房间扫描（改造前 31 次 ≈ 430s/轮）与点击后固定停顿（≈80s/轮）明显下降，整轮不慢于现有 1427s 基线。
5. 全量单测通过（现有 64 项 + 新增协议/解码/桥接/降级用例），`compileall` 通过；提供一键回滚开关（配置项关闭即退回旧路径）。

## 非目标 / 明确不做
- 不照搬 Dustweave 的 Mono/Harmony 注入（WebGL 无 Mono，且其许可证禁止修改后再分发；只借鉴「证据驱动 + 就绪校验 + 幂等」设计）。
- 不注入调用未知 Unity 内部方法、不改内存写值、不构造/发送协议包。
- 模板匹配提速只是止血、不是根本修复：普通 ROI 匹配确实是毫秒级，但实测迷宫多尺度全图匹配一次房间扫描 13–17s（整轮 31 次 ≈ 430s，占基线 1427s 的 ~30%），所以先按 todo T12 降到约 1/4；准确率问题仍必须靠协议证据（T1–T11）根治，不能用「更快匹配」冒充。

## 2026-12-29 进展（PASS/任务奖励协议门控与页面加载竞态修复）
- 发现两处「看似接入、实际未用响应驱动」的缺口：PASS 配方的 `protocol_mark` 在请求发出之后，点击被转场吞掉后无请求却只能等模板超时；每日任务奖励点击入口后在页面尚未加载时把旧帧当「按钮灰显」，0 点击 0 请求却报完成，同时主页背景变化使旧 240×150 任务入口模板掉到 0.835 并误配相邻图标。
- 修复：`core/recipe.py` 的 `tap_img` 支持 `protocol_action` 门控（点击前 mark → 点击后等对应 M2C 回执 → 无回执且目标仍可见安全重试新 attempt_id；off/shadow 回退 `fallback_confirm`）；PASS 配方加 `if_red` 红点前置 + 1.2s 转场等待；`tasks/task_reward.py` 等任务页亮/灰按钮真正出现、每批用 `M2C_GetAllQuestReward` 回执确认、失败枚举停止、循环领到灰显（含完成数第 2 批）；`rec_任务奖励领取_01` 模板重裁至 120×140 紧贴图标（跨主页背景 0.952/0.970/1.000，不再误配）。
- 验证：全量 **173 条单测通过**、`py_compile` 通过；现场今日两任务已领完状态下实跑 `领取pass奖励` 以红点 0.0% 跳过、`每日任务奖励领取` 识别任务页灰显 3s 回主页（无重复点击/无消耗）；今日实际奖励已补领 2 批（含 `晶石×90`）。PASS/任务奖励「真实未领→协议 Success→关弹窗」成功路径待次日自然重置实测（不花宝石）。

## 2026-12-30 进展（按当天协议帧复核 4 个日常任务）
- 逐帧核对用户截图中的 `派遣领取 结果未知`、`同盟捐拜 完成`、`市场免费礼物 完成`、`免费召唤 失败`：前三项实际都已成功，但接入方式仍有缺口：派遣收到 `M2C_StartNextExplore=Success`×3 却被 `btn_accel` 模板失败降级成未知；同盟 `protocol_mark` 放在真正发请求的 `rec_02` 点击之后，回执永远漏在游标前；市场先到 `M2C_UpdateIap` 伴随推送遮住了 `M2C_BuyFreeIap=Success` 主回执；免费召唤/异策战则是入口模板带主页背景漂移，分数 0.878<0.88、0.8575<0.86 导致未发请求就失败。
- 修复：`core/shadow.py` 主回执优先（`protocol_reply/wait` 跳过 `no_result_enum` 伴随推送直到主回执或超时）；`tasks/dispatch.py` 协议 Success 直接完成、模板只作补充；`同盟捐拜.yaml` 改用 `tap_img protocol_action: guild_contribute_pray` 在 `rec_02` 点击前记游标、回执门控（`fallback_tap:false` 留给下一步点 `rec_03`），`core/recipe.py` 支持 `fallback_tap:false`；重裁 `tab_summon`/`tab_adventure` 模板去掉背景（跨三张主页 0.995~1.000 / 0.910~1.000）。
- 验证：全量 **178 单测通过**、`py_compile` 通过；当天帧/资源确认派遣领奖+3 队再派遣、同盟捐拜扣款 13,800 金币、市场免费礼物 free_point +10 均真实成功；06:45 完整轮统计成功13/部分1/失败2/未知1；重启后补跑免费召唤 2 抽、异策战 6/6 均成功（成功2/失败0/未知0，291s），另现场验证 12-29 PASS 回执 `M2C_GetAllQuestReward=Success` 与任务奖励 2 批循环生效。
