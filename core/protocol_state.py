"""协议消息语义提取与只读状态聚合（影子模式 / 证据驱动 的基础层）。

输入是 core.protocol_codec 解码出的消息 dict（{"type","full","code","value"}），
本模块只做纯函数式的字段归一化与最新状态汇总，不触碰游戏、不发协议、不改执行路径。
后续 T8/T9/T10 的影子对账、动作期望响应、数量回读都以此为准。

覆盖范围（2026-12-26 第二轮扩充，纯离线基于 web schema 编写）：
  - 已有实帧验证：CharacterAp / CharacterBp / AccountResource / CharacterResource /
    M2C_UpdateQuest / M2C_Response；
  - 任务/奖励：M2C_LoadQuest、M2C_GetQuestReward、M2C_GetAllQuestReward；
  - 信件：M2C_LoadMail、M2C_GetMailItem、M2C_DeleteMail；
  - 派遣：M2C_Load/Update/Start/Finish/Speed/CancelExpedition；
  - 活动登录：M2C_Load/UpdateActivityLogin；
  - 恢复/日常 AP：M2C_ApRecovery / M2C_BpRecovery / M2C_FreeApRecovery /
    M2C_GetActivityDailyAp；竞技场开局 M2C_CreatePvpBattle；
  - 通用回执：其它 M2C_* 只要带枚举字段 Result/result，就提取 result_name/success
    （枚举成员名来自 schema values，Success 判定不再靠猜 0）。
注意：以上除前 6 类外尚未用真实下行帧验证（等 T5 现场采到对应帧再对账字段名/语义）；
解码器对 token 严格校验，字段结构不符会抛错降级，不会静默误判。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


def _iso(dt: Any) -> str:
    if isinstance(dt, dict):
        return str(dt.get("iso") or "")
    return ""


def _enum_val(v: Any) -> Any:
    if isinstance(v, dict) and "value" in v:
        return v["value"]
    return v


def _enum_name(v: Any) -> str | None:
    if isinstance(v, dict) and "value" in v:
        ename = v.get("_enum")
        if not ename:
            return None
        try:
            from core.protocol_codec import default_decoder
            return default_decoder().types.enum_name(str(ename), v["value"])
        except Exception:  # noqa: BLE001
            return None
    return None


def _result_fields(v: dict[str, Any], key: str = "") -> dict[str, Any]:
    """提取 Result/result 枚举的数值、成员名与 Success 判定。"""
    raw = None
    if key:
        raw = v.get(key)
    else:
        for k in ("Result", "result", "ResultType", "resultType"):
            if k in v:
                raw = v.get(k)
                key = k
                break
    if not isinstance(raw, dict) or "value" not in raw:
        return {}
    val = raw.get("value")
    name = _enum_name(raw)
    out: dict[str, Any] = {
        "result_field": key,
        "result": val,
        "result_name": name,
    }
    if name is not None:
        out["success"] = name == "Success"
    return out


def _quest_list(datas: Any) -> list[dict[str, Any]]:
    quests = []
    for q in datas or []:
        if not isinstance(q, dict):
            continue
        quests.append({
            "character_id": q.get("CharacterId"),
            "setting_id": q.get("SettingId"),
            "status": _enum_val(q.get("Status")),
            "status_name": _enum_name(q.get("Status")),
            "fin1": int(q.get("FinCount1", 0) or 0),
            "fin2": int(q.get("FinCount2", 0) or 0),
            "fin3": int(q.get("FinCount3", 0) or 0),
            "fin4": int(q.get("FinCount4", 0) or 0),
            "accept_time": _iso(q.get("AcceptTime")),
            "finish_time": _iso(q.get("FinishTime")),
        })
    return quests


def _reward_summary(v: dict[str, Any], hero_key: str = "getHeros",
                    item_key: str = "getItems") -> dict[str, Any]:
    out: dict[str, Any] = {}
    heroes = v.get(hero_key)
    items = v.get(item_key)
    out["new_hero_count"] = len(heroes) if isinstance(heroes, list) else 0
    out["new_item_count"] = len(items) if isinstance(items, list) else 0
    scalar = {
        "money": ("getMoney", "getMoney"),
        "point": ("getPoint", "getPoint"),
        "ap": ("getAP", "getAp"),
        "bp": ("getBP", "getBp"),
        "player_exp": ("getPlayerExp", "getPlayerExp"),
    }
    for out_k, keys in scalar.items():
        for k in keys:
            if k in v:
                out[out_k] = int(v.get(k) or 0)
                break
    if "limitedIapOpen" in v:
        out["limited_iap_open"] = str(v.get("limitedIapOpen") or "")
    return out


def _raid_summary(r: Any) -> dict[str, Any] | None:
    if not isinstance(r, dict):
        return None
    dmgs = r.get("Dmgs")
    main_hero = r.get("MainHero") if isinstance(r.get("MainHero"), dict) else {}
    return {
        "id": r.get("Id"),
        "character_id": r.get("CharacterId"),
        "character_name": r.get("CharacterName"),
        "setting_id": r.get("SettingId"),
        "hp": int(r.get("Hp", 0) or 0),
        "friend_help": bool(r.get("FriendHelp", False)),
        "guild_help": bool(r.get("GuildHelp", False)),
        "world_help": bool(r.get("WorldHelp", False)),
        "help_num": int(r.get("HelpNum", 0) or 0),
        "max_help_num": int(r.get("MaxHelpNum", 0) or 0),
        "start_time": _iso(r.get("StartTime")),
        "end_time": _iso(r.get("EndTime")),
        "kill_time": _iso(r.get("KillTime")),
        "dmg_count": len(dmgs) if isinstance(dmgs, list) else 0,
        "main_hero_id": main_hero.get("Id"),
    }


def _raid_list(datas: Any) -> list[dict[str, Any]]:
    out = []
    for r in datas or []:
        s = _raid_summary(r)
        if s is not None:
            out.append(s)
    return out


def extract_evidence(msg: dict[str, Any]) -> dict[str, Any] | None:
    """把一条已解码消息提炼成稳定语义结构；不关心的消息返回 None。

    注意：字段名来自 web 版协议 schema，仅用于只读判断。
    """
    if not isinstance(msg, dict):
        return None
    mtype = msg.get("type") or ""
    v = msg.get("value") or {}
    if not isinstance(v, dict):
        return None

    if mtype == "CharacterAp":
        return {
            "kind": "ap",
            "ap": int(v.get("Ap", 0)),
            "last_ap": _iso(v.get("LastAp")),
            "full_ap": _iso(v.get("FullAp")),
            "full_ap_hint": _iso(v.get("FullApHint")),
        }
    if mtype == "CharacterBp":
        return {
            "kind": "bp",
            "bp": int(v.get("Bp", 0)),
            "last_bp": _iso(v.get("LastBp")),
            "full_bp": _iso(v.get("FullBp")),
            "full_bp_hint": _iso(v.get("FullBpHint")),
        }
    if mtype == "AccountResource":
        iaps = {}
        for item in v.get("LimitedIaps") or []:
            if not isinstance(item, dict):
                continue
            pid = item.get("ProductId")
            if not pid:
                continue
            iaps[pid] = {
                "cast_num": int(item.get("CastNum", 0)),
                "open": bool(item.get("Open", False)),
                "accept_time": _iso(item.get("AcceptTime")),
                "open_time": _iso(item.get("OpenTime")),
            }
        return {
            "kind": "account_resource",
            "free_point": int(v.get("FreePoint", 0)),
            "used_free_point": int(v.get("UsedFreePoint", 0)),
            "limited_iaps": iaps,
        }
    if mtype == "CharacterResource":
        return {
            "kind": "character_resource",
            "lv": int(v.get("Lv", 0)),
            "exp": int(v.get("Exp", 0)),
            "money": int(v.get("Money", 0)),
            "battle_power": int(v.get("BattlePower", 0)),
            "flag": _enum_val(v.get("Flag")),
            "battle_pass_value": int(v.get("BattlePassValue", 0)),
            "continue_t_step": int(v.get("ContinueTStep", 0)),
            "main_hero_id": v.get("MainHeroId"),
            "guild_limit_time": _iso(v.get("GuildLimitTime")),
        }
    if mtype == "M2C_UpdateQuest":
        quests = _quest_list(v.get("Datas"))
        return {"kind": "quests", "count": len(quests), "quests": quests}
    if mtype == "M2C_LoadQuest":
        quests = _quest_list(v.get("QuestDatas"))
        return {"kind": "quests", "count": len(quests), "quests": quests}
    if mtype == "M2C_GetQuestReward":
        quests = _quest_list(v.get("UpdateQuests"))
        ev = {"kind": "quest_reward", "quest_xid": v.get("QuestXid"),
              "count": len(quests), "quests": quests}
        ev.update(_result_fields(v, "Result"))
        ev.update(_reward_summary(v))
        if "afterBattlePassValue" in v:
            ev["bp_value_before"] = int(v.get("beforeBattlePassValue") or 0)
            ev["bp_value_after"] = int(v.get("afterBattlePassValue") or 0)
        return ev
    if mtype == "M2C_GetAllQuestReward":
        quests = _quest_list(v.get("UpdateQuests"))
        ev = {"kind": "quest_rewards_all", "has_ap_skip": bool(v.get("hasApSkip", False)),
              "has_bp_skip": bool(v.get("hasBpSkip", False)),
              "count": len(quests), "quests": quests}
        ev.update(_result_fields(v, "Result"))
        ev.update(_reward_summary(v))
        if "afterBattlePassValue" in v:
            ev["bp_value_before"] = int(v.get("beforeBattlePassValue") or 0)
            ev["bp_value_after"] = int(v.get("afterBattlePassValue") or 0)
        if "FinishBingoQuests" in v:
            ev["finish_bingo_count"] = len(v.get("FinishBingoQuests") or [])
        return ev
    if mtype == "M2C_LoadMail":
        mails = []
        unread = unclaimed = deleted = 0
        for m in v.get("Mails") or []:
            if not isinstance(m, dict):
                continue
            gifts = m.get("GiftDatas")
            if m.get("IsRead") is False:
                unread += 1
            if m.get("IsGet") is False:
                unclaimed += 1
            if m.get("Delete") is True:
                deleted += 1
            mails.append({"gift_count": len(gifts) if isinstance(gifts, list) else 0})
        return {"kind": "mail_list", "count": len(mails), "mails": mails,
                "unread_count": unread, "unclaimed_count": unclaimed,
                "deleted_count": deleted}
    if mtype == "M2C_DeleteMail":
        mails = v.get("Mails") or []
        return {"kind": "mail_delete", "count": len(mails) if isinstance(mails, list) else 0}
    if mtype == "M2C_GetMailItem":
        ev = {"kind": "mail_claim"}
        ev.update(_result_fields(v, "result"))
        # M2C_GetMailItem.Result 枚举没有 Success：None=0 表示无错误（成功），
        # NoMail/ExpireDate/... 才是失败；不能按通用 name=="Success" 判。
        rn = ev.get("result_name")
        if rn in ("None", "Success"):
            ev["success"] = True
        elif rn:
            ev["success"] = False
        return ev
    if mtype == "M2C_RewardMail":
        # 2026-12-27 实跑：点信件「全部领取」后实际下行 M2C_RewardMail（不是
        # M2C_GetMailItem），带更新后的 Mails 与奖励汇总。
        # 2026-12-30 单封领取实测：C2M_GetMailItem → M2C_RewardMail，Mails 是
        # 本次更新的信件（IsGet=True）。用 claimed_count>0 作为明确的领取成功回执。
        mails = v.get("Mails") if isinstance(v.get("Mails"), list) else []
        unread = unclaimed = deleted = claimed = 0
        for m in mails:
            if not isinstance(m, dict):
                continue
            if m.get("IsRead") is False:
                unread += 1
            if m.get("IsGet") is False:
                unclaimed += 1
            elif m.get("IsGet") is True:
                claimed += 1
            if m.get("Delete") is True:
                deleted += 1
        ev = {"kind": "mail_reward", "count": len(mails),
              "unread_count": unread, "unclaimed_count": unclaimed,
              "deleted_count": deleted, "claimed_count": claimed}
        if claimed > 0:
            ev["success"] = True
        ev.update(_reward_summary(v))
        return ev
    if mtype in ("M2C_LoadExpedition", "M2C_UpdateExpedition"):
        arrive = []
        for a in v.get("ArriveDatas") or []:
            if not isinstance(a, dict):
                continue
            arrive.append({
                "character_id": a.get("CharacterId"),
                "setting_id": a.get("SettingId"),
                "total_point": int(a.get("TotalPoint", 0) or 0),
                "strength_point": int(a.get("StrengthPoint", 0) or 0),
                "clear_monster_count": len(a.get("ClearMonsters") or []),
            })
        active = []
        for d in v.get("Datas") or []:
            if not isinstance(d, dict):
                continue
            active.append({
                "hero_count": len(d.get("HeroDatas") or []),
            })
        recs = v.get("RecordDatas") or []
        return {
            "kind": "expedition_list",
            "arrive_count": len(arrive),
            "active_count": len(active),
            "record_count": len(recs) if isinstance(recs, list) else 0,
            "arrives": arrive,
            "actives": active,
        }
    if mtype == "M2C_StartExpedition":
        ev = {"kind": "expedition_start"}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype in ("M2C_FinishExpedition", "M2C_SpeedExpedition"):
        ev = {
            "kind": "expedition_finish" if mtype == "M2C_FinishExpedition" else "expedition_speed",
            "monster_id": v.get("MonsterId"),
            "order": v.get("Order"),
        }
        ev.update(_result_fields(v, "Result"))
        ev.update(_reward_summary(v))
        return ev
    if mtype == "M2C_CancelExpedition":
        ev = {"kind": "expedition_cancel"}
        ev.update(_result_fields(v, "Result"))
        return ev
    # ---- 2026-12-27 实跑：网页版“派遣”= Explore 系消息（旧 Expedition 兼容保留） ----
    if mtype in ("M2C_LoadExplore", "M2C_UpdateExplore"):
        datas = v.get("Datas")
        items = []
        arrived = active = next_finished = 0
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            deleted = bool(d.get("deleted", False))
            ft = _iso(d.get("FinishTime"))
            nft = _iso(d.get("NextFinishTime"))
            finished = bool(ft and not ft.startswith("0001-01-01"))
            next_done = bool(nft and not nft.startswith("0001-01-01"))
            if not deleted:
                if finished:
                    arrived += 1
                else:
                    active += 1
                if next_done:
                    next_finished += 1
            items.append({
                "setting_id": d.get("SettingId"),
                "character_id": d.get("CharacterId"),
                "hero_count": len(d.get("HeroDatas") or []),
                "finish_time": ft,
                "next_setting_id": d.get("NextSettingId"),
                "next_finish_time": nft,
                "deleted": deleted,
            })
        return {"kind": "explore_list", "count": len(items),
                "arrive_count": arrived, "active_count": active,
                "next_finished_count": next_finished,
                "explores": items[:100], "truncated": max(0, len(items) - 100)}
    if mtype == "M2C_UpdateExploreHeroRecord":
        datas = v.get("Datas")
        recs = []
        deleted = 0
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            is_del = bool(d.get("deleted", False))
            if is_del:
                deleted += 1
            recs.append({"setting_id": d.get("SettingId"),
                         "character_id": d.get("CharacterId"),
                         "deleted": is_del})
        return {"kind": "explore_hero_record", "count": len(recs),
                "deleted_count": deleted, "records": recs[:100],
                "truncated": max(0, len(recs) - 100)}
    if mtype in ("M2C_FinishAllExplore", "M2C_FinishExplore"):
        ev = {"kind": "expedition_finish"}
        ev.update(_result_fields(v, "Result"))
        ev.update(_reward_summary(v))
        if "finishExploreLog" in v:
            ev["finish_log_count"] = len(v.get("finishExploreLog") or [])
        return ev
    if mtype in ("M2C_StartNextExplore", "M2C_StartExplore"):
        ev = {"kind": "expedition_start"}
        ev.update(_result_fields(v, "Result"))
        se = v.get("startExplore") or v.get("StartExplore")
        if isinstance(se, dict):
            ev["start_setting_id"] = se.get("SettingId")
            ev["next_setting_id"] = se.get("NextSettingId")
            ev["hero_count"] = len(se.get("HeroDatas") or [])
        ev.update(_reward_summary(v))
        return ev
    if mtype in ("M2C_LoadActivityLogin", "M2C_UpdateActivityLogin"):
        logs = []
        for x in v.get("LoginLogs") or []:
            if not isinstance(x, dict):
                continue
            logs.append({
                "id": x.get("Id"),
                "character_id": x.get("CharacterId"),
                "login_days": int(x.get("LoginDays", 0) or 0),
                "check_date": _iso(x.get("CheckDate")),
            })
        gifts = []
        for x in v.get("LoginGiftLogs") or []:
            if not isinstance(x, dict):
                continue
            gifts.append({
                "id": x.get("Id"),
                "day": int(x.get("Day", 0) or 0),
                "character_id": x.get("CharacterId"),
                "create_time": _iso(x.get("CreateTime")),
                "delete": bool(x.get("Delete", False)),
            })
        ev = {"kind": "activity_login", "login_count": len(logs), "gift_count": len(gifts),
              "logins": logs, "gifts": gifts}
        if mtype == "M2C_UpdateActivityLogin":
            ev["remove_login_count"] = len(v.get("removeLogins") or [])
            ev["remove_gift_count"] = len(v.get("removeLoginGiftIds") or [])
            ev["remove_gift_day_count"] = len(v.get("removeLoginGiftDays") or [])
        return ev
    if mtype == "M2C_ApRecovery":
        ev = {"kind": "ap_recovery", "recovery_num": int(v.get("recoveryNum", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_BpRecovery":
        ev = {"kind": "bp_recovery", "recovery_num": int(v.get("recoveryNum", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_FreeApRecovery":
        ev = {"kind": "free_ap_recovery", "recovery_num": int(v.get("recoveryNum", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_GetActivityDailyAp":
        ev = {"kind": "activity_daily_ap",
              "get_ap": int(v.get("getAP", 0) or 0),
              "get_bp": int(v.get("getBP", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype in ("M2C_GiftHeroFeel", "M2C_AutoGiftHero"):
        hero = v.get("HeroData") if isinstance(v.get("HeroData"), dict) else {}
        gift = v.get("GiftItemNum") if isinstance(v.get("GiftItemNum"), dict) else {}
        ev = {"kind": "paladin_gift",
              "source": mtype,
              "old_gp": int(v.get("OldGp", 0) or 0),
              "hero_id": hero.get("Id"),
              "hero_setting_id": hero.get("SettingId"),
              "gp": int(hero.get("Gp", 0) or 0),
              "item_setting_id": gift.get("SettingId"),
              "item_num": int(gift.get("Num", 0) or 0)}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype in ("M2C_CreatePvpBattle", "M2C_CreateBigPvpBattle"):
        ev = {"kind": "pvp_battle_start" if mtype == "M2C_CreatePvpBattle" else "arena_battle_start",
              "score_from": int(v.get("scoreFrom", 0) or 0),
              "score_to": int(v.get("scoreTo", 0) or 0),
              "now_ranking": v.get("nowRanking")}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype in ("M2C_GetPvpCoin", "M2C_GetBigPvpCoin"):
        ev = {"kind": "arena_coin", "get_coin_num": int(v.get("getCoinNum", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype in ("M2C_GetRaidList", "M2C_GetRaidReportList"):
        raids = _raid_list(v.get("raids"))
        ev = {"kind": "raid_report_list" if mtype == "M2C_GetRaidReportList" else "raid_list",
              "count": len(raids), "raids": raids}
        if mtype == "M2C_GetRaidReportList":
            ev["not_get_reward"] = bool(v.get("NotGetReward", False))
            ev["result"] = bool(v.get("Result", False))
            ev["not_get_reward_count"] = int(v.get("NotGetRewardCount", 0) or 0)
        return ev
    if mtype == "M2C_CreateRaid":
        ev = {"kind": "raid_create",
              "raid": _raid_summary(v.get("raid")),
              "self_init_dmg": int(v.get("selfInitDmg", 0) or 0),
              "other_init_dmg": int(v.get("otherInitDmg", 0) or 0),
              "arrive_id": v.get("ArriveId"),
              "arrive_raid": bool(v.get("ArriveRaid", False)),
              "battle_start_time": _iso(v.get("BattleStartTime"))}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_JoinRaid":
        ev = {"kind": "raid_join",
              "raid": _raid_summary(v.get("raid")),
              "self_init_dmg": int(v.get("selfInitDmg", 0) or 0),
              "other_init_dmg": int(v.get("otherInitDmg", 0) or 0),
              "battle_start_time": _iso(v.get("BattleStartTime"))}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_UpdateRaid":
        ev = {"kind": "raid_update",
              "battle_id": v.get("battleId"),
              "battle_end": bool(v.get("battleEnd", False)),
              "raid": _raid_summary(v.get("raid"))}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_UpdateRaidHelp":
        return {"kind": "raid_help",
                "friend_help": bool(v.get("friendHelp", False)),
                "guild_help": bool(v.get("guildHelp", False)),
                "world_help": bool(v.get("worldHelp", False))}
    if mtype == "M2C_UpdateRaidContribution":
        datas = v.get("Datas")
        items = []
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            items.append({
                "character_id": d.get("CharacterId"),
                "setting_id": d.get("SettingId"),
                "contribution": int(d.get("Contribution", 0) or 0),
                "contribution_time": _iso(d.get("ContributionTime")),
                "pass_boss_ids": list(d.get("PassBossIds") or []),
                "serial_no": d.get("SerialNo"),
            })
        return {"kind": "raid_contribution", "count": len(items), "datas": items}
    if mtype == "M2C_RaidEnd":
        # 真实帧（12-26 援助/自建各一次）证明救援战报酬走 M2C_RaidEnd.endPlay
        # （RaidBattleEndPlay），而不是 M2C_GetRaidReward——后者从未出现。
        ep = v.get("endPlay") if isinstance(v.get("endPlay"), dict) else {}
        rewards = ep.get("RaidRewards")
        st = ep.get("state")
        ev = {"kind": "raid_reward",
              "source": "M2C_RaidEnd",
              "battle_id": v.get("battleId"),
              "contribution": int(ep.get("RaidContribution", 0) or 0),
              "reward_count": len(rewards) if isinstance(rewards, list) else 0,
              "ranking": ep.get("ranking"),
              "return_bp": bool(ep.get("ReturnBp", False)),
              "not_reach_min_dmg": bool(ep.get("NotReachMinDmg", False)),
              "first_pass": bool(ep.get("FirstPass", False)),
              "state": _enum_val(st),
              "state_name": _enum_name(st),
              "battle_play_time": ep.get("battlePlayTime")}
        return ev
    if mtype == "M2C_UpdateItem":
        datas = v.get("Datas")
        items = []
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            ends = d.get("EndDatas")
            items.append({
                "setting_id": d.get("SettingId"),
                "num": int(d.get("Num", 0) or 0),
                "deleted": bool(d.get("deleted", False)),
                "character_id": d.get("CharacterId"),
                "get_time": _iso(d.get("GetTime")),
                "end_count": len(ends) if isinstance(ends, list) else 0,
            })
        return {"kind": "item_update", "count": len(items), "items": items}
    if mtype == "M2C_GetRaidReward":
        rewards = v.get("RaidRewards")
        ev = {"kind": "raid_reward",
              "raid": _raid_summary(v.get("raid")),
              "contribution": int(v.get("RaidContribution", 0) or 0),
              "reward_count": len(rewards) if isinstance(rewards, list) else 0,
              "ranking": v.get("ranking"),
              "return_bp": bool(v.get("ReturnBp", False)),
              "not_reach_min_dmg": bool(v.get("NotReachMinDmg", False)),
              "first_pass": bool(v.get("FirstPass", False))}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_SkipStageBattle":
        heroes = v.get("getHeros")
        items = v.get("getItems")
        return {"kind": "story_sweep",
                "stage_site_id": v.get("stageSiteId"),
                "times": int(v.get("times", 0) or 0),
                "player_exp": int(v.get("playerExp", 0) or 0),
                "new_hero_count": len(heroes) if isinstance(heroes, list) else 0,
                "new_item_count": len(items) if isinstance(items, list) else 0,
                "money": int(v.get("getMoney", 0) or 0),
                "point": int(v.get("getPoint", 0) or 0),
                "ap": int(v.get("getAP", 0) or 0),
                "bp": int(v.get("getBP", 0) or 0),
                "add_total_point": int(v.get("addTotalPoint", 0) or 0),
                "total_point": int(v.get("totalPoint", 0) or 0)}
    if mtype == "M2C_CreateStageBattle":
        ev = {"kind": "story_battle_start",
              "copy_party_result": _enum_name(v.get("copyPartyResult")),
              "stage_site_id": v.get("stageSiteId"),
              "party_number": v.get("partyNumber")}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype == "M2C_VerifyStageBattle":
        ep = v.get("endPlay") if isinstance(v.get("endPlay"), dict) else {}
        heroes = ep.get("getHeros")
        items = ep.get("getItems")
        ev = {"kind": "story_battle_verify",
              "battle_id": v.get("battleId"),
              "player_win": bool(ep.get("playerWin", False)),
              "first_pass": bool(ep.get("firstPass", False)),
              "stage_site_id": ep.get("stageSiteId"),
              "player_exp": int(ep.get("playerExp", 0) or 0),
              "new_hero_count": len(heroes) if isinstance(heroes, list) else 0,
              "new_item_count": len(items) if isinstance(items, list) else 0,
              "money": int(ep.get("getMoney", 0) or 0),
              "point": int(ep.get("getPoint", 0) or 0),
              "ap": int(ep.get("getAP", 0) or 0),
              "bp": int(ep.get("getBP", 0) or 0),
              "battle_play_time": ep.get("battlePlayTime")}
        ev.update(_result_fields(v, "result"))
        return ev
    # ---- 2026-12-27 T25：实跑新暴露的下行类型（按 web schema 字段提取，脱敏不落名字） ----
    if mtype == "CharacterLogin":
        # 只保留登录计数/时间，不落角色 Name/Description/Birth 等个人信息。
        return {
            "kind": "character_login",
            "total_login_count": int(v.get("TotalLoginCount", 0) or 0),
            "not_continue_login_count": int(v.get("NotContinueLoginCount", 0) or 0),
            "login_time": _iso(v.get("LoginTime")),
            "create_role_time": _iso(v.get("CreateRoleTime")),
        }
    if mtype == "M2C_CheckEvent":
        signs = v.get("TodaySigns")
        gifts = v.get("TodayGifts")
        return {
            "kind": "check_event",
            "server_time": _iso(v.get("ServerTime")),
            "first_login_today": bool(v.get("FirstLoginToday", False)),
            "today_sign_count": len(signs) if isinstance(signs, list) else 0,
            "today_gift_count": len(gifts) if isinstance(gifts, list) else 0,
            "limited_iap_open": str(v.get("LimitedIapOpen") or ""),
            "login_dialog_id": int(v.get("LoginDialogId", 0) or 0),
        }
    if mtype == "M2C_UpdateActivity":
        acts = []
        for d in v.get("Datas") or []:
            if not isinstance(d, dict):
                continue
            acts.append({
                "setting_id": d.get("SettingId"),
                "total_point": int(d.get("TotalPoint", 0) or 0),
                "number": int(d.get("Number", 0) or 0),
                "flag_name": _enum_name(d.get("Flag")),
            })
        return {"kind": "activity_update", "count": len(acts), "activities": acts[:200],
                "truncated": max(0, len(acts) - 200)}
    if mtype == "M2C_UpdateHero":
        datas = v.get("Datas")
        heroes = []
        deleted = 0
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            if d.get("deleted") is True:
                deleted += 1
            heroes.append({
                "setting_id": d.get("SettingId"),
                "lv": int(d.get("Lv", 0) or 0),
                "grade": int(d.get("Grade", 0) or 0),
                "gp": int(d.get("Gp", 0) or 0),
                "deleted": bool(d.get("deleted", False)),
            })
        return {"kind": "hero_update", "count": len(heroes), "deleted_count": deleted,
                "heroes": heroes[:200], "truncated": max(0, len(heroes) - 200)}
    if mtype == "M2C_UpdateHeroIllustration":
        datas = v.get("Datas")
        items = []
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            items.append({
                "character_id": d.get("CharacterId"),
                "hero_group": d.get("HeroGroup"),
                "over": int(d.get("Over", 0) or 0),
                "gp": int(d.get("Gp", 0) or 0),
            })
        return {"kind": "hero_illustration_update", "count": len(items),
                "items": items[:200], "truncated": max(0, len(items) - 200)}
    if mtype == "M2C_UpdateStage":
        datas = v.get("Datas")
        stages = []
        passed = first_reward = 0
        for d in datas or []:
            if not isinstance(d, dict):
                continue
            is_pass = bool(d.get("Pass", False))
            is_first = bool(d.get("FirstReward", False))
            if is_pass:
                passed += 1
            if is_first:
                first_reward += 1
            stages.append({
                "setting_id": d.get("SettingId"),
                "pass": is_pass,
                "first_reward": is_first,
                "star1": bool(d.get("Star1", False)),
                "star2": bool(d.get("Star2", False)),
                "star3": bool(d.get("Star3", False)),
                "atk_cnt": int(d.get("AtkCnt", 0) or 0),
            })
        areas = v.get("AreaDatas")
        worlds = v.get("WorldDatas")
        return {
            "kind": "stage_update",
            "count": len(stages),
            "passed_count": passed,
            "first_reward_count": first_reward,
            "area_count": len(areas) if isinstance(areas, list) else 0,
            "world_count": len(worlds) if isinstance(worlds, list) else 0,
            "stages": stages[:200],
            "truncated": max(0, len(stages) - 200),
        }
    # ---- 2026-12-27 第三轮：剩余日常入口全量接入请求-响应 ----
    if mtype == "M2C_GuildContributeAndPray":
        ev = {"kind": "guild_contribute_pray",
              "contribute": int(v.get("Contribute", 0) or 0),
              "guild_level": int(v.get("GuildLevel", 0) or 0),
              "guild_level_up": bool(v.get("GuildLevelUp", False))}
        ev.update(_result_fields(v, "result"))
        ev.update(_reward_summary(v))
        return ev
    if mtype == "M2C_BuyFreeIap":
        rd = v.get("resultData") if isinstance(v.get("resultData"), dict) else {}
        ev = {"kind": "iap_free_buy",
              "product_id": rd.get("productId") or "",
              "order_id": rd.get("orderId") or ""}
        ev.update(_result_fields(rd, "result"))
        iap = rd.get("iapData") if isinstance(rd.get("iapData"), dict) else {}
        if iap:
            ev["new_item_count"] = len(iap.get("ItemNums") or [])
            ev["new_hero_count"] = len(iap.get("GetHeros") or [])
            for out_k, key in (("money", "Money"), ("ap", "Ap"),
                               ("mall_point", "MallPoint"), ("free_point", "FreePoint")):
                if key in iap:
                    ev[out_k] = int(iap.get(key) or 0)
            if iap.get("ProductId"):
                ev["product_id"] = str(iap["ProductId"])
        if rd.get("limitedIapOpen"):
            ev["limited_iap_open"] = str(rd["limitedIapOpen"])
        return ev
    if mtype == "M2C_UpdateIap":
        datas = v.get("Datas") or []
        ids = [d.get("ProductId") for d in datas
               if isinstance(d, dict) and d.get("ProductId")]
        return {"kind": "iap_update", "count": len(datas), "product_ids": ids[:50]}
    if mtype == "M2C_DrawCard":
        ev = {"kind": "summon_draw",
              "hero_count": len(v.get("drawHeroResults") or []),
              "item_count": len(v.get("drawItemResults") or []),
              "bonus_count": len(v.get("drawBonusDatas") or [])}
        ev.update(_result_fields(v, "ResultType"))
        if v.get("limitedIapOpen"):
            ev["limited_iap_open"] = str(v["limitedIapOpen"])
        return ev
    if mtype == "M2C_UpdateDraw":
        datas = v.get("Datas") or []
        return {"kind": "summon_update", "count": len(datas)}
    if mtype == "M2C_CreateActivityLimitBattle":
        ev = {"kind": "yice_battle_start",
              "activity_id": v.get("activityId"),
              "limit_boss_id": v.get("limitBossId"),
              "party_number": v.get("partyNumber"),
              "use_instead_item": bool(v.get("UseInsteadItem", False)),
              "copy_party_result": _enum_name(v.get("copyPartyResult"))}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype == "M2C_VerifyActivityLimitBattle":
        ev = {"kind": "yice_battle_verify", "battle_id": v.get("battleId")}
        ev.update(_result_fields(v, "result"))
        ep = v.get("endPlay")
        if isinstance(ep, dict):
            ev["end_play"] = {k: ep.get(k) for k in (
                "BossDmg", "TotalDmg", "TotalPoint", "IsWin", "Win") if k in ep}
        return ev
    if mtype == "M2C_SkipActivityLimitBattle":
        ev = {"kind": "yice_skip",
              "activity_id": v.get("activityId"),
              "limit_boss_id": v.get("limitBossId"),
              "boss_dmg": int(v.get("bossDmg", 0) or 0),
              "old_total_dmg": int(v.get("OldTotalDmg", 0) or 0),
              "new_total_dmg": int(v.get("NewTotalDmg", 0) or 0),
              "old_total_point": int(v.get("OldTotalPoint", 0) or 0),
              "new_total_point": int(v.get("NewTotalPoint", 0) or 0)}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_LoadActivityLimitRanking":
        sr = v.get("selfRanking") if isinstance(v.get("selfRanking"), dict) else {}
        return {"kind": "yice_ranking", "self_ranking": sr.get("Ranking"),
                "self_total_point": sr.get("TotalPoint"),
                "self_total_dmg": sr.get("TotalDmg")}
    if mtype == "M2C_SkipSkyTowerBattle":
        ev = {"kind": "maze_skip",
              "difficulty": _enum_name(v.get("difficulty")),
              "layer": v.get("layer"), "id": v.get("id"),
              "stage_id": v.get("stageId"),
              "get_food": bool(v.get("getFood", False))}
        ev.update(_result_fields(v, "result"))
        ev.update(_reward_summary(v))
        return ev
    if mtype == "M2C_CreateSkyTowerBattle":
        ev = {"kind": "maze_battle_start",
              "difficulty": _enum_name(v.get("difficulty")),
              "layer": v.get("layer"), "id": v.get("id"),
              "stage_id": v.get("stageId"),
              "party_number": v.get("partyNumber")}
        ev.update(_result_fields(v, "Result"))
        return ev
    if mtype == "M2C_VerifySkyTowerBattle":
        ev = {"kind": "maze_battle_verify", "battle_id": v.get("battleId")}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_SkyTowerAreaSelect":
        ev = {"kind": "maze_area_select"}
        ev.update(_result_fields(v, "result"))
        return ev
    if mtype == "M2C_SkyTowerRewardSelect":
        ev = {"kind": "maze_reward_select"}
        ev.update(_result_fields(v, "result"))
        # 加护三选一的成功不是单名 Success，而是按类型命名的 *Success
        if ev.get("result_name") in ("SpellSuccess", "CloneSuccess", "TraderSuccess"):
            ev["success"] = True
        return ev
    if mtype in ("M2C_LoadSkyTower", "M2C_UpdateSkyTower"):
        data = v.get("Data") if isinstance(v.get("Data"), dict) else {}
        stages = data.get("Stages") or []
        spells = data.get("Spells") or []
        return {"kind": "maze_state",
                "difficulty": _enum_name(data.get("Difficulty")),
                "layer": data.get("Layer"),
                "setting_id": data.get("SettingId"),
                "stage_count": len(stages), "spell_count": len(spells),
                "reward_type": _enum_name(data.get("RewardType")),
                "reward_val": data.get("RewardVal"),
                "orb_used": bool(data.get("OrbUsed", False)),
                "reset_time": _iso(data.get("ResetTime"))}
    if mtype == "M2C_UpdateSkyTowerHero":
        datas = v.get("Datas") or []
        deleted = sum(1 for d in datas if isinstance(d, dict) and d.get("deleted"))
        return {"kind": "maze_heroes", "count": len(datas), "deleted_count": deleted}
    if mtype == "M2C_ReceiveBattlePassReward":
        ev = {"kind": "pass_reward"}
        ev.update(_result_fields(v, "result"))
        ev.update(_reward_summary(v))
        ev["reward_count"] = len(v.get("Datas") or [])
        return ev
    if mtype in ("M2C_LoadPvp", "M2C_LoadBigPvp"):
        data = v.get("Data") if isinstance(v.get("Data"), dict) else {}
        return {"kind": "arena_load",
                "is_3v3": mtype == "M2C_LoadBigPvp",
                "is_open": bool(data.get("isOpen", False)),
                "self_ranking": data.get("selfRanking"),
                "target_count": len(data.get("targets") or []),
                "report_count": len(data.get("reports") or []),
                "time_stamp": _iso(data.get("timeStamp"))}
    if mtype == "M2C_LoadPvpSwitch":
        return {"kind": "arena_switch",
                "pvp_open": bool(v.get("pvpOpen", False)),
                "big_pvp_open": bool(v.get("bigPvpOpen", False)),
                "period_pvp_open": bool(v.get("periodPvpOpen", False)),
                "period_big_pvp_open": bool(v.get("periodBigPvpOpen", False))}
    if mtype == "M2C_UpdateMonthlyActivity":
        datas = v.get("Datas") or []
        rewards = v.get("RewardDatas") or []
        return {"kind": "monthly_activity",
                "count": len(datas), "reward_count": len(rewards),
                "settings": [d.get("SettingId") for d in datas
                             if isinstance(d, dict)][:50]}
    if mtype == "M2C_Response":
        return {"kind": "response", "request_id": v.get("request_id")}
    # 通用回执：其它 M2C_* 带 Result/result 枚举时至少给出结果名与 Success 判定
    if mtype.startswith("M2C_"):
        rf = _result_fields(v)
        if rf:
            return {"kind": "ack", "type": mtype, **rf}
    return None


class ProtocolState:
    """按消息类型累积最新只读状态；线程安全（供 WS 管道线程与执行器共享）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.ap: dict[str, Any] | None = None
        self.bp: dict[str, Any] | None = None
        self.account_resource: dict[str, Any] | None = None
        self.character_resource: dict[str, Any] | None = None
        self.mail: dict[str, Any] | None = None
        self.expeditions: dict[str, Any] | None = None
        self.activity_login: dict[str, Any] | None = None
        self.quests: dict[tuple[Any, Any], dict[str, Any]] = {}
        self.raids: dict[Any, dict[str, Any]] = {}
        self.latest: dict[str, dict[str, Any]] = {}
        self.acks: list[dict[str, Any]] = []
        self.last_response: dict[str, Any] | None = None
        self.seen: dict[str, int] = {}
        self.updated_at: float = 0.0

    def _merge_quests(self, quests: list[dict[str, Any]]) -> None:
        for q in quests or []:
            key = (q.get("character_id"), q.get("setting_id"))
            self.quests[key] = q

    def update(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        ev = extract_evidence(msg)
        if ev is None:
            return None
        with self._lock:
            kind = ev["kind"]
            self.seen[kind] = self.seen.get(kind, 0) + 1
            if kind == "ap":
                self.ap = ev
            elif kind == "bp":
                self.bp = ev
            elif kind == "account_resource":
                self.account_resource = ev
            elif kind == "character_resource":
                self.character_resource = ev
            elif kind == "response":
                self.last_response = ev
            elif kind == "quests":
                self._merge_quests(ev.get("quests") or [])
            elif kind in ("quest_reward", "quest_rewards_all"):
                self._merge_quests(ev.get("quests") or [])
                self.latest[kind] = ev
            elif kind == "mail_list":
                self.mail = ev
            elif kind in ("expedition_list", "expedition_start", "expedition_finish",
                          "expedition_speed", "expedition_cancel"):
                if kind == "expedition_list":
                    self.expeditions = ev
                self.latest[kind] = ev
            elif kind == "activity_login":
                self.activity_login = ev
            elif kind in ("raid_list", "raid_report_list"):
                for r in ev.get("raids") or []:
                    rid = r.get("id")
                    if rid:
                        self.raids[rid] = r
                self.latest[kind] = ev
            elif kind in ("raid_create", "raid_join", "raid_update", "raid_help", "raid_reward"):
                r = ev.get("raid")
                if isinstance(r, dict) and r.get("id"):
                    self.raids[r["id"]] = r
                self.latest[kind] = ev
            elif kind == "ack":
                self.acks.append({
                    "type": ev.get("type"), "result": ev.get("result"),
                    "result_name": ev.get("result_name"), "success": ev.get("success"),
                    "ts": time.time(),
                })
                if len(self.acks) > 50:
                    del self.acks[:-50]
            else:
                self.latest[kind] = ev
            self.updated_at = time.time()
        return ev

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ap": self.ap,
                "bp": self.bp,
                "account_resource": self.account_resource,
                "character_resource": self.character_resource,
                "mail": self.mail,
                "expeditions": self.expeditions,
                "activity_login": self.activity_login,
                "quests": list(self.quests.values()),
                "raids": list(self.raids.values()),
                "latest": dict(self.latest),
                "acks": list(self.acks),
                "last_response": self.last_response,
                "seen": dict(self.seen),
                "updated_at": self.updated_at,
            }


class ShadowRecorder:
    """影子模式落盘：只记录语义证据（不含原始 payload / token），供逐项对账。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}

    def record(self, msg: dict[str, Any], *, direction: str = "recv",
               ts: float | None = None, tag: str = "") -> dict[str, Any] | None:
        ev = extract_evidence(msg)
        if ev is None:
            return None
        rec = {
            "ts": ts if ts is not None else time.time(),
            "dir": direction,
            "type": msg.get("type"),
            "tag": tag,
            "evidence": ev,
        }
        with self._lock:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self._counts[ev["kind"]] = self._counts.get(ev["kind"], 0) + 1
        return ev

    def counts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counts)