"""动作 → 协议回执期望表（T9，离线定义；供影子对账/后续证据主路径复用）。

设计目标（对齐 Dustweave 的 Evidence/Manifest 思路，但纯只读）：
  - 每个可验证动作登记：期望的下行响应类型、成功判定规则、可回读字段；
  - 响应使用 core.protocol_state.extract_evidence 归一后的语义，枚举成功判定依赖
    schema 里的枚举成员名（如 Success），不靠猜 0；
  - 尚未用真实帧验证的动作/响应在 spec 里标 verified=False，只做记录与对账，
    不用于直接修改执行路径（守住「准确率不低于现状」的底线）。

当前清单覆盖：任务奖励（单领/全领/加载）、信件（读取/领取/删除）、派遣（加载/
开始/完成/加速/取消）、AP/BP 恢复、活动登录记录、竞技场 3v3 开局、救援战
（清单/战报/援助/发起/结算上报/求助范围）。真实帧验证过的动作见各条 verified=True；
救援战发起后报酬页未观察到 M2C_GetRaidReward，故 raid_reward 保持未验证。
"""
from __future__ import annotations

from typing import Any

from core.protocol_state import extract_evidence

# success 规则：
#   "extract.success"  —— extract_evidence 给出了 success 布尔（result_name == "Success"）
#   None               —— 该回执没有明确成功枚举（只做存在性/回读对账，不判成功）
ACTION_MANIFEST: dict[str, dict[str, Any]] = {
    "quest_load": {
        "label": "加载任务列表",
        "responses": ("M2C_LoadQuest", "M2C_UpdateQuest"),
        "success_rule": None,
        "readback": ("quests",),
        "verified": False,
    },
    "quest_claim_one": {
        "label": "领取单个任务奖励",
        "responses": ("M2C_GetQuestReward",),
        "success_rule": "extract.success",
        "readback": ("quest_xid", "quests", "money", "point", "ap", "bp", "new_hero_count", "new_item_count"),
        "verified": False,
    },
    "quest_claim_all": {
        "label": "一键领取全部任务奖励（含 PASS 批量领取）",
        "responses": ("M2C_GetAllQuestReward",),
        "success_rule": "extract.success",
        "readback": ("count", "has_ap_skip", "has_bp_skip", "quests", "money", "point", "ap", "bp",
                     "new_hero_count", "new_item_count", "bp_value_before", "bp_value_after"),
        "verified": True,   # 12-27 08:18 实跑 Result=Success(1) ×2，任务批 33/22 条、AP+100
    },
    "pass_claim": {
        "label": "领取 PASS 奖励",
        "responses": ("M2C_ReceiveBattlePassReward", "M2C_GetAllQuestReward"),
        "success_rule": "extract.success",
        "readback": ("result_name", "reward_count", "count", "money", "point", "ap", "bp",
                     "new_item_count", "new_hero_count", "bp_value_before", "bp_value_after"),
        "verified": True,   # 12-27 08:18 实跑 C2M_GetAllQuestReward → M2C_GetAllQuestReward Success
    },
    "login_enter": {
        "label": "标题页 GAME START / 登录进入",
        "responses": ("CharacterLogin", "M2C_CheckEvent", "M2C_UpdateActivity"),
        "success_rule": None,
        "readback": ("login_count", "total_login_count", "first_login_today",
                     "server_time", "activity_count"),
        "verified": True,   # 12-27 实跑登录帧 CharacterLogin/M2C_CheckEvent/M2C_UpdateActivity
    },
    "guild_contribute_pray": {
        "label": "同盟快速捐赠/祈祷（C2M_GuildContributeAndPray）",
        "responses": ("M2C_GuildContributeAndPray",),
        "success_rule": "extract.success",
        "readback": ("result_name", "contribute", "guild_level", "guild_level_up",
                     "money", "point", "ap", "bp", "new_item_count", "new_hero_count"),
        "verified": True,   # 12-27 07:59 实跑 M2C_GuildContributeAndPray=Success
    },
    "market_free_gift": {
        "label": "市场免费礼物（C2M_BuyFreeIap）",
        "responses": ("M2C_BuyFreeIap", "M2C_UpdateIap"),
        "success_rule": "extract.success",
        "readback": ("result_name", "product_id", "order_id", "money", "ap",
                     "mall_point", "free_point", "new_item_count", "new_hero_count"),
        "verified": True,   # 12-27 07:59 实跑 C2M_BuyFreeIap → M2C_BuyFreeIap + M2C_UpdateIap
    },
    "summon_free_draw": {
        "label": "免费召唤（C2M_DrawCard）",
        "responses": ("M2C_DrawCard", "M2C_UpdateDraw"),
        "success_rule": "extract.success",
        "readback": ("result_name", "hero_count", "item_count", "bonus_count",
                     "limited_iap_open", "count"),
        "verified": True,   # 12-27 07:59 实跑 C2M_DrawCard ×2 → M2C_UpdateDraw ×2（M2C_DrawCard 字段解码待修）
    },
    "arena3_coin": {
        "label": "竞技场 3v3 领取竞技币",
        "responses": ("M2C_GetBigPvpCoin",),
        "success_rule": "extract.success",
        "readback": ("result_name", "get_coin_num"),
        "verified": True,   # 12-27 08:01 实跑 Result=Success(3)
    },
    "arena3_battle": {
        "label": "竞技场 3v3 快速战斗（C2M_CreateBigPvpBattle）",
        "responses": ("M2C_CreateBigPvpBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "score_from", "score_to", "now_ranking"),
        "verified": True,   # 12-27 08:01 实跑 Result=Success(20) ×5
    },
    "arena1_coin": {
        "label": "竞技场 1v1 领取竞技币",
        "responses": ("M2C_GetPvpCoin",),
        "success_rule": "extract.success",
        "readback": ("result_name", "get_coin_num"),
        "verified": True,   # 12-27 08:02 实跑 Result=Success(3)
    },
    "arena1_battle": {
        "label": "竞技场 1v1 快速战斗（C2M_CreatePvpBattle）",
        "responses": ("M2C_CreatePvpBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "score_from", "score_to", "now_ranking"),
        "verified": True,   # 12-27 08:02 实跑 Result=Success(10) ×5
    },
    "arena_load": {
        "label": "竞技场列表/入口状态（LoadPvp/LoadBigPvp/PvpSwitch）",
        "responses": ("M2C_LoadPvp", "M2C_LoadBigPvp", "M2C_LoadPvpSwitch"),
        "success_rule": None,
        "readback": ("is_3v3", "is_open", "self_ranking", "target_count",
                     "report_count", "pvp_open", "big_pvp_open"),
        "verified": True,   # 12-27 08:01–08:02 实跑 M2C_LoadPvp/BigPvp/PvpSwitch
    },
    "monthly_activity_load": {
        "label": "商店月卡/月度活动状态（M2C_UpdateMonthlyActivity）",
        "responses": ("M2C_UpdateMonthlyActivity", "M2C_UpdateActivity"),
        "success_rule": None,
        "readback": ("count", "reward_count", "settings"),
        "verified": True,   # 12-27 07:59 实跑 M2C_UpdateMonthlyActivity
    },
    "yice_battle_start": {
        "label": "异策战开战（C2M_CreateActivityLimitBattle）",
        "responses": ("M2C_CreateActivityLimitBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "activity_id", "limit_boss_id", "party_number"),
        "verified": True,   # 12-27 08:03 实跑 Result=Success(6) ×2
    },
    "yice_battle_verify": {
        "label": "异策战结算上报（C2M_VerifyActivityLimitBattle）",
        "responses": ("M2C_VerifyActivityLimitBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "battle_id", "end_play"),
        "verified": True,   # 12-27 08:03 实跑 Result=Success(0) ×2
    },
    "yice_skip": {
        "label": "异策战 SKIP（C2M_SkipActivityLimitBattle）",
        "responses": ("M2C_SkipActivityLimitBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "activity_id", "limit_boss_id", "boss_dmg",
                     "new_total_dmg", "new_total_point"),
        "verified": True,   # 12-27 08:03 实跑 Result=Success(1) ×4
    },
    "yice_ranking_load": {
        "label": "异策战排行榜刷新（C2M_LoadActivityLimitRanking）",
        "responses": ("M2C_LoadActivityLimitRanking",),
        "success_rule": None,
        "readback": ("self_ranking", "self_total_point", "self_total_dmg"),
        "verified": True,   # 12-27 08:03 实跑 ×10
    },
    "maze_area_select": {
        "label": "迷宫选门进入（C2M_SkyTowerAreaSelect）",
        "responses": ("M2C_SkyTowerAreaSelect",),
        "success_rule": "extract.success",
        "readback": ("result_name",),
        "verified": True,   # 12-27 08:12 实跑 Result=Success(6)
    },
    "maze_reward_select": {
        "label": "迷宫加护三选一（C2M_SkyTowerRewardSelect）",
        "responses": ("M2C_SkyTowerRewardSelect",),
        "success_rule": "extract.success",   # 提取器把 Spell/Clone/TraderSuccess 都归一为 success=True
        "readback": ("result_name",),
        "verified": True,   # 12-27 08:12 实跑 CloneSuccess(9) 等
    },
    "maze_skip": {
        "label": "迷宫房间扫荡券（C2M_SkipSkyTowerBattle）",
        "responses": ("M2C_SkipSkyTowerBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "difficulty", "layer", "id", "stage_id",
                     "money", "new_item_count", "new_hero_count", "get_food"),
        "verified": True,   # 12-27 08:12 实跑 Result=Success(0) ×26
    },
    "maze_battle_start": {
        "label": "迷宫房间挑战开战（C2M_CreateSkyTowerBattle）",
        "responses": ("M2C_CreateSkyTowerBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "difficulty", "layer", "id", "stage_id", "party_number"),
        "verified": False,
    },
    "maze_battle_verify": {
        "label": "迷宫房间战斗结算（C2M_VerifySkyTowerBattle）",
        "responses": ("M2C_VerifySkyTowerBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "battle_id"),
        "verified": False,
    },
    "maze_state": {
        "label": "迷宫当前层状态（Load/UpdateSkyTower）",
        "responses": ("M2C_LoadSkyTower", "M2C_UpdateSkyTower", "M2C_UpdateSkyTowerHero"),
        "success_rule": None,
        "readback": ("difficulty", "layer", "stage_count", "spell_count", "reward_type",
                     "reward_val", "count", "deleted_count"),
        "verified": True,   # 12-27 08:12 实跑 M2C_UpdateSkyTower ×49
    },
    "mail_load": {
        "label": "打开信件列表",
        "responses": ("M2C_LoadMail",),
        "success_rule": None,
        "readback": ("count", "unread_count", "unclaimed_count", "deleted_count", "mails"),
        "verified": True,   # 12-26 多次实跑真实帧 M2C_LoadMail 解码为 mail_list（12-27 T25 升级）
    },
    "mail_claim": {
        "label": "领取信件/全部领取",
        "responses": ("M2C_RewardMail", "M2C_GetMailItem", "M2C_LoadMail"),
        # 2026-12-30 单封领取实帧：C2M_GetMailItem → M2C_RewardMail（Mails 里
        # 对应信件 IsGet=True）；M2C_GetMailItem.Result 的 None=0 才是成功。
        # 两者都能给 extract.success；M2C_LoadMail 无结果枚举只作兜底。
        "success_rule": "extract.success",
        "readback": ("result_name", "count", "unread_count", "unclaimed_count",
                     "deleted_count", "claimed_count", "new_item_count",
                     "money", "point", "ap", "bp"),
        "verified": True,   # 12-27 bulk / 12-30 single 实跑均命中 M2C_RewardMail
    },
    "mail_delete": {
        "label": "删除信件",
        "responses": ("M2C_DeleteMail", "M2C_LoadMail"),
        "success_rule": None,
        "readback": ("count",),
        "verified": False,
    },
    "expedition_load": {
        "label": "打开派遣列表",
        "responses": ("M2C_LoadExplore", "M2C_UpdateExplore",
                      "M2C_LoadExpedition", "M2C_UpdateExpedition"),
        "success_rule": None,
        "readback": ("count", "arrive_count", "active_count", "next_finished_count"),
        "verified": False,   # 12-27 实跑解出 M2C_UpdateExplore（网页版 Explore 系），Arrive 语义待下轮复核
    },
    "expedition_start": {
        "label": "开始派遣/同队伍再派遣",
        "responses": ("M2C_StartNextExplore", "M2C_StartExplore", "M2C_StartExpedition"),
        "success_rule": "extract.success",
        "readback": ("result_name", "start_setting_id", "next_setting_id", "hero_count"),
        "verified": True,    # 12-27 07:53 实跑 M2C_StartNextExplore Result=Success(0) ×3
    },
    "expedition_finish": {
        "label": "派遣完成/领取",
        "responses": ("M2C_FinishAllExplore", "M2C_FinishExplore", "M2C_FinishExpedition"),
        "success_rule": "extract.success",
        "readback": ("result_name", "monster_id", "order", "money", "point", "ap", "bp",
                     "new_item_count", "new_hero_count", "finish_log_count"),
        "verified": True,    # 12-27 07:53 实跑 M2C_FinishAllExplore Result=Success(0)
    },
    "expedition_speed": {
        "label": "派遣加速",
        "responses": ("M2C_SpeedExpedition", "M2C_UpdateExpedition"),
        "success_rule": "extract.success",
        "readback": ("monster_id", "order", "money", "point", "ap", "bp"),
        "verified": False,
    },
    "expedition_cancel": {
        "label": "取消派遣",
        "responses": ("M2C_CancelExpedition", "M2C_UpdateExpedition"),
        "success_rule": "extract.success",
        "readback": ("result_name",),
        "verified": False,
    },
    "ap_recover": {
        "label": "恢复 AP（自然/道具，不含购买）",
        "responses": ("M2C_ApRecovery", "M2C_FreeApRecovery", "CharacterAp"),
        "success_rule": "extract.success",
        "readback": ("recovery_num", "ap"),
        "verified": False,
    },
    "bp_recover": {
        "label": "恢复 BP（自然/道具，不含购买）",
        "responses": ("M2C_BpRecovery", "CharacterBp"),
        "success_rule": "extract.success",
        "readback": ("recovery_num", "bp"),
        "verified": False,
    },
    "activity_daily_ap": {
        "label": "领取活动每日 AP/BP",
        "responses": ("M2C_GetActivityDailyAp",),
        "success_rule": "extract.success",
        "readback": ("get_ap", "get_bp"),
        "verified": False,
    },
    "activity_login_load": {
        "label": "查看活动登录奖励（GET 盖章）",
        "responses": ("M2C_LoadActivityLogin", "M2C_UpdateActivityLogin"),
        "success_rule": None,
        "readback": ("login_count", "gift_count", "logins", "gifts"),
        "verified": False,
    },
    "pvp_battle_start": {
        "label": "竞技场 1v1 开局",
        "responses": ("M2C_CreatePvpBattle",),
        "success_rule": "extract.success",
        "readback": ("score_from", "score_to", "now_ranking"),
        "verified": True,   # 12-27 08:02 实跑 M2C_CreatePvpBattle Result=Success(10) ×5
    },
    "paladin_gift": {
        "label": "圣骑士羁绊送礼（C2M_GiftHeroFeel / C2M_AutoGiftHero）",
        "responses": ("M2C_GiftHeroFeel", "M2C_AutoGiftHero"),
        "success_rule": "extract.success",
        "readback": ("source", "result_name", "old_gp", "gp", "hero_id",
                     "item_setting_id", "item_num"),
        "verified": True,   # 12-26 18:10 实跑 M2C_GiftHeroFeel=Success，羁绊 11097→11098
    },
    "stamina_claim": {
        "label": "体力领取（特典 AP 一并领取）",
        "responses": ("M2C_GetActivityDailyAp", "M2C_FreeApRecovery", "M2C_ApRecovery"),
        "success_rule": "extract.success",
        "readback": ("result_name", "get_ap", "get_bp", "recovery_num"),
        "verified": False,
    },
    "story_sweep": {
        "label": "主线/遗迹扫荡（C2M_SkipStageBattle）",
        "responses": ("M2C_SkipStageBattle",),
        "success_rule": None,   # 无 Result 枚举；收到回执看 times/奖励
        "readback": ("times", "stage_site_id", "new_item_count", "new_hero_count",
                     "money", "point", "ap", "bp", "player_exp", "total_point"),
        "verified": True,   # 12-26 18:11 实跑 M2C_SkipStageBattle times=1 回读成功
    },
    "story_battle_start": {
        "label": "主线挑战开战（C2M_CreateStageBattle）",
        "responses": ("M2C_CreateStageBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "copy_party_result", "stage_site_id", "party_number"),
        "verified": False,
    },
    "story_battle_verify": {
        "label": "主线战斗结算（C2M_VerifyStageBattle）",
        "responses": ("M2C_VerifyStageBattle",),
        "success_rule": "extract.success",
        "readback": ("result_name", "battle_id", "player_win", "first_pass",
                     "new_item_count", "money", "point", "ap", "bp"),
        "verified": False,
    },
    "raid_list": {
        "label": "打开救援清单/刷新",
        "responses": ("M2C_GetRaidList",),
        "success_rule": None,
        "readback": ("count", "raids"),
        "verified": True,
    },
    "raid_report_list": {
        "label": "查看救援战斗结果",
        "responses": ("M2C_GetRaidReportList",),
        "success_rule": None,
        "readback": ("count", "raids", "not_get_reward_count"),
        "verified": True,
    },
    "raid_join": {
        "label": "援助别人的救援战（参加）",
        "responses": ("M2C_JoinRaid",),
        "success_rule": "extract.success",
        "readback": ("result_name", "raid", "self_init_dmg", "other_init_dmg"),
        "verified": True,
    },
    "raid_start": {
        "label": "发起自己的救援战",
        "responses": ("M2C_CreateRaid",),
        "success_rule": "extract.success",
        "readback": ("result_name", "raid", "self_init_dmg", "other_init_dmg", "arrive_id"),
        "verified": True,
    },
    "raid_update": {
        "label": "救援战挑战结算上报",
        "responses": ("M2C_UpdateRaid",),
        "success_rule": "extract.success",
        "readback": ("result_name", "battle_id", "battle_end", "raid"),
        "verified": True,
    },
    "raid_help_set": {
        "label": "修改救援战求助范围",
        "responses": ("M2C_UpdateRaidHelp", "M2C_UpdateRaid"),
        "success_rule": None,
        "readback": ("friend_help", "guild_help", "world_help"),
        "verified": True,
    },
    # 12-26 GUI 实跑（援助 + 自建各一次）实录：报酬不走 M2C_GetRaidReward，而是
    # C2M_RaidEnd 后下行 M2C_RaidEnd.endPlay（RaidBattleEndPlay：贡献/奖励数/排名/
    # ReturnBp/FirstPass/state/battlePlayTime），随后客户端本地展示报酬页并在
    # 「解放→关闭」时只发 C2M_SendUpdate，无独立领奖回执。以 M2C_RaidEnd 为主证据。
    "raid_reward": {
        "label": "救援战结算奖励（M2C_RaidEnd.endPlay）",
        "responses": ("M2C_RaidEnd", "M2C_GetRaidReward"),
        "success_rule": None,       # RaidEnd 无 Result 枚举，帧到达即结算完成
        "readback": ("source", "battle_id", "contribution", "reward_count", "ranking",
                     "return_bp", "not_reach_min_dmg", "first_pass", "state_name",
                     "battle_play_time"),
        "verified": True,
    },
    "raid_contribution": {
        "label": "救援战贡献更新（M2C_UpdateRaidContribution）",
        "responses": ("M2C_UpdateRaidContribution",),
        "success_rule": None,
        "readback": ("count", "datas"),
        "verified": True,
    },
    "item_update": {
        "label": "道具数量更新（M2C_UpdateItem）",
        "responses": ("M2C_UpdateItem",),
        "success_rule": None,
        "readback": ("count", "items"),
        "verified": True,
    },
}


def manifest() -> dict[str, dict[str, Any]]:
    return ACTION_MANIFEST


def expectation_for(action: str) -> dict[str, Any] | None:
    return ACTION_MANIFEST.get(str(action or ""))


def _readback_values(ev: dict[str, Any], paths: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in paths:
        top, _, rest = p.partition(".")
        cur: Any = ev
        for part in p.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = _MISSING
                break
        if cur is not _MISSING:
            out[p] = cur
    return out


_MISSING = object()


def match_response(action: str, msg: dict[str, Any]) -> dict[str, Any]:
    """把一条解码消息与动作期望对账。

    返回 {matched, success, expected, type, evidence, readback, reason}：
      matched  —— 消息类型是否在期望响应列表内（无论成败枚举）；
      success  —— True/False（有明确 Success 枚举时），None 表示只确认“收到回执”；
      type     —— 实际消息类型；
      evidence —— extract_evidence 的语义结果；
      readback —— 按 readback 路径取到的可用回读字段。
    """
    spec = expectation_for(action)
    if spec is None:
        return {"matched": False, "success": None, "expected": (), "type": msg.get("type") if isinstance(msg, dict) else None,
                "evidence": None, "readback": {}, "reason": "unknown_action"}
    mtype = msg.get("type") if isinstance(msg, dict) else None
    expected = tuple(spec.get("responses") or ())
    ev = extract_evidence(msg) if isinstance(msg, dict) else None
    if mtype not in expected:
        return {"matched": False, "success": None, "expected": expected, "type": mtype,
                "evidence": ev, "readback": {}, "reason": "unexpected_type"}
    rule = spec.get("success_rule")
    success: bool | None = None
    reason = "ok"
    if rule == "extract.success":
        if ev is not None and isinstance(ev.get("success"), bool):
            success = ev["success"]
        else:
            # 该响应类型没有结果枚举（例如伴随的 Update 推送/状态帧），只确认收到
            success = None
            reason = "no_result_enum"
    readback = _readback_values(ev or {}, tuple(spec.get("readback") or ()))
    return {"matched": True, "success": success, "expected": expected, "type": mtype,
            "evidence": ev, "readback": readback, "reason": reason}


def wait_expectation(stream, action: str, timeout: float = 15.0, *,
                     since_seq: int | None = None) -> dict[str, Any]:
    """在 ProtocolStream 上等某动作的期望响应；返回 match_response 结果（附加 rec）。

    只读等待，不向游戏发送任何东西；超时返回 matched=False, reason="timeout"。
    """
    spec = expectation_for(action)
    if spec is None:
        return {"matched": False, "success": None, "expected": (), "type": None,
                "evidence": None, "readback": {}, "reason": "unknown_action"}
    expected = tuple(spec.get("responses") or ())
    rec = stream.wait_for(expected, timeout=timeout, direction="down", since_seq=since_seq)
    if rec is None:
        return {"matched": False, "success": None, "expected": expected, "type": None,
                "evidence": None, "readback": {}, "reason": "timeout"}
    rec_for_match = {
        "type": rec.get("type"), "full": rec.get("full"),
        "value": rec.get("value") or {},
    }
    res = match_response(action, rec_for_match)
    res["rec"] = rec
    return res
