"""core/evidence.py 动作→回执期望表测试（纯离线，不连游戏）。"""
from __future__ import annotations

import unittest

from core.evidence import expectation_for, manifest, match_response, wait_expectation
from core.protocol_codec import ProtocolTypes
from core.protocol_stream import ProtocolStream


class EvidenceTest(unittest.TestCase):
    def test_manifest_responses_exist_in_schema(self):
        types = ProtocolTypes()
        names = {v["name"] for v in types.types.values() if v.get("kind") == "class"}
        self.assertGreaterEqual(len(manifest()), 10)
        for action, spec in manifest().items():
            self.assertTrue(spec.get("responses"), action)
            for r in spec["responses"]:
                self.assertIn(r, names, f"{action} -> {r}")
            self.assertEqual(spec.get("verified"), action in (
                "raid_list", "raid_report_list", "raid_join", "raid_update",
                "raid_start", "raid_help_set", "raid_reward",
                "raid_contribution", "item_update", "paladin_gift",
                "story_sweep", "mail_load", "mail_claim",
                "expedition_start", "expedition_finish",
                "quest_claim_all", "pass_claim", "login_enter",
                "guild_contribute_pray", "market_free_gift", "summon_free_draw",
                "arena3_coin", "arena3_battle", "arena1_coin", "arena1_battle",
                "pvp_battle_start", "yice_battle_start", "yice_battle_verify",
                "yice_skip", "yice_ranking_load",
                "maze_area_select", "maze_reward_select", "maze_skip",
                "maze_state", "arena_load", "monthly_activity_load"), action)

    def test_raid_expectations(self):
        res = match_response("raid_join", {"type": "M2C_JoinRaid", "value": {
            "result": {"_enum": "M2C_JoinRaid.Result", "value": 1},
            "raid": {"Id": "aa" * 16, "Dmgs": []}, "selfInitDmg": 3, "otherInitDmg": 4}})
        self.assertTrue(res["matched"])
        self.assertTrue(res["success"])
        self.assertEqual(res["readback"]["self_init_dmg"], 3)
        bad = match_response("raid_join", {"type": "M2C_JoinRaid", "value": {
            "result": {"_enum": "M2C_JoinRaid.Result", "value": 13}, "raid": None}})
        self.assertTrue(bad["matched"])
        self.assertFalse(bad["success"])
        self.assertEqual(bad["evidence"]["result_name"], "NoBp")
        listing = match_response("raid_list", {"type": "M2C_GetRaidList", "value": {
            "raids": [{"Id": "bb" * 16, "CharacterName": "甲", "Dmgs": []}]}})
        self.assertTrue(listing["matched"])
        self.assertIsNone(listing["success"])
        self.assertEqual(listing["readback"]["count"], 1)
        # 实帧（自建救援战）：M2C_CreateRaid result=4 是 Success（不是 1）
        created = match_response("raid_start", {"type": "M2C_CreateRaid", "value": {
            "result": {"_enum": "M2C_CreateRaid.Result", "value": 4},
            "raid": {"Id": "cc" * 16, "Dmgs": []}, "selfInitDmg": 0, "otherInitDmg": 0,
            "ArriveId": 1101, "ArriveRaid": False}})
        self.assertTrue(created["matched"])
        self.assertTrue(created["success"])
        self.assertEqual(created["evidence"]["result_name"], "Success")
        self.assertEqual(created["readback"]["arrive_id"], 1101)
        no_ticket = match_response("raid_start", {"type": "M2C_CreateRaid", "value": {
            "result": {"_enum": "M2C_CreateRaid.Result", "value": 3}, "raid": None}})
        self.assertTrue(no_ticket["matched"])
        self.assertFalse(no_ticket["success"])
        self.assertEqual(no_ticket["evidence"]["result_name"], "NoTicket")
        # 求助范围回执没有结果枚举，只对账三个布尔
        helped = match_response("raid_help_set", {"type": "M2C_UpdateRaidHelp", "value": {
            "friendHelp": True, "guildHelp": True, "worldHelp": True}})
        self.assertTrue(helped["matched"])
        self.assertIsNone(helped["success"])
        self.assertTrue(helped["readback"]["world_help"])
        # 实帧（12-26 GUI 实跑）：结算奖励走 M2C_RaidEnd.endPlay
        ended = match_response("raid_reward", {"type": "M2C_RaidEnd", "value": {
            "battleId": "dd" * 16,
            "endPlay": {"RaidContribution": 190000000,
                        "RaidRewards": [{"BoxId": 1}, {"BoxId": 2}],
                        "ranking": 1, "ReturnBp": True, "NotReachMinDmg": False,
                        "FirstPass": True, "state": {"_enum": "BattleState", "value": 3},
                        "battlePlayTime": 83.5}}})
        self.assertTrue(ended["matched"])
        self.assertIsNone(ended["success"])
        rb = ended["readback"]
        self.assertEqual(rb["contribution"], 190000000)
        self.assertEqual(rb["reward_count"], 2)
        self.assertEqual(rb["ranking"], 1)
        self.assertTrue(rb["return_bp"])
        self.assertTrue(rb["first_pass"])
        self.assertEqual(rb["battle_id"], "dd" * 16)
        self.assertEqual(rb["source"], "M2C_RaidEnd")
        contrib = match_response("raid_contribution", {"type": "M2C_UpdateRaidContribution",
                                                       "value": {"Datas": [{
                                                           "CharacterId": 7, "SettingId": 1003,
                                                           "Contribution": 190000000,
                                                           "PassBossIds": [1101], "SerialNo": 2}]}})
        self.assertTrue(contrib["matched"])
        self.assertEqual(contrib["readback"]["datas"][0]["contribution"], 190000000)
        item = match_response("item_update", {"type": "M2C_UpdateItem", "value": {
            "Datas": [{"SettingId": 1003, "Num": 36, "deleted": False, "CharacterId": 7,
                       "EndDatas": []}]}})
        self.assertTrue(item["matched"])
        self.assertEqual(item["readback"]["items"][0]["setting_id"], 1003)
        self.assertEqual(item["readback"]["items"][0]["num"], 36)

    def test_paladin_gift_and_stamina_expectations(self):
        gift = match_response("paladin_gift", {"type": "M2C_GiftHeroFeel", "value": {
            "Result": {"_enum": "GameCore.Items.M2C_GiftHeroFeel+ResultType", "value": 0},
            "OldGp": 10, "HeroData": {"Id": "cd" * 16, "Gp": 11, "SettingId": 5},
            "GiftItemNum": {"SettingId": 1003, "Num": 1}}})
        self.assertTrue(gift["matched"])
        self.assertTrue(gift["success"])
        self.assertEqual(gift["readback"]["gp"], 11)
        self.assertEqual(gift["readback"]["item_num"], 1)
        gift_bad = match_response("paladin_gift", {"type": "M2C_GiftHeroFeel", "value": {
            "Result": {"_enum": "GameCore.Items.M2C_GiftHeroFeel+ResultType", "value": 2}}})
        self.assertFalse(gift_bad["success"])
        self.assertEqual(gift_bad["evidence"]["result_name"], "ItemDataError")
        auto = match_response("paladin_gift", {"type": "M2C_AutoGiftHero", "value": {
            "Result": {"_enum": "GameCore.Heros.M2C_AutoGiftHero+ResultType", "value": 0},
            "OldGp": 1, "HeroData": {"Gp": 2}}})
        self.assertTrue(auto["success"])
        daily = match_response("stamina_claim", {"type": "M2C_GetActivityDailyAp", "value": {
            "result": {"_enum": "GameCore.Activities.M2C_GetActivityDailyAp+Result", "value": 9},
            "getAP": 30, "getBP": 2}})
        self.assertTrue(daily["success"])
        self.assertEqual(daily["readback"]["get_ap"], 30)
        already = match_response("stamina_claim", {"type": "M2C_GetActivityDailyAp", "value": {
            "result": {"_enum": "GameCore.Activities.M2C_GetActivityDailyAp+Result", "value": 5}}})
        self.assertFalse(already["success"])
        self.assertEqual(already["evidence"]["result_name"], "AlreadyGet")
        free = match_response("stamina_claim", {"type": "M2C_FreeApRecovery", "value": {
            "result": {"_enum": "GameCore.Shops.M2C_FreeApRecovery+Result", "value": 2}}})
        self.assertFalse(free["success"])
        self.assertEqual(free["evidence"]["result_name"], "AlreadyRecovery")

    def test_main_story_expectations(self):
        sweep = match_response("story_sweep", {"type": "M2C_SkipStageBattle", "value": {
            "stageSiteId": 160303, "times": 3, "getItems": [{}, {}], "getMoney": 1200,
            "getPoint": 30, "getAP": 0, "getBP": 0, "playerExp": 50, "totalPoint": 999}})
        self.assertTrue(sweep["matched"])
        self.assertIsNone(sweep["success"])
        self.assertEqual(sweep["readback"]["times"], 3)
        self.assertEqual(sweep["readback"]["new_item_count"], 2)
        started = match_response("story_battle_start", {"type": "M2C_CreateStageBattle", "value": {
            "Result": {"_enum": "GameCore.Battles.M2C_CreateStageBattle+ResultType", "value": 6},
            "copyPartyResult": {"_enum": "GameCore.CopyPartyResultType", "value": 1},
            "stageSiteId": 160303, "partyNumber": 1}})
        self.assertTrue(started["matched"])
        self.assertTrue(started["success"])
        self.assertEqual(started["readback"]["result_name"], "Success")
        ap_err = match_response("story_battle_start", {"type": "M2C_CreateStageBattle", "value": {
            "Result": {"_enum": "GameCore.Battles.M2C_CreateStageBattle+ResultType", "value": 4}}})
        self.assertFalse(ap_err["success"])
        self.assertEqual(ap_err["evidence"]["result_name"], "ApError")
        verified = match_response("story_battle_verify", {"type": "M2C_VerifyStageBattle", "value": {
            "battleId": "ab" * 16,
            "result": {"_enum": "GameCore.Battles.M2C_VerifyStageBattle+Result", "value": 0},
            "endPlay": {"playerWin": True, "firstPass": True, "stageSiteId": 160303,
                        "getItems": [{}], "getMoney": 500}}})
        self.assertTrue(verified["matched"])
        self.assertTrue(verified["success"])
        self.assertTrue(verified["readback"]["player_win"])
        self.assertEqual(verified["readback"]["money"], 500)
        lose = match_response("story_battle_verify", {"type": "M2C_VerifyStageBattle", "value": {
            "result": {"_enum": "GameCore.Battles.M2C_VerifyStageBattle+Result", "value": 1},
            "endPlay": {"playerWin": False}}})
        self.assertFalse(lose["success"])
        self.assertEqual(lose["evidence"]["result_name"], "VerifyFailed")

    def test_quest_claim_all_success_and_failure(self):
        ok = {"type": "M2C_GetAllQuestReward", "value": {
            "Result": {"_enum": "M2C_GetAllQuestReward.ResultType", "value": 1},
            "hasApSkip": False, "hasBpSkip": True, "UpdateQuests": [], "getHeros": [],
            "getItems": [], "getMoney": 500, "getPoint": 0, "getAP": 1, "getBP": 0}}
        res = match_response("quest_claim_all", ok)
        self.assertTrue(res["matched"])
        self.assertTrue(res["success"])
        self.assertEqual(res["type"], "M2C_GetAllQuestReward")
        self.assertEqual(res["readback"]["money"], 500)
        self.assertEqual(res["readback"]["bp"], 0)
        self.assertTrue(res["readback"]["has_bp_skip"])
        fail = {"type": "M2C_GetAllQuestReward", "value": {
            "Result": {"_enum": "M2C_GetAllQuestReward.ResultType", "value": 0}}}
        res2 = match_response("quest_claim_all", fail)
        self.assertTrue(res2["matched"])
        self.assertFalse(res2["success"])
        self.assertEqual(res2["evidence"]["result_name"], "GetDataError")

    def test_ap_recover_and_mail_claim_rules(self):
        ap = {"type": "M2C_ApRecovery", "value": {
            "result": {"_enum": "M2C_ApRecovery.Result", "value": 0}, "recoveryNum": 120}}
        res = match_response("ap_recover", ap)
        self.assertTrue(res["matched"])
        self.assertTrue(res["success"])
        self.assertEqual(res["readback"]["recovery_num"], 120)
        # CharacterAp 是状态帧没有结果枚举：只确认收到，不误判成功
        ap_state = {"type": "CharacterAp", "value": {"Ap": 57, "LastAp": {}, "FullAp": {}, "FullApHint": {}}}
        res2 = match_response("ap_recover", ap_state)
        self.assertTrue(res2["matched"])
        self.assertIsNone(res2["success"])
        self.assertEqual(res2["reason"], "no_result_enum")
        self.assertEqual(res2["readback"]["ap"], 57)
        # 信件领取枚举 None=0 表示无错误（成功），NoMail 等才是失败
        mail = {"type": "M2C_GetMailItem", "value": {"result": {"_enum": "M2C_GetMailItem.Result", "value": 0}}}
        res3 = match_response("mail_claim", mail)
        self.assertTrue(res3["matched"])
        self.assertTrue(res3["success"])
        self.assertEqual(res3["readback"]["result_name"], "None")
        bad = {"type": "M2C_GetMailItem", "value": {"result": {"_enum": "M2C_GetMailItem.Result", "value": 1}}}
        res4 = match_response("mail_claim", bad)
        self.assertTrue(res4["matched"])
        self.assertFalse(res4["success"])
        self.assertEqual(res4["readback"]["result_name"], "NoMail")
        # 单封领取真实回执：C2M_GetMailItem → M2C_RewardMail（本次更新的 Mails IsGet=True）
        reward = {"type": "M2C_RewardMail", "value": {
            "Mails": [{"Id": "aa", "IsGet": True}], "getItems": [{"ItemId": 1}], "getMoney": 0}}
        res5 = match_response("mail_claim", reward)
        self.assertTrue(res5["matched"])
        self.assertTrue(res5["success"])
        self.assertEqual(res5["readback"]["claimed_count"], 1)

    def test_unexpected_and_unknown_action(self):
        res = match_response("expedition_start", {"type": "M2C_LoadMail", "value": {}})
        self.assertFalse(res["matched"])
        self.assertEqual(res["reason"], "unexpected_type")
        res2 = match_response("no_such_action", {"type": "M2C_LoadMail", "value": {}})
        self.assertFalse(res2["matched"])
        self.assertEqual(res2["reason"], "unknown_action")
        self.assertIsNone(expectation_for("no_such_action"))

    def test_wait_expectation_with_local_stream(self):
        stream = ProtocolStream()
        stream._publish({"kind": "down", "ok": True, "type": "M2C_GetQuestReward",
                         "full": "GameCore.Quests.M2C_GetQuestReward",
                         "code": "0x1", "ts": 1.0, "value": {
                             "Result": {"_enum": "M2C_GetQuestReward.ResultType", "value": 3},
                             "QuestXid": 9, "UpdateQuests": [], "getMoney": 10}})
        res = wait_expectation(stream, "quest_claim_one", timeout=0.2, since_seq=0)
        self.assertTrue(res["matched"])
        self.assertTrue(res["success"])
        self.assertEqual(res["readback"]["quest_xid"], 9)
        self.assertEqual(res["readback"]["money"], 10)
        miss = wait_expectation(stream, "quest_claim_one", timeout=0.1)
        self.assertFalse(miss["matched"])
        self.assertEqual(miss["reason"], "timeout")
        res_unknown = wait_expectation(stream, "nope", timeout=0.1)
        self.assertEqual(res_unknown["reason"], "unknown_action")


if __name__ == "__main__":
    unittest.main()