"""core/protocol_state.py 回归测试（纯离线，不需要游戏在线）。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.protocol_state import ProtocolState, ShadowRecorder, extract_evidence


def _dt(ticks=639338844600000000, iso="2026-12-26T07:14:20.000000Z"):
    return {"kind": 0, "ticks": ticks, "iso": iso}


class ProtocolStateTest(unittest.TestCase):
    def test_extract_ap_bp(self):
        ap = {"type": "CharacterAp", "value": {
            "Ap": 57, "LastAp": _dt(), "FullAp": _dt(), "FullApHint": _dt()}}
        ev = extract_evidence(ap)
        self.assertEqual(ev["kind"], "ap")
        self.assertEqual(ev["ap"], 57)
        self.assertEqual(ev["last_ap"], "2026-12-26T07:14:20.000000Z")
        bp = {"type": "CharacterBp", "value": {
            "Bp": 13, "LastBp": _dt(), "FullBp": _dt(), "FullBpHint": _dt()}}
        self.assertEqual(extract_evidence(bp)["bp"], 13)

    def test_extract_account_resource(self):
        msg = {"type": "AccountResource", "value": {
            "FreePoint": 23640, "UsedFreePoint": 597100,
            "LimitedIaps": [
                {"ProductId": "kyoWEB_time_AP", "CastNum": 360, "Open": True,
                 "AcceptTime": _dt(), "OpenTime": _dt()},
                {"ProductId": "kyoWEB_time_new", "CastNum": 1, "Open": False,
                 "AcceptTime": _dt(0, ""), "OpenTime": _dt(0, "")},
            ]}}
        ev = extract_evidence(msg)
        self.assertEqual(ev["kind"], "account_resource")
        self.assertEqual(ev["free_point"], 23640)
        self.assertEqual(ev["used_free_point"], 597100)
        self.assertEqual(ev["limited_iaps"]["kyoWEB_time_AP"]["cast_num"], 360)
        self.assertTrue(ev["limited_iaps"]["kyoWEB_time_AP"]["open"])
        self.assertFalse(ev["limited_iaps"]["kyoWEB_time_new"]["open"])

    def test_quests_update_merge(self):
        state = ProtocolState()
        q1 = {"type": "M2C_UpdateQuest", "value": {"Datas": [
            {"CharacterId": 7, "SettingId": 100, "Status": {"_enum": "QuestStatus", "value": 0},
             "FinCount1": 1, "FinCount2": 0, "FinCount3": 0, "FinCount4": 0,
             "AcceptTime": _dt(), "FinishTime": _dt(0, "")},
        ]}}
        ev = state.update(q1)
        self.assertEqual(ev["count"], 1)
        self.assertEqual(state.snapshot()["quests"][0]["status"], 0)
        q2 = {"type": "M2C_UpdateQuest", "value": {"Datas": [
            {"CharacterId": 7, "SettingId": 100, "Status": {"_enum": "QuestStatus", "value": 1},
             "FinCount1": 2, "FinCount2": 0, "FinCount3": 0, "FinCount4": 0,
             "AcceptTime": _dt(), "FinishTime": _dt()},
            {"CharacterId": 8, "SettingId": 101, "Status": {"_enum": "QuestStatus", "value": 2},
             "FinCount1": 0, "FinCount2": 0, "FinCount3": 0, "FinCount4": 0,
             "AcceptTime": _dt(), "FinishTime": _dt(0, "")},
        ]}}
        state.update(q2)
        snap = state.snapshot()
        self.assertEqual(len(snap["quests"]), 2)
        by_key = {(q["character_id"], q["setting_id"]): q for q in snap["quests"]}
        self.assertEqual(by_key[(7, 100)]["status"], 1)
        self.assertEqual(by_key[(7, 100)]["fin1"], 2)
        self.assertEqual(by_key[(8, 101)]["status"], 2)
        self.assertEqual(snap["seen"]["quests"], 2)

    def test_character_resource_and_response(self):
        state = ProtocolState()
        state.update({"type": "CharacterResource", "value": {
            "Lv": 61, "Exp": 173862, "Flag": {"_enum": "CharacterFlag", "value": 17003468},
            "Money": 156233820, "BattlePower": 376090, "BattlePassValue": 78400,
            "ContinueTStep": 13, "MainHeroId": "00112233445566778899aabbccddeeff",
            "GuildLimitTime": _dt(), "LastAp": _dt()}})
        ev = state.update({"type": "M2C_Response", "value": {"request_id": "abc"}})
        self.assertEqual(ev["request_id"], "abc")
        snap = state.snapshot()
        self.assertEqual(snap["character_resource"]["lv"], 61)
        self.assertEqual(snap["character_resource"]["flag"], 17003468)
        self.assertEqual(snap["last_response"]["request_id"], "abc")
        # 不关心的消息返回 None，不污染状态
        self.assertIsNone(state.update({"type": "UnknownThing", "value": {}}))

    def test_quest_rewards_with_enum_success(self):
        state = ProtocolState()
        msg = {"type": "M2C_GetAllQuestReward", "value": {
            "Result": {"_enum": "M2C_GetAllQuestReward.ResultType", "value": 1},
            "hasApSkip": True, "hasBpSkip": False,
            "UpdateQuests": [
                {"CharacterId": 7, "SettingId": 200, "Status": {"_enum": "QuestStatus", "value": 2},
                 "FinCount1": 5, "FinCount2": 1, "FinCount3": 0, "FinCount4": 0,
                 "AcceptTime": _dt(), "FinishTime": _dt()},
            ],
            "getHeros": [{"HeroId": 1}], "getItems": [{"ItemId": 1, "Num": 2}, {"ItemId": 2, "Num": 3}],
            "getMoney": 1000, "getPoint": 50, "getAP": 2, "getBP": 1, "getPlayerExp": 77,
            "limitedIapOpen": "", "afterBattlePassValue": 12, "beforeBattlePassValue": 10,
            "FinishBingoQuests": [1, 2],
        }}
        ev = state.update(msg)
        self.assertEqual(ev["kind"], "quest_rewards_all")
        self.assertEqual(ev["result_name"], "Success")
        self.assertTrue(ev["success"])
        self.assertEqual(ev["new_hero_count"], 1)
        self.assertEqual(ev["new_item_count"], 2)
        self.assertEqual(ev["money"], 1000)
        self.assertEqual(ev["ap"], 2)
        self.assertEqual(ev["bp"], 1)
        self.assertEqual(ev["bp_value_after"], 12)
        self.assertTrue(ev["has_ap_skip"])
        self.assertEqual(ev["finish_bingo_count"], 2)
        snap = state.snapshot()
        self.assertEqual(len(snap["quests"]), 1)
        self.assertEqual(snap["quests"][0]["status_name"], "FINISH")
        self.assertEqual(snap["latest"]["quest_rewards_all"]["result_name"], "Success")

    def test_quest_reward_and_load_quest(self):
        state = ProtocolState()
        ev = state.update({"type": "M2C_LoadQuest", "value": {"QuestDatas": [
            {"CharacterId": 7, "SettingId": 1, "Status": {"_enum": "QuestStatus", "value": 0},
             "FinCount1": 0, "FinCount2": 0, "FinCount3": 0, "FinCount4": 0,
             "AcceptTime": _dt(), "FinishTime": _dt(0, "")}]}})
        self.assertEqual(ev["kind"], "quests")
        self.assertEqual(ev["count"], 1)
        ev2 = state.update({"type": "M2C_GetQuestReward", "value": {
            "Result": {"_enum": "M2C_GetQuestReward.ResultType", "value": 3},
            "QuestXid": 88, "UpdateQuests": [], "getMoney": 5, "getPoint": 0,
            "getAP": 0, "getBP": 0, "getHeros": [], "getItems": []}})
        self.assertEqual(ev2["result_name"], "Success")
        self.assertTrue(ev2["success"])
        self.assertEqual(ev2["quest_xid"], 88)
        self.assertEqual(ev2["money"], 5)

    def test_mail_and_expedition_and_login(self):
        state = ProtocolState()
        ev = state.update({"type": "M2C_LoadMail", "value": {"Mails": [
            {"GiftDatas": [{"ItemId": 1, "Num": 2}, {"ItemId": 2, "Num": 1}]}, {"GiftDatas": []}]}})
        self.assertEqual(ev["kind"], "mail_list")
        self.assertEqual(ev["count"], 2)
        self.assertEqual(ev["mails"][0]["gift_count"], 2)
        self.assertEqual(state.snapshot()["mail"]["count"], 2)
        claim = state.update({"type": "M2C_GetMailItem", "value": {
            "result": {"_enum": "M2C_GetMailItem.Result", "value": 0}}})
        self.assertEqual(claim["result_name"], "None")
        exp = state.update({"type": "M2C_LoadExpedition", "value": {
            "ArriveDatas": [{"CharacterId": 7, "SettingId": 3, "TotalPoint": 50,
                             "StrengthPoint": 10, "ClearMonsters": [1, 2]}],
            "Datas": [{"HeroDatas": [{"HeroId": 1}], "GiftDatas": []}],
            "RecordDatas": [{}, {}, {}]}})
        self.assertEqual(exp["arrive_count"], 1)
        self.assertEqual(exp["active_count"], 1)
        self.assertEqual(exp["record_count"], 3)
        self.assertEqual(exp["arrives"][0]["clear_monster_count"], 2)
        fin = state.update({"type": "M2C_FinishExpedition", "value": {
            "Result": {"_enum": "M2C_FinishExpedition.ResultType", "value": 9},
            "MonsterId": 4, "Order": 2, "getHeros": [], "getItems": [{"ItemId": 1}],
            "getMoney": 20, "getPoint": 1, "getAP": 0, "getBP": 0}})
        self.assertEqual(fin["kind"], "expedition_finish")
        self.assertTrue(fin["success"])
        self.assertEqual(fin["new_item_count"], 1)
        login = state.update({"type": "M2C_UpdateActivityLogin", "value": {
            "removeLogins": [1], "removeLoginGiftIds": [2, 3], "removeLoginGiftDays": [1],
            "LoginLogs": [{"Id": 1, "CharacterId": 7, "LoginDays": 2, "CheckDate": _dt()}],
            "LoginGiftLogs": [{"Id": 9, "Day": 2, "CharacterId": 7, "CreateTime": _dt(), "Delete": False}]}})
        self.assertEqual(login["login_count"], 1)
        self.assertEqual(login["gift_count"], 1)
        self.assertEqual(login["remove_gift_count"], 2)
        self.assertEqual(state.snapshot()["activity_login"]["logins"][0]["login_days"], 2)

    def test_generic_ack_and_unknown_still_none(self):
        state = ProtocolState()
        ev = state.update({"type": "M2C_BuyShopItem", "value": {
            "result": {"_enum": "M2C_BuyShopItem.Result", "value": 1}}})
        self.assertEqual(ev["kind"], "ack")
        self.assertEqual(ev["type"], "M2C_BuyShopItem")
        self.assertEqual(ev["result"], 1)
        snap = state.snapshot()
        self.assertEqual(snap["acks"][-1]["type"], "M2C_BuyShopItem")
        self.assertIsNone(state.update({"type": "M2C_NoResultField", "value": {"Foo": 1}}))

    def test_raid_list_join_create_update_reward(self):
        state = ProtocolState()
        raid = {
            "Id": "aa" * 16, "CharacterId": 7, "CharacterName": "测试", "SettingId": 1405,
            "Hp": 12345, "FriendHelp": True, "GuildHelp": False, "WorldHelp": True,
            "HelpNum": 1, "MaxHelpNum": 20,
            "StartTime": _dt(), "EndTime": _dt(), "KillTime": _dt(0, ""),
            "MainHero": {"Id": "bb" * 16}, "Dmgs": [{"Dmg": 5}],
        }
        ev = state.update({"type": "M2C_GetRaidList", "value": {"raids": [raid]}})
        self.assertEqual(ev["kind"], "raid_list")
        self.assertEqual(ev["count"], 1)
        self.assertEqual(ev["raids"][0]["character_name"], "测试")
        self.assertEqual(ev["raids"][0]["setting_id"], 1405)
        self.assertEqual(ev["raids"][0]["dmg_count"], 1)
        self.assertEqual(state.snapshot()["raids"][0]["id"], "aa" * 16)
        rep = state.update({"type": "M2C_GetRaidReportList", "value": {
            "Result": True, "NotGetReward": True, "NotGetRewardCount": 2, "raids": []}})
        self.assertEqual(rep["kind"], "raid_report_list")
        self.assertTrue(rep["not_get_reward"])
        self.assertEqual(rep["not_get_reward_count"], 2)
        join = state.update({"type": "M2C_JoinRaid", "value": {
            "result": {"_enum": "M2C_JoinRaid.Result", "value": 1},
            "raid": {"Id": "cc" * 16, "CharacterName": "队友", "Dmgs": []},
            "selfInitDmg": 10, "otherInitDmg": 20, "BattleStartTime": _dt()}})
        self.assertTrue(join["success"])
        self.assertEqual(join["result_name"], "Success")
        self.assertEqual(join["self_init_dmg"], 10)
        create = state.update({"type": "M2C_CreateRaid", "value": {
            "result": {"_enum": "M2C_CreateRaid.Result", "value": 4},
            "raid": {"Id": "dd" * 16, "Dmgs": []}, "selfInitDmg": 0, "otherInitDmg": 0,
            "ArriveId": 9, "ArriveRaid": False, "BattleStartTime": _dt()}})
        self.assertTrue(create["success"])
        self.assertEqual(create["arrive_id"], 9)
        upd = state.update({"type": "M2C_UpdateRaid", "value": {
            "result": {"_enum": "M2C_UpdateRaid.Result", "value": 5},
            "battleId": "ee" * 16, "battleEnd": True, "raid": {"Id": "cc" * 16, "Hp": 0, "Dmgs": []}}})
        self.assertTrue(upd["success"])
        self.assertTrue(upd["battle_end"])
        help_ev = state.update({"type": "M2C_UpdateRaidHelp", "value": {
            "friendHelp": True, "guildHelp": True, "worldHelp": False}})
        self.assertEqual(help_ev["kind"], "raid_help")
        self.assertFalse(help_ev["world_help"])
        rw = state.update({"type": "M2C_GetRaidReward", "value": {
            "result": {"_enum": "M2C_GetRaidReward.Result", "value": 1},
            "raid": raid, "RaidContribution": 99, "RaidRewards": [{}, {}], "ranking": 3,
            "ReturnBp": True, "NotReachMinDmg": False, "FirstPass": True}})
        self.assertTrue(rw["success"])
        self.assertEqual(rw["reward_count"], 2)
        self.assertTrue(rw["return_bp"])
        self.assertEqual(len(state.snapshot()["raids"]), 3)

    def test_raid_end_and_updates(self):
        state = ProtocolState()
        ev = state.update({"type": "M2C_RaidEnd", "value": {
            "battleId": "dd" * 16,
            "endPlay": {"RaidContribution": 190000000, "RaidRewards": [{}, {}, {}],
                        "ranking": 1, "ReturnBp": False, "NotReachMinDmg": False,
                        "FirstPass": False, "state": {"_enum": "BattleState", "value": 2},
                        "battlePlayTime": 99.0}}})
        self.assertEqual(ev["kind"], "raid_reward")
        self.assertEqual(ev["reward_count"], 3)
        self.assertEqual(ev["contribution"], 190000000)
        self.assertEqual(ev["state"], 2)
        self.assertEqual(state.snapshot()["latest"]["raid_reward"]["battle_id"], "dd" * 16)
        ce = state.update({"type": "M2C_UpdateRaidContribution", "value": {"Datas": [
            {"CharacterId": 7, "SettingId": 1003, "Contribution": 12,
             "ContributionTime": _dt(), "PassBossIds": [1101], "SerialNo": 1}]}})
        self.assertEqual(ce["kind"], "raid_contribution")
        self.assertEqual(ce["datas"][0]["pass_boss_ids"], [1101])
        ie = state.update({"type": "M2C_UpdateItem", "value": {"Datas": [
            {"SettingId": 1003, "Num": 36, "deleted": False, "CharacterId": 7,
             "GetTime": _dt(), "EndDatas": []}]}})
        self.assertEqual(ie["kind"], "item_update")
        self.assertEqual(ie["items"][0]["num"], 36)

    def test_main_story_messages(self):
        state = ProtocolState()
        sw = state.update({"type": "M2C_SkipStageBattle", "value": {
            "stageSiteId": 160303, "times": 3, "getHeros": [], "getItems": [{}, {}],
            "getMoney": 1200, "getPoint": 30, "getAP": 0, "getBP": 0,
            "playerExp": 50, "addTotalPoint": 10, "totalPoint": 999}})
        self.assertEqual(sw["kind"], "story_sweep")
        self.assertEqual(sw["times"], 3)
        self.assertEqual(sw["new_item_count"], 2)
        cb = state.update({"type": "M2C_CreateStageBattle", "value": {
            "Result": {"_enum": "GameCore.Battles.M2C_CreateStageBattle+ResultType", "value": 6},
            "stageSiteId": 160303, "partyNumber": 1}})
        self.assertEqual(cb["kind"], "story_battle_start")
        self.assertTrue(cb["success"])
        vb = state.update({"type": "M2C_VerifyStageBattle", "value": {
            "battleId": "ab" * 16,
            "result": {"_enum": "GameCore.Battles.M2C_VerifyStageBattle+Result", "value": 0},
            "endPlay": {"playerWin": True, "firstPass": True, "stageSiteId": 160303,
                        "getItems": [{}], "getMoney": 500}}})
        self.assertEqual(vb["kind"], "story_battle_verify")
        self.assertTrue(vb["success"])
        self.assertTrue(vb["player_win"])
        self.assertEqual(vb["money"], 500)

    def test_paladin_gift_messages(self):
        state = ProtocolState()
        ev = state.update({"type": "M2C_GiftHeroFeel", "value": {
            "Result": {"_enum": "GameCore.Items.M2C_GiftHeroFeel+ResultType", "value": 0},
            "OldGp": 10, "HeroData": {"Id": "cd" * 16, "Gp": 11, "SettingId": 5},
            "GiftItemNum": {"SettingId": 1003, "Num": 1}}})
        self.assertEqual(ev["kind"], "paladin_gift")
        self.assertTrue(ev["success"])
        self.assertEqual(ev["old_gp"], 10)
        self.assertEqual(ev["gp"], 11)
        self.assertEqual(ev["item_setting_id"], 1003)
        self.assertEqual(ev["item_num"], 1)
        auto = state.update({"type": "M2C_AutoGiftHero", "value": {
            "Result": {"_enum": "GameCore.Heros.M2C_AutoGiftHero+ResultType", "value": 1},
            "OldGp": 3, "HeroData": {"Gp": 3}}})
        self.assertEqual(auto["kind"], "paladin_gift")
        self.assertEqual(auto["source"], "M2C_AutoGiftHero")
        self.assertEqual(auto["result_name"], "ItemNumError")

    def test_t25_login_activity_event_hero_stage_and_mail_counts(self):
        state = ProtocolState()
        ev = state.update({"type": "CharacterLogin", "value": {
            "Name": "不要入库", "TotalLoginCount": 12, "NotContinueLoginCount": 1,
            "LoginTime": _dt(), "CreateRoleTime": _dt(0, "")}})
        self.assertEqual(ev["kind"], "character_login")
        self.assertEqual(ev["total_login_count"], 12)
        self.assertNotIn("不要入库", json.dumps(ev, ensure_ascii=False))
        ck = state.update({"type": "M2C_CheckEvent", "value": {
            "ServerTime": _dt(), "FirstLoginToday": True, "TodaySigns": [{"Day": 1}],
            "TodayGifts": [{"Id": 1}, {"Id": 2}], "LimitedIapOpen": "kyoWEB_time_AP",
            "LoginDialogId": 3}})
        self.assertEqual(ck["kind"], "check_event")
        self.assertTrue(ck["first_login_today"])
        self.assertEqual(ck["today_sign_count"], 1)
        self.assertEqual(ck["today_gift_count"], 2)
        act = state.update({"type": "M2C_UpdateActivity", "value": {"Datas": [
            {"SettingId": 9, "TotalPoint": 100, "Number": 2,
             "Flag": {"_enum": "ActivityFlag", "value": 1}}]}})
        self.assertEqual(act["kind"], "activity_update")
        self.assertEqual(act["count"], 1)
        self.assertEqual(act["activities"][0]["setting_id"], 9)
        hero = state.update({"type": "M2C_UpdateHero", "value": {"Datas": [
            {"SettingId": 5, "Lv": 60, "Grade": 9, "Gp": 100, "deleted": False},
            {"SettingId": 6, "Lv": 1, "deleted": True}]}})
        self.assertEqual(hero["kind"], "hero_update")
        self.assertEqual(hero["count"], 2)
        self.assertEqual(hero["deleted_count"], 1)
        ill = state.update({"type": "M2C_UpdateHeroIllustration", "value": {"Datas": [
            {"CharacterId": 7, "HeroGroup": 2, "Over": 1, "Gp": 20}]}})
        self.assertEqual(ill["kind"], "hero_illustration_update")
        self.assertEqual(ill["items"][0]["character_id"], 7)
        stage = state.update({"type": "M2C_UpdateStage", "value": {
            "Datas": [{"SettingId": 160303, "Pass": True, "FirstReward": True,
                       "Star1": True, "AtkCnt": 2}, {"SettingId": 160302, "Pass": False}],
            "AreaDatas": [{}], "WorldDatas": [{}, {}]}})
        self.assertEqual(stage["kind"], "stage_update")
        self.assertEqual(stage["count"], 2)
        self.assertEqual(stage["passed_count"], 1)
        self.assertEqual(stage["first_reward_count"], 1)
        self.assertEqual(stage["stages"][0]["setting_id"], 160303)
        mail = state.update({"type": "M2C_LoadMail", "value": {"Mails": [
            {"IsRead": False, "IsGet": False, "Delete": False, "GiftDatas": []},
            {"IsRead": True, "IsGet": True, "Delete": True, "GiftDatas": []}]}})
        self.assertEqual(mail["unread_count"], 1)
        self.assertEqual(mail["unclaimed_count"], 1)
        self.assertEqual(mail["deleted_count"], 1)
        rw = state.update({"type": "M2C_RewardMail", "value": {
            "Mails": [{"IsRead": True, "IsGet": True, "Delete": False}],
            "getItems": [{}, {}, {}], "getMoney": 500, "getAP": 10}})
        self.assertEqual(rw["kind"], "mail_reward")
        self.assertEqual(rw["unclaimed_count"], 0)
        self.assertEqual(rw["new_item_count"], 3)
        self.assertEqual(rw["money"], 500)
        self.assertEqual(rw["ap"], 10)
        ex = state.update({"type": "M2C_UpdateExplore", "value": {"Datas": [
            {"SettingId": 1, "CharacterId": 7, "HeroDatas": [{}],
             "FinishTime": _dt(), "NextFinishTime": _dt(0, ""), "deleted": False},
            {"SettingId": 2, "CharacterId": 7, "HeroDatas": [],
             "FinishTime": _dt(0, ""), "deleted": False}]}})
        self.assertEqual(ex["kind"], "explore_list")
        self.assertEqual(ex["arrive_count"], 1)
        self.assertEqual(ex["active_count"], 1)
        fin = state.update({"type": "M2C_FinishAllExplore", "value": {
            "Result": {"_enum": "M2C_FinishAllExplore.ResultType", "value": 0},
            "getItems": [{}, {}], "getMoney": 100, "finishExploreLog": [{}]}})
        self.assertEqual(fin["kind"], "expedition_finish")
        self.assertTrue(fin["success"])
        self.assertEqual(fin["new_item_count"], 2)
        self.assertEqual(fin["finish_log_count"], 1)
        st = state.update({"type": "M2C_StartNextExplore", "value": {
            "Result": {"_enum": "M2C_StartNextExplore.ResultType", "value": 0},
            "startExplore": {"SettingId": 3, "NextSettingId": 4, "HeroDatas": [{}]}}})
        self.assertEqual(st["kind"], "expedition_start")
        self.assertTrue(st["success"])
        self.assertEqual(st["start_setting_id"], 3)
        self.assertEqual(state.snapshot()["seen"]["stage_update"], 1)

    def test_shadow_recorder(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shadow.jsonl"
            rec = ShadowRecorder(p)
            msg = {"type": "M2C_Response", "value": {"request_id": "r1"}}
            self.assertIsNotNone(rec.record(msg, tag="test"))
            self.assertIsNone(rec.record({"type": "Other", "value": {}}))
            lines = p.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            obj = json.loads(lines[0])
            self.assertEqual(obj["type"], "M2C_Response")
            self.assertEqual(obj["evidence"]["request_id"], "r1")
            self.assertEqual(rec.counts(), {"response": 1})

    def test_t27_remaining_flows_extractors(self):
        """2026-12-27 第三轮：剩余 12 个日常入口的协议语义提取。"""
        guild = extract_evidence({"type": "M2C_GuildContributeAndPray", "value": {
            "result": {"_enum": "M2C_GuildContributeAndPray.Result", "value": 0},
            "Contribute": 300, "GuildLevel": 12, "GuildLevelUp": True,
            "getItems": [{}], "getMoney": 50}})
        self.assertEqual(guild["kind"], "guild_contribute_pray")
        self.assertTrue(guild["success"])
        self.assertEqual(guild["contribute"], 300)
        self.assertEqual(guild["guild_level"], 12)
        self.assertEqual(guild["new_item_count"], 1)

        iap = extract_evidence({"type": "M2C_BuyFreeIap", "value": {
            "resultData": {
                "result": {"_enum": "GameCore.Iaps.IapResult", "value": 1},
                "productId": "free_daily", "orderId": "o1",
                "iapData": {"ItemNums": [{}, {}], "GetHeros": [{}],
                            "Ap": 20, "Money": 100}}}})
        self.assertEqual(iap["kind"], "iap_free_buy")
        self.assertTrue(iap["success"])
        self.assertEqual(iap["product_id"], "free_daily")
        self.assertEqual(iap["new_item_count"], 2)
        self.assertEqual(iap["ap"], 20)
        repeat = extract_evidence({"type": "M2C_BuyFreeIap", "value": {
            "resultData": {"result": {"_enum": "GameCore.Iaps.IapResult", "value": 0}}}})
        self.assertFalse(repeat["success"])
        self.assertEqual(repeat["result_name"], "Repeat")

        draw = extract_evidence({"type": "M2C_DrawCard", "value": {
            "ResultType": {"_enum": "GameCore.Draws.M2C_DrawCard+DrawResultType", "value": 14},
            "drawHeroResults": [{}], "drawItemResults": [{}, {}]}})
        self.assertEqual(draw["kind"], "summon_draw")
        self.assertTrue(draw["success"])
        self.assertEqual(draw["result_name"], "Success")
        self.assertEqual(draw["hero_count"], 1)
        self.assertEqual(draw["item_count"], 2)

        arena = extract_evidence({"type": "M2C_CreateBigPvpBattle", "value": {
            "Result": {"_enum": "M2C_CreateBigPvpBattle+ResultType", "value": 20},
            "scoreFrom": 100, "scoreTo": 120, "nowRanking": 5}})
        self.assertEqual(arena["kind"], "arena_battle_start")
        self.assertTrue(arena["success"])
        self.assertEqual(arena["result_name"], "Success")
        coin = extract_evidence({"type": "M2C_GetBigPvpCoin", "value": {
            "result": {"_enum": "M2C_GetBigPvpCoin+Result", "value": 3},
            "getCoinNum": 30}})
        self.assertTrue(coin["success"])
        self.assertEqual(coin["get_coin_num"], 30)

        yice = extract_evidence({"type": "M2C_SkipActivityLimitBattle", "value": {
            "result": {"_enum": "M2C_SkipActivityLimitBattle+Result", "value": 1},
            "bossDmg": 123, "NewTotalDmg": 999, "NewTotalPoint": 42}})
        self.assertEqual(yice["kind"], "yice_skip")
        self.assertTrue(yice["success"])
        self.assertEqual(yice["boss_dmg"], 123)
        self.assertEqual(yice["new_total_point"], 42)
        yv = extract_evidence({"type": "M2C_VerifyActivityLimitBattle", "value": {
            "result": {"_enum": "M2C_VerifyActivityLimitBattle+Result", "value": 0},
            "battleId": "b1"}})
        self.assertTrue(yv["success"])

        area = extract_evidence({"type": "M2C_SkyTowerAreaSelect", "value": {
            "result": {"_enum": "M2C_SkyTowerAreaSelect+Result", "value": 6}}})
        self.assertEqual(area["kind"], "maze_area_select")
        self.assertTrue(area["success"])
        # 加护三选一的成功是 SpellSuccess/CloneSuccess/TraderSuccess，不是 Success
        for val, nm in ((8, "SpellSuccess"), (9, "CloneSuccess"), (10, "TraderSuccess")):
            rw = extract_evidence({"type": "M2C_SkyTowerRewardSelect", "value": {
                "result": {"_enum": "M2C_SkyTowerRewardSelect+Result", "value": val}}})
            self.assertEqual(rw["result_name"], nm)
            self.assertTrue(rw["success"], nm)
        bad = extract_evidence({"type": "M2C_SkyTowerRewardSelect", "value": {
            "result": {"_enum": "M2C_SkyTowerRewardSelect+Result", "value": 0}}})
        self.assertFalse(bad["success"])
        skip = extract_evidence({"type": "M2C_SkipSkyTowerBattle", "value": {
            "result": {"_enum": "M2C_SkipSkyTowerBattle+Result", "value": 0},
            "layer": 3, "getItems": [{}], "getMoney": 10}})
        self.assertEqual(skip["kind"], "maze_skip")
        self.assertTrue(skip["success"])
        self.assertEqual(skip["layer"], 3)
        self.assertEqual(skip["new_item_count"], 1)
        battle = extract_evidence({"type": "M2C_CreateSkyTowerBattle", "value": {
            "Result": {"_enum": "M2C_CreateSkyTowerBattle+ResultType", "value": 7},
            "layer": 2, "partyNumber": 1}})
        self.assertEqual(battle["kind"], "maze_battle_start")
        self.assertTrue(battle["success"])
        state = extract_evidence({"type": "M2C_UpdateSkyTower", "value": {
            "Data": {"Difficulty": {"value": 1, "name": "Hard"}, "Layer": 2,
                     "Stages": [{}, {}], "Spells": [{}], "RewardVal": 3}}})
        self.assertEqual(state["kind"], "maze_state")
        self.assertEqual(state["stage_count"], 2)
        self.assertEqual(state["layer"], 2)

        bp = extract_evidence({"type": "M2C_ReceiveBattlePassReward", "value": {
            "result": {"_enum": "M2C_ReceiveBattlePassReward+Result", "value": 0},
            "Datas": [{}, {}], "getItems": [{}], "getMoney": 5}})
        self.assertEqual(bp["kind"], "pass_reward")
        self.assertTrue(bp["success"])
        self.assertEqual(bp["reward_count"], 2)
        self.assertEqual(bp["new_item_count"], 1)


if __name__ == "__main__":
    unittest.main()