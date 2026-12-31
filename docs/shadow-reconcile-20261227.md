# 影子日志对账报告（T24）

- 生成时间：2026-12-27 08:32:16
- 扫描运行日志：29 份（F:\BaiduNetdiskDownload\NoPass\shuangqiong\KyHelper_Web\logs）
- 口径：模板结果取自 `logs/run_*.log`；协议证据取自该轮 `[protocol-shadow]` 指向的 `logs/protocol-shadow/shadow_*.jsonl` 与 `frames_*.jsonl`；全部只读离线解析。

## run_20261225_130905.log

- 本轮没有任务执行记录。


## run_20261225_190152.log

- 本轮没有任务执行记录。


## run_20261225_215352.log

- 本轮没有任务执行记录。


## run_20261226_071232.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/21 | 缩放100% | ✓ | ok |
| 2/21 | 游戏登录 | ? | 已完成 0，结果未知 1 |
| 3/21 | 体力领取 | – | stamina:已完成 0 |
| 4/21 | 派遣领取 | ? | claim:已完成 1；redispatch:已完成 0，结果未知 1 |
| 5/21 | 同盟捐拜 | ✓ | ok |
| 6/21 | 市场免费礼物 | ✓ | claim:已完成 1 |
| 7/21 | 免费召唤 | ✓ | summon:已完成 2 |
| 8/21 | 圣骑士送羁绊礼物 | ✓ | gift:1/1 |
| 9/21 | 主线冒险 | ✓ | total:1/1；Hard 16-3-3:已完成 1 |
| 10/21 | 遗迹关卡 | ✓ | total:1/1；结晶遗迹·魔·超级:已完成 1 |
| 11/21 | 竞技场3v3快速战斗 | ✓ | ok |
| 12/21 | 竞技场1v1快速战斗 | ✓ | ok |
| 13/21 | 资源收集 | ✓ | ok |
| 14/21 | 异策战 | ✓ | yice:已完成 6（安全上限 6） |
| 15/21 | 救援战·援助 | ✗ | rescue_aid:0/1 |
| 16/21 | 救援战·发起 | ✓ | rescue_start:1/1，游戏内批量数量未读取 |
| 17/21 | 迷宫挑战 | ✓ | maze_run:1/1；floors:已完成 5 |
| 18/21 | 周回-1223 | ✓ | ok |
| 19/21 | 领取PASS奖励 | ✓ | ok |
| 20/21 | 每日任务奖励领取 | ✓ | reward_batch:已完成 2 |
| 21/21 | 领取信件 | ✓ | ok |

- 汇总：`合计：ok 17 / unknown 2 / skip 1 / fail 1 · 1427s`

## run_20261226_121519.log

- 本轮没有任务执行记录。


## run_20261226_121719.log

- 本轮没有任务执行记录。


## run_20261226_121925.log

- 本轮没有任务执行记录。


## run_20261226_122104.log

- 本轮没有任务执行记录。


## run_20261226_173534.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 救援战·援助 | ✓ | rescue_aid:1/1 |
| 1/1 | 救援战·发起 | ✗ | rescue_start:0/1，游戏内批量数量未读取 |

- 汇总：`合计：fail 1 · 82s`
- 收帧：35（下行 23/上行 12/解码失败 9）；未映射下行：—
- 影子 `shadow_20261226_173548.jsonl`：存在=True；证据类型 M2C_Response×8、CharacterAp×4、CharacterBp×4、CharacterResource×4、AccountResource×4、M2C_UpdateQuest×3、M2C_GetRaidList×3、M2C_LoadMail×2、M2C_GetRaidReportList×2、M2C_UpdateRaid×2、M2C_JoinRaid×1；语义 response×8、ap×4、bp×4、character_resource×4、account_resource×4、quests×3、raid_list×3、mail_list×2、raid_report_list×2、raid_update×2、raid_join×1；命中动作 ap_recover, bp_recover, mail_claim, mail_delete, mail_load, quest_load, raid_help_set, raid_join, raid_list, raid_report_list, raid_update
  - 帧摘要：下行类型 M2C_Response×8、CharacterAp×4、CharacterBp×4、CharacterResource×4、AccountResource×4、M2C_UpdateQuest×3、M2C_GetRaidList×3、CharacterLogin×2、M2C_UpdateActivity×2、M2C_LoadMail×2、M2C_CheckEvent×2、M2C_GetRaidReportList×2 等 17 类；解码失败 ProtocolDecodeError: trailing 385 bytes after C2M_UpdateRaid×1、ProtocolDecodeError: token mismatch for GameCore.Battles.BattleCommand: got 0xadb03df0 want 0x660dedd4 at 193×1、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×1；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×2；—
- 影子 `shadow_20261226_173631.jsonl`：存在=True；证据类型 M2C_UpdateRaid×9、M2C_Response×2、M2C_CreateRaid×1、M2C_UpdateRaidHelp×1、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1；语义 raid_update×9、response×2、raid_create×1、raid_help×1、ap×1、bp×1、character_resource×1、account_resource×1、quests×1；命中动作 ap_recover, bp_recover, quest_load, raid_help_set, raid_start, raid_update
  - 帧摘要：下行类型 M2C_UpdateRaid×9、M2C_UpdateItem×2、M2C_Response×2、M2C_CreateRaid×1、M2C_UpdateRaidHelp×1、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1、M2C_UpdateRaidContribution×1、M2C_RaidEnd×1；解码失败 ProtocolDecodeError: trailing 129 bytes after C2M_UpdateRaid×8、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×1；—

## run_20261226_174931.log

- 本轮没有任务执行记录。


## run_20261226_175337.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 救援战·援助 | ✓ | rescue_aid:2/2 |

- 汇总：`合计：ok 1 · 97s`
- 收帧：121（下行 85/上行 36/解码失败 21）；未映射下行：—
- 影子 `shadow_20261226_175538.jsonl`：存在=True；证据类型 M2C_UpdateRaid×18、M2C_Response×17、M2C_GetRaidList×10、CharacterAp×5、CharacterBp×5、CharacterResource×5、AccountResource×5、M2C_GetRaidReportList×3、M2C_UpdateQuest×3、M2C_JoinRaid×2、M2C_UpdateItem×2、M2C_UpdateRaidContribution×2 等 14 类；语义 raid_update×18、response×17、raid_list×10、ap×5、bp×5、character_resource×5、account_resource×5、raid_report_list×3、quests×3、raid_join×2、item_update×2、raid_contribution×2 等 14 类；命中动作 ap_recover, bp_recover, item_update, mail_claim, mail_delete, mail_load, quest_load, raid_contribution, raid_help_set, raid_join, raid_list, raid_report_list, raid_reward, raid_update
  - 帧摘要：下行类型 M2C_UpdateRaid×18、M2C_Response×17、M2C_GetRaidList×10、CharacterAp×5、CharacterBp×5、CharacterResource×5、AccountResource×5、M2C_GetRaidReportList×3、M2C_UpdateQuest×3、M2C_JoinRaid×2、M2C_UpdateItem×2、M2C_UpdateRaidContribution×2 等 17 类；解码失败 ProtocolDecodeError: token mismatch for GameCore.Battles.BattleCommand: got 0xadb03df0 want 0x660dedd4 at 193×14、ProtocolDecodeError: trailing 129 bytes after C2M_UpdateRaid×4、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×2；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「救援战·援助」运行中协议回执：M2C_RaidEnd：贡献 100 / 奖励 26 件 / 排名 2 / 返 BP False
- 任务「救援战·援助」运行中协议回执：M2C_UpdateRaid.battleEnd=True，确认已结算

## run_20261226_180340.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 体力领取 | ✗ | stamina:已完成 0 |

- 汇总：`合计：fail 1 · 4s`
- 收帧：8（下行 7/上行 1/解码失败 0）；未映射下行：—
- 影子 `shadow_20261226_180351.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_GetActivityDailyAp×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、activity_daily_ap×1、response×1；命中动作 activity_daily_ap, ap_recover, bp_recover, stamina_claim
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateActivity×1、M2C_GetActivityDailyAp×1、M2C_Response×1；解码失败 —；—

## run_20261226_180525.log

- 本轮没有任务执行记录。


## run_20261226_180945.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 圣骑士送羁绊礼物 | ✓ | gift:1/1 |
| 1/1 | 主线冒险 | ✓ | total:1/1；Hard 15-3-3:已完成 1 |

- 汇总：`合计：ok 1 · 46s`
- 收帧：12（下行 9/上行 3/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_181021.jsonl`：存在=True；证据类型 M2C_Response×2、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_GiftHeroFeel×1；语义 response×2、ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、paladin_gift×1；命中动作 ap_recover, bp_recover, item_update, paladin_gift
  - 帧摘要：下行类型 M2C_Response×2、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateHero×1、M2C_UpdateHeroIllustration×1、M2C_UpdateItem×1、M2C_GiftHeroFeel×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x08659c78×1、ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261226_181051.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_Response×1、M2C_SkipStageBattle×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、quests×1、response×1、story_sweep×1；命中动作 ap_recover, bp_recover, item_update, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_Response×1、M2C_SkipStageBattle×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「圣骑士送羁绊礼物」运行中协议回执：M2C_GiftHeroFeel=Success：羁绊 11097→11098，道具 3001×1
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261226_181901.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 主线冒险 | ✓ | total:1/1；Hard 15-3-3:已完成 1 |

- 汇总：`合计：ok 1 · 76s`
- 收帧：23（下行 19/上行 4/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_181913.jsonl`：存在=True；证据类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_SkipStageBattle×1、M2C_LoadMail×1；语义 ap×2、bp×2、character_resource×2、account_resource×2、quests×2、response×2、item_update×1、story_sweep×1、mail_list×1；命中动作 ap_recover, bp_recover, item_update, mail_claim, mail_delete, mail_load, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261226_182405.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 主线冒险 | ✓ | total:1/1；Hard 9-3-3:已完成 1 |

- 汇总：`合计：ok 1 · 55s`
- 收帧：23（下行 19/上行 4/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_182418.jsonl`：存在=True；证据类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_SkipStageBattle×1、M2C_LoadMail×1；语义 ap×2、bp×2、character_resource×2、account_resource×2、quests×2、response×2、item_update×1、story_sweep×1、mail_list×1；命中动作 ap_recover, bp_recover, item_update, mail_claim, mail_delete, mail_load, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261226_182953.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 主线冒险 | ◐ | total:1/2；AP/扫荡券不足或数量无法继续增加，提前收工；Hard 16-3-3:已完成 1 |

- 汇总：`合计：partial 1 · 76s`
- 收帧：13（下行 9/上行 4/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_183007.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_SkipStageBattle×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、quests×1、story_sweep×1、response×1；命中动作 ap_recover, bp_recover, item_update, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、M2C_Response×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261226_184830.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 主线冒险 | ✗ | total:0/2 |

- 汇总：`合计：fail 1 · 8s`
- 收帧：11（下行 10/上行 1/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_190043.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1、M2C_LoadMail×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、quests×1、mail_list×1、response×1；命中动作 ap_recover, bp_recover, mail_claim, mail_delete, mail_load, quest_load
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_UpdateQuest×1、M2C_LoadMail×1、M2C_CheckEvent×1、M2C_Response×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—

## run_20261226_190514.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 主线冒险 | ◐ | total:1/2；AP/扫荡券不足或数量无法继续增加，提前收工；Hard 16-3-3:已完成 1 |

- 汇总：`合计：partial 1 · 29s`
- 收帧：12（下行 9/上行 3/解码失败 1）；未映射下行：—
- 影子 `shadow_20261226_190518.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_SkipStageBattle×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、quests×1、story_sweep×1、response×1；命中动作 ap_recover, bp_recover, item_update, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、M2C_Response×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261226_191806.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 周回-结晶 | ✓ | ok |

- 汇总：`合计：ok 1 · 12s`
- 收帧：10（下行 9/上行 1/解码失败 0）；未映射下行：—
- 影子 `shadow_20261226_192259.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_SkipStageBattle×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、quests×1、story_sweep×1、response×1；命中动作 ap_recover, bp_recover, item_update, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、M2C_Response×1；解码失败 —；—

## run_20261226_233400.log

- 本轮没有任务执行记录。


## run_20261227_073453.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 游戏登录 | – | 用户停止 |
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 游戏登录 | ✓ | ok |

- 汇总：`合计：ok 1 · 11s`
- 收帧：3（下行 2/上行 1/解码失败 1）；未映射下行：—
- 影子 `shadow_20261227_073956.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_074210.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_074232.jsonl`：存在=True；证据类型 CharacterResource×1、M2C_Response×1；语义 character_resource×1、response×1；命中动作 —
  - 帧摘要：下行类型 CharacterResource×1、M2C_Response×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x9fb22dd8×1；—

## run_20261227_075038.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |

- 汇总：`合计：ok 1 · 3s`
- 收帧：0（下行 0/上行 0/解码失败 0）；未映射下行：—
- 影子 `shadow_20261227_075059.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—

## run_20261227_075129.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 领取信件 | ✓ | ok |
| 1/1 | 每日任务奖励领取 | ✓ | ok |
| 1/1 | 派遣领取 | ? | claim:已完成 1；redispatch:已完成 0，结果未知 1 |

- 汇总：`合计：unknown 1 · 28s`
- 收帧：39（下行 35/上行 4/解码失败 1）；未映射下行：—
- 影子 `shadow_20261227_075146.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075157.jsonl`：存在=True；证据类型 M2C_Response×2、M2C_LoadMail×1、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1；语义 response×2、mail_list×1、ap×1、bp×1、character_resource×1、account_resource×1、item_update×1；命中动作 ap_recover, bp_recover, item_update, mail_claim, mail_delete, mail_load
  - 帧摘要：下行类型 M2C_Response×2、M2C_LoadMail×1、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_RewardMail×1；解码失败 ProtocolDecodeError: unknown typeCode 0x19e378b0×1；—
- 影子 `shadow_20261227_075251.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、quests×1、response×1；命中动作 ap_recover, bp_recover, quest_load
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1、M2C_Response×1；解码失败 ProtocolDecodeError: unknown typeCode 0xa196c8bc×1；—
- 影子 `shadow_20261227_075325.jsonl`：存在=True；证据类型 CharacterAp×4、CharacterBp×4、CharacterResource×4、AccountResource×4、M2C_UpdateQuest×4、M2C_Response×4、M2C_StartNextExplore×3、M2C_UpdateHero×1、M2C_UpdateItem×1、M2C_FinishAllExplore×1；语义 ap×4、bp×4、character_resource×4、account_resource×4、quests×4、ack×4、response×4、hero_update×1、item_update×1；命中动作 ap_recover, bp_recover, expedition_finish, expedition_start, item_update, quest_load
  - 帧摘要：下行类型 CharacterAp×4、CharacterBp×4、CharacterResource×4、AccountResource×4、M2C_UpdateQuest×4、M2C_UpdateExplore×4、M2C_Response×4、M2C_StartNextExplore×3、M2C_UpdateHero×1、M2C_UpdateItem×1、M2C_UpdateExploreHeroRecord×1、M2C_FinishAllExplore×1；解码失败 ProtocolDecodeError: unknown typeCode 0x81d741a8×1；—
- 任务「领取信件」运行中协议回执：M2C_LoadMail 已收到（unread_count=9，unclaimed_count=9，deleted_count=0）
- 任务「领取信件」运行中协议回执：，按模板路径继续
- 任务「派遣领取」运行中协议回执：，按模板滚动查找已归来
- 任务「派遣领取」运行中协议回执：，按模板弹窗关闭确认
- 任务「派遣领取」运行中协议回执：，按模板确认派遣状态

## run_20261227_075538.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 游戏登录 | ✓ | ok |
| 1/1 | 体力领取 | ✗ | stamina:已完成 0 |

- 汇总：`合计：fail 1 · 12s`
- 收帧：0（下行 0/上行 0/解码失败 0）；未映射下行：—
- 影子 `shadow_20261227_075559.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075608.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075617.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—

## run_20261227_075738.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 游戏登录 | ✓ | ok |
| 1/1 | 体力领取 | – | stamina:已完成 0 |
| 1/1 | 派遣领取 | – | claim:已完成 0 |
| 1/1 | 同盟捐拜 | ✓ | ok |
| 1/1 | 市场免费礼物 | ✓ | claim:已完成 1 |
| 1/1 | 免费召唤 | ✓ | summon:已完成 2 |
| 1/1 | 圣骑士送羁绊礼物 | ✓ | gift:1/1 |
| 1/1 | 主线冒险 | ✓ | total:1/1；Hard 16-3-3:已完成 1 |
| 1/1 | 遗迹关卡 | ✓ | total:1/1；结晶遗迹·魔·超级:已完成 1 |
| 1/1 | 竞技场3v3快速战斗 | ✓ | ok |
| 1/1 | 竞技场1v1快速战斗 | ✓ | ok |
| 1/1 | 资源收集 | ✓ | ok |
| 1/1 | 异策战 | ✓ | yice:已完成 6（安全上限 6） |
| 1/1 | 救援战·援助 | ✗ | rescue_aid:0/2 |

- 汇总：`合计：fail 1 · 0s`
- 收帧：0（下行 0/上行 0/解码失败 0）；未映射下行：—
- 影子 `shadow_20261227_075754.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075802.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075808.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075829.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_075900.jsonl`：存在=True；证据类型 M2C_Response×2、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_GuildContributeAndPray×1；语义 response×2、ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、ack×1；命中动作 ap_recover, bp_recover, guild_contribute_pray, item_update
  - 帧摘要：下行类型 M2C_Response×2、CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_GuildContributeAndPray×1；解码失败 ProtocolDecodeError: token mismatch for GameCore.Guilds.GuildClient[]: got 0x9ae9a0b1 want 0x1a3920ed at 10×2、ProtocolDecodeError: unknown typeCode 0x0365d0a4×1；—
- 影子 `shadow_20261227_075912.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、response×1；命中动作 ap_recover, bp_recover
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateIap×1、M2C_BuyFreeIap×1、M2C_Response×1；解码失败 —；—
- 影子 `shadow_20261227_075933.jsonl`：存在=True；证据类型 CharacterResource×4、M2C_Response×4、CharacterAp×3、CharacterBp×3、AccountResource×3、M2C_UpdateQuest×3、M2C_UpdateItem×2、M2C_CheckLimitIapTrigger×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1、M2C_CheckEvent×1；语义 character_resource×4、response×4、ap×3、bp×3、account_resource×3、quests×3、item_update×2、ack×1、character_login×1、activity_update×1、mail_list×1、check_event×1；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load
  - 帧摘要：下行类型 CharacterResource×4、M2C_Response×4、CharacterAp×3、CharacterBp×3、AccountResource×3、M2C_UpdateQuest×3、M2C_UpdateDraw×2、M2C_UpdateItem×2、M2C_CheckLimitIapTrigger×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 ProtocolDecodeError: token mismatch for GameCore.Draws.DrawItemResult[]: got 0xbb12aa7d want 0xc0d49859 at 87×1、ProtocolDecodeError: token mismatch for GameCore.Draws.DrawItemResult[]: got 0xbb12aa7d want 0xc0d49859 at 24×1；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080011.jsonl`：存在=True；证据类型 M2C_Response×3、CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_UpdateHero×1、M2C_UpdateHeroIllustration×1、M2C_UpdateItem×1、M2C_GiftHeroFeel×1、CharacterLogin×1、M2C_UpdateActivity×1 等 14 类；语义 response×3、ap×2、bp×2、character_resource×2、account_resource×2、quests×2、hero_update×1、hero_illustration_update×1、item_update×1、paladin_gift×1、character_login×1、activity_update×1 等 14 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, paladin_gift, quest_load
  - 帧摘要：下行类型 M2C_Response×3、CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_UpdateHero×1、M2C_UpdateHeroIllustration×1、M2C_UpdateItem×1、M2C_GiftHeroFeel×1、CharacterLogin×1、M2C_UpdateActivity×1 等 14 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x08659c78×1、ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080038.jsonl`：存在=True；证据类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；语义 ap×2、bp×2、character_resource×2、account_resource×2、quests×2、response×2、item_update×1、stage_update×1、story_sweep×1、character_login×1、activity_update×1、mail_list×1 等 13 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080102.jsonl`：存在=True；证据类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；语义 ap×2、bp×2、character_resource×2、account_resource×2、quests×2、response×2、item_update×1、stage_update×1、story_sweep×1、character_login×1、activity_update×1、mail_list×1 等 13 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_UpdateQuest×2、M2C_Response×2、M2C_UpdateItem×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080132.jsonl`：存在=True；证据类型 M2C_Response×13、CharacterAp×6、CharacterBp×6、CharacterResource×6、AccountResource×6、M2C_UpdateQuest×5、M2C_CreateBigPvpBattle×5、M2C_UpdateItem×1、M2C_GetBigPvpCoin×1；语义 response×13、ap×6、bp×6、character_resource×6、account_resource×6、ack×6、quests×5、item_update×1；命中动作 ap_recover, arena3_battle, arena3_coin, bp_recover, item_update, quest_load
  - 帧摘要：下行类型 M2C_Response×13、M2C_LoadBigPvp×7、CharacterAp×6、CharacterBp×6、CharacterResource×6、AccountResource×6、M2C_UpdateQuest×5、M2C_CreateBigPvpBattle×5、M2C_LoadPvpSwitch×1、M2C_UpdateItem×1、M2C_GetBigPvpCoin×1；解码失败 ProtocolDecodeError: unknown typeCode 0x589f2638×6、ProtocolDecodeError: unknown typeCode 0xbf2fc7dc×1、ProtocolDecodeError: unknown typeCode 0x9ccfbfac×1；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080216.jsonl`：存在=True；证据类型 M2C_Response×14、CharacterAp×7、CharacterBp×7、CharacterResource×7、AccountResource×7、M2C_UpdateQuest×6、M2C_CreatePvpBattle×5、M2C_UpdateItem×2、M2C_GetPvpCoin×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；语义 response×14、ap×7、bp×7、character_resource×7、account_resource×7、quests×6、pvp_battle_start×5、item_update×2、ack×1、character_login×1、activity_update×1、mail_list×1 等 13 类；命中动作 ap_recover, arena1_battle, arena1_coin, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, pvp_battle_start, quest_load
  - 帧摘要：下行类型 M2C_Response×14、M2C_LoadPvp×7、CharacterAp×7、CharacterBp×7、CharacterResource×7、AccountResource×7、M2C_UpdateQuest×6、M2C_CreatePvpBattle×5、M2C_UpdateItem×2、M2C_LoadPvpSwitch×1、M2C_GetPvpCoin×1、CharacterLogin×1 等 15 类；解码失败 ProtocolDecodeError: unknown typeCode 0x49d4d514×6、ProtocolDecodeError: unknown typeCode 0xbf2fc7dc×1、ProtocolDecodeError: unknown typeCode 0xfc155980×1；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080300.jsonl`：存在=True；证据类型 CharacterAp×3、CharacterBp×3、CharacterResource×3、AccountResource×3、M2C_UpdateQuest×3、M2C_Response×3、M2C_UpdateItem×2、M2C_UpdateStage×2、M2C_SkipStageBattle×2、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；语义 ap×3、bp×3、character_resource×3、account_resource×3、quests×3、response×3、item_update×2、stage_update×2、story_sweep×2、character_login×1、activity_update×1、mail_list×1 等 13 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×3、CharacterBp×3、CharacterResource×3、AccountResource×3、M2C_UpdateQuest×3、M2C_Response×3、M2C_UpdateItem×2、M2C_UpdateStage×2、M2C_SkipStageBattle×2、CharacterLogin×1、M2C_UpdateActivity×1、M2C_LoadMail×1 等 13 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080321.jsonl`：存在=True；证据类型 M2C_Response×19、CharacterAp×9、CharacterBp×9、CharacterResource×9、AccountResource×9、M2C_UpdateActivity×9、M2C_SkipActivityLimitBattle×4、M2C_CreateActivityLimitBattle×2、M2C_VerifyActivityLimitBattle×2、CharacterLogin×1、M2C_UpdateQuest×1、M2C_LoadMail×1 等 13 类；语义 response×19、ap×9、bp×9、character_resource×9、account_resource×9、activity_update×9、ack×8、character_login×1、quests×1、mail_list×1、check_event×1；命中动作 ap_recover, bp_recover, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, yice_battle_start, yice_battle_verify, yice_skip
  - 帧摘要：下行类型 M2C_Response×19、M2C_LoadActivityLimitRanking×10、CharacterAp×9、CharacterBp×9、CharacterResource×9、AccountResource×9、M2C_UpdateActivity×9、M2C_SkipActivityLimitBattle×4、M2C_CreateActivityLimitBattle×2、M2C_VerifyActivityLimitBattle×2、CharacterLogin×1、M2C_UpdateQuest×1 等 14 类；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080737.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 任务「派遣领取」运行中协议回执：，按模板滚动查找已归来
- 任务「圣骑士送羁绊礼物」运行中协议回执：M2C_GiftHeroFeel=Success：羁绊 11098→11099，道具 3001×1
- 任务「主线冒险」运行中协议回执：M2C_SkipStageBattle times=1，确认扫荡成功

## run_20261227_080803.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 游戏登录 | ✓ | ok |
| 1/1 | 救援战·援助 | ✗ | rescue_aid:0/2 |

- 汇总：`合计：fail 1 · 1s`
- 收帧：0（下行 0/上行 0/解码失败 0）；未映射下行：—
- 影子 `shadow_20261227_080815.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_080823.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_080829.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—

## run_20261227_080851.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 游戏登录 | ✓ | ok |
| 1/1 | 救援战·援助 | ✓ | rescue_aid:2/2 |
| 1/1 | 救援战·发起 | ✓ | rescue_start:1/1，游戏内批量数量未读取 |
| 1/1 | 迷宫挑战 | ✓ | maze_run:1/1；floors:已完成 5 |
| 1/1 | 周回-结晶 | ✓ | ok |
| 1/1 | 领取PASS奖励 | ✓ | ok |
| 1/1 | 领取信件 | ✓ | ok |
| 1/1 | 每日任务奖励领取 | ✓ | reward_batch:已完成 2 |

- 汇总：`合计：ok 1 · 9s`
- 收帧：24（下行 21/上行 3/解码失败 1）；未映射下行：—
- 影子 `shadow_20261227_080904.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_080908.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_UpdateQuest×1、M2C_LoadMail×1、M2C_CheckEvent×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、character_login×1、activity_update×1、quests×1、mail_list×1、check_event×1、response×1；命中动作 ap_recover, bp_recover, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、CharacterLogin×1、M2C_UpdateActivity×1、M2C_UpdateQuest×1、M2C_LoadMail×1、M2C_CheckEvent×1、M2C_Response×1；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_080945.jsonl`：存在=True；证据类型 M2C_Response×22、M2C_GetRaidList×15、M2C_UpdateRaid×14、CharacterAp×5、CharacterBp×5、CharacterResource×5、AccountResource×5、M2C_UpdateQuest×4、M2C_GetRaidReportList×3、M2C_JoinRaid×2、M2C_UpdateItem×2、M2C_UpdateRaidContribution×2 等 17 类；语义 response×22、raid_list×15、raid_update×14、ap×5、bp×5、character_resource×5、account_resource×5、quests×4、raid_report_list×3、raid_join×2、item_update×2、raid_contribution×2 等 17 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, raid_contribution, raid_help_set, raid_join, raid_list, raid_report_list, raid_reward, raid_update
  - 帧摘要：下行类型 M2C_Response×22、M2C_GetRaidList×15、M2C_UpdateRaid×14、CharacterAp×5、CharacterBp×5、CharacterResource×5、AccountResource×5、M2C_UpdateQuest×4、M2C_GetRaidReportList×3、M2C_JoinRaid×2、M2C_UpdateItem×2、M2C_UpdateRaidContribution×2 等 17 类；解码失败 ProtocolDecodeError: token mismatch for GameCore.Battles.BattleCommand: got 0xadb03df0 want 0x660dedd4 at 193×11、ProtocolDecodeError: trailing 129 bytes after C2M_UpdateRaid×3、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×2；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_081130.jsonl`：存在=True；证据类型 M2C_UpdateRaid×9、M2C_UpdateQuest×3、M2C_Response×3、M2C_UpdateItem×2、CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_CreateRaid×1、M2C_UpdateRaidHelp×1、M2C_UpdateRaidContribution×1、M2C_RaidEnd×1 等 16 类；语义 raid_update×9、quests×3、response×3、item_update×2、ap×2、bp×2、character_resource×2、account_resource×2、raid_create×1、raid_help×1、raid_contribution×1、raid_reward×1 等 16 类；命中动作 ap_recover, bp_recover, item_update, login_enter, mail_claim, mail_delete, mail_load, monthly_activity_load, quest_load, raid_contribution, raid_help_set, raid_reward, raid_start, raid_update
  - 帧摘要：下行类型 M2C_UpdateRaid×9、M2C_UpdateQuest×3、M2C_Response×3、M2C_UpdateItem×2、CharacterAp×2、CharacterBp×2、CharacterResource×2、AccountResource×2、M2C_CreateRaid×1、M2C_UpdateRaidHelp×1、M2C_UpdateRaidContribution×1、M2C_RaidEnd×1 等 16 类；解码失败 ProtocolDecodeError: trailing 129 bytes after C2M_UpdateRaid×8、ProtocolDecodeError: token mismatch for GameCore.Battles.BattleCommand: got 0xadb03df0 want 0x660dedd4 at 193×1、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×1；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_081221.jsonl`：存在=True；证据类型 M2C_Response×49、CharacterAp×44、CharacterBp×44、CharacterResource×44、AccountResource×44、M2C_UpdateItem×26、M2C_UpdateQuest×26、M2C_SkipSkyTowerBattle×26、M2C_SkyTowerRewardSelect×18、M2C_SkyTowerAreaSelect×5；语义 ack×49、response×49、ap×44、bp×44、character_resource×44、account_resource×44、item_update×26、quests×26；命中动作 ap_recover, bp_recover, item_update, maze_area_select, maze_reward_select, maze_skip, quest_load
  - 帧摘要：下行类型 M2C_UpdateSkyTower×49、M2C_Response×49、CharacterAp×44、CharacterBp×44、CharacterResource×44、AccountResource×44、M2C_UpdateItem×26、M2C_UpdateQuest×26、M2C_SkipSkyTowerBattle×26、M2C_SkyTowerRewardSelect×18、M2C_UpdateSkyTowerHero×13、M2C_SkyTowerAreaSelect×5；解码失败 —；known-unparsed 上行壳 ProtocolDecodeError: unknown typeCode 0x421b5d08×1；—
- 影子 `shadow_20261227_081801.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、item_update×1、quests×1、stage_update×1、story_sweep×1、response×1；命中动作 ap_recover, bp_recover, item_update, quest_load, story_sweep
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateItem×1、M2C_UpdateQuest×1、M2C_UpdateStage×1、M2C_SkipStageBattle×1、M2C_Response×1；解码失败 —；—
- 影子 `shadow_20261227_081819.jsonl`：存在=True；证据类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateQuest×1、M2C_GetAllQuestReward×1、M2C_Response×1；语义 ap×1、bp×1、character_resource×1、account_resource×1、quests×1、quest_rewards_all×1、response×1；命中动作 ap_recover, bp_recover, pass_claim, quest_claim_all, quest_load
  - 帧摘要：下行类型 CharacterAp×1、CharacterBp×1、CharacterResource×1、AccountResource×1、M2C_UpdateMonthlyActivity×1、M2C_UpdateQuest×1、M2C_GetAllQuestReward×1、M2C_Response×1；解码失败 —；—
- 影子 `shadow_20261227_081831.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_081838.jsonl`：存在=True；证据类型 CharacterAp×3、CharacterBp×3、CharacterResource×3、AccountResource×3、M2C_UpdateQuest×3、M2C_Response×3、M2C_GetAllQuestReward×2、M2C_UpdateItem×1；语义 ap×3、bp×3、character_resource×3、account_resource×3、quests×3、response×3、quest_rewards_all×2、item_update×1；命中动作 ap_recover, bp_recover, item_update, pass_claim, quest_claim_all, quest_load
  - 帧摘要：下行类型 CharacterAp×3、CharacterBp×3、CharacterResource×3、AccountResource×3、M2C_UpdateQuest×3、M2C_Response×3、M2C_GetAllQuestReward×2、M2C_UpdateItem×1；解码失败 ProtocolDecodeError: unknown typeCode 0xa196c8bc×1；—
- 任务「救援战·援助」运行中协议回执：M2C_UpdateRaid.battleEnd=True，确认已结算
- 任务「救援战·援助」运行中协议回执：M2C_RaidEnd：贡献 100 / 奖励 29 件 / 排名 1 / 返 BP False
- 任务「救援战·发起」运行中协议回执：M2C_CreateRaid=Success，确认已开战
- 任务「救援战·发起」运行中协议回执：M2C_RaidEnd：贡献 100 / 奖励 37 件 / 排名 1 / 返 BP False
- 任务「每日任务奖励领取」运行中协议回执：M2C_GetAllQuestReward=Success，任务 33 条 / 金币 +0 / 道具 +10
- 任务「每日任务奖励领取」运行中协议回执：M2C_GetAllQuestReward=Success，任务 22 条 / 金币 +0 / 道具 +0

## run_20261227_083021.log

| # | 任务 | 模板结果 | 备注 |
|---|---|---|---|
| 1/1 | 缩放100% | ✓ | ok |
| 1/1 | 领取PASS奖励 | ✗ | 等待 [rec_领取pass奖励_02] 超时 6s（现场：F:\BaiduNetdiskDownload\NoPass\shuangqiong\KyHelper_Web\logs\fails\083058_timeout_rec_领取pass奖励_02.png） |
| 1/1 | 游戏登录 | ✓ | ok |

- 汇总：`合计：ok 1 · 4s`
- 收帧：0（下行 0/上行 0/解码失败 0）；未映射下行：—
- 影子 `shadow_20261227_083039.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_083050.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—
- 影子 `shadow_20261227_083106.jsonl`：存在=False；证据类型 —；语义 —；命中动作 —
  - 帧摘要：下行类型 —；解码失败 —；—

## 汇总

- 影子语义类型累计：M2C_Response×190、CharacterResource×122、CharacterAp×120、CharacterBp×120、AccountResource×120、M2C_UpdateQuest×84、M2C_UpdateItem×54、M2C_UpdateRaid×52、M2C_GetRaidList×28、M2C_SkipSkyTowerBattle×26、M2C_UpdateActivity×18、M2C_SkyTowerRewardSelect×18 等 40 类
- 未映射下行类型累计：—
- 解码失败累计：ProtocolDecodeError: token mismatch for GameCore.Battles.BattleCommand: got 0xadb03df0 want 0x660dedd4 at 193×27、ProtocolDecodeError: trailing 129 bytes after C2M_UpdateRaid×23、ProtocolDecodeError: nullable token mismatch for System.Guid?: got 0xffffffff want 0 or 0xdd637680 at 95×7、ProtocolDecodeError: unknown typeCode 0x589f2638×6、ProtocolDecodeError: unknown typeCode 0x49d4d514×6、ProtocolDecodeError: unknown typeCode 0xa196c8bc×2、ProtocolDecodeError: token mismatch for GameCore.Guilds.GuildClient[]: got 0x9ae9a0b1 want 0x1a3920ed at 10×2、ProtocolDecodeError: unknown typeCode 0xbf2fc7dc×2、ProtocolDecodeError: trailing 385 bytes after C2M_UpdateRaid×1、ProtocolDecodeError: unknown typeCode 0x19e378b0×1、ProtocolDecodeError: unknown typeCode 0x81d741a8×1、ProtocolDecodeError: unknown typeCode 0x0365d0a4×1 等 16 类
- known-unparsed 上行壳累计：ProtocolDecodeError: unknown typeCode 0x421b5d08×22、ProtocolDecodeError: unknown typeCode 0x08659c78×2、ProtocolDecodeError: unknown typeCode 0x9fb22dd8×1

### 证据动作覆盖（来自影子日志）

| 动作 | 标签 | verified | 命中日志数 | 日志 |
|---|---|---|---|---|
| activity_daily_ap | 领取活动每日 AP/BP | — | 1 | run_20261226_180340.log |
| activity_login_load | 查看活动登录奖励（GET 盖章） | — | 0 | — |
| ap_recover | 恢复 AP（自然/道具，不含购买） | — | 32 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_180340.log、run_20261226_180945.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_182953.log、run_20261226 |
| arena1_battle | 竞技场 1v1 快速战斗（C2M_CreatePvpBattle） | ✅ | 1 | run_20261227_075738.log |
| arena1_coin | 竞技场 1v1 领取竞技币 | ✅ | 1 | run_20261227_075738.log |
| arena3_battle | 竞技场 3v3 快速战斗（C2M_CreateBigPvpBattle） | ✅ | 1 | run_20261227_075738.log |
| arena3_coin | 竞技场 3v3 领取竞技币 | ✅ | 1 | run_20261227_075738.log |
| arena_load | 竞技场列表/入口状态（LoadPvp/LoadBigPvp/PvpSwitch） | ✅ | 0 | — |
| bp_recover | 恢复 BP（自然/道具，不含购买） | — | 32 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_180340.log、run_20261226_180945.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_182953.log、run_20261226 |
| expedition_cancel | 取消派遣 | — | 0 | — |
| expedition_finish | 派遣完成/领取 | ✅ | 1 | run_20261227_075129.log |
| expedition_load | 打开派遣列表 | — | 0 | — |
| expedition_speed | 派遣加速 | — | 0 | — |
| expedition_start | 开始派遣/同队伍再派遣 | ✅ | 1 | run_20261227_075129.log |
| guild_contribute_pray | 同盟快速捐赠/祈祷（C2M_GuildContributeAndPray） | ✅ | 1 | run_20261227_075738.log |
| item_update | 道具数量更新（M2C_UpdateItem） | ✅ | 23 | run_20261226_175337.log、run_20261226_180945.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_182953.log、run_20261226_190514.log、run_20261226_191806.log、run_20261227 |
| login_enter | 标题页 GAME START / 登录进入 | ✅ | 10 | run_20261227_075738.log、run_20261227_080851.log |
| mail_claim | 领取信件/全部领取 | ✅ | 16 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_184830.log、run_20261227_075129.log、run_20261227_075738.log、run_20261227 |
| mail_delete | 删除信件 | — | 16 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_184830.log、run_20261227_075129.log、run_20261227_075738.log、run_20261227 |
| mail_load | 打开信件列表 | ✅ | 16 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_184830.log、run_20261227_075129.log、run_20261227_075738.log、run_20261227 |
| market_free_gift | 市场免费礼物（C2M_BuyFreeIap） | ✅ | 0 | — |
| maze_area_select | 迷宫选门进入（C2M_SkyTowerAreaSelect） | ✅ | 1 | run_20261227_080851.log |
| maze_battle_start | 迷宫房间挑战开战（C2M_CreateSkyTowerBattle） | — | 0 | — |
| maze_battle_verify | 迷宫房间战斗结算（C2M_VerifySkyTowerBattle） | — | 0 | — |
| maze_reward_select | 迷宫加护三选一（C2M_SkyTowerRewardSelect） | ✅ | 1 | run_20261227_080851.log |
| maze_skip | 迷宫房间扫荡券（C2M_SkipSkyTowerBattle） | ✅ | 1 | run_20261227_080851.log |
| maze_state | 迷宫当前层状态（Load/UpdateSkyTower） | ✅ | 0 | — |
| monthly_activity_load | 商店月卡/月度活动状态（M2C_UpdateMonthlyActivity） | ✅ | 10 | run_20261227_075738.log、run_20261227_080851.log |
| paladin_gift | 圣骑士羁绊送礼（C2M_GiftHeroFeel / C2M_AutoGiftHero） | ✅ | 2 | run_20261226_180945.log、run_20261227_075738.log |
| pass_claim | 领取 PASS 奖励 | ✅ | 2 | run_20261227_080851.log |
| pvp_battle_start | 竞技场 1v1 开局 | ✅ | 1 | run_20261227_075738.log |
| quest_claim_all | 一键领取全部任务奖励（含 PASS 批量领取） | ✅ | 2 | run_20261227_080851.log |
| quest_claim_one | 领取单个任务奖励 | — | 0 | — |
| quest_load | 加载任务列表 | — | 27 | run_20261226_173534.log、run_20261226_175337.log、run_20261226_180945.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_182953.log、run_20261226_184830.log、run_20261226 |
| raid_contribution | 救援战贡献更新（M2C_UpdateRaidContribution） | ✅ | 3 | run_20261226_175337.log、run_20261227_080851.log |
| raid_help_set | 修改救援战求助范围 | ✅ | 5 | run_20261226_173534.log、run_20261226_175337.log、run_20261227_080851.log |
| raid_join | 援助别人的救援战（参加） | ✅ | 3 | run_20261226_173534.log、run_20261226_175337.log、run_20261227_080851.log |
| raid_list | 打开救援清单/刷新 | ✅ | 3 | run_20261226_173534.log、run_20261226_175337.log、run_20261227_080851.log |
| raid_report_list | 查看救援战斗结果 | ✅ | 3 | run_20261226_173534.log、run_20261226_175337.log、run_20261227_080851.log |
| raid_reward | 救援战结算奖励（M2C_RaidEnd.endPlay） | ✅ | 3 | run_20261226_175337.log、run_20261227_080851.log |
| raid_start | 发起自己的救援战 | ✅ | 2 | run_20261226_173534.log、run_20261227_080851.log |
| raid_update | 救援战挑战结算上报 | ✅ | 5 | run_20261226_173534.log、run_20261226_175337.log、run_20261227_080851.log |
| stamina_claim | 体力领取（特典 AP 一并领取） | — | 1 | run_20261226_180340.log |
| story_battle_start | 主线挑战开战（C2M_CreateStageBattle） | — | 0 | — |
| story_battle_verify | 主线战斗结算（C2M_VerifyStageBattle） | — | 0 | — |
| story_sweep | 主线/遗迹扫荡（C2M_SkipStageBattle） | ✅ | 10 | run_20261226_180945.log、run_20261226_181901.log、run_20261226_182405.log、run_20261226_182953.log、run_20261226_190514.log、run_20261226_191806.log、run_20261227_075738.log、run_20261227 |
| summon_free_draw | 免费召唤（C2M_DrawCard） | ✅ | 0 | — |
| yice_battle_start | 异策战开战（C2M_CreateActivityLimitBattle） | ✅ | 1 | run_20261227_075738.log |
| yice_battle_verify | 异策战结算上报（C2M_VerifyActivityLimitBattle） | ✅ | 1 | run_20261227_075738.log |
| yice_ranking_load | 异策战排行榜刷新（C2M_LoadActivityLimitRanking） | ✅ | 0 | — |
| yice_skip | 异策战 SKIP（C2M_SkipActivityLimitBattle） | ✅ | 1 | run_20261227_075738.log |

- 尚无影子日志命中的动作（14）：activity_login_load, arena_load, expedition_cancel, expedition_load, expedition_speed, market_free_gift, maze_battle_start, maze_battle_verify, maze_state, quest_claim_one, story_battle_start, story_battle_verify, summon_free_draw, yice_ranking_load

### 未映射下行类型清单

（无）

