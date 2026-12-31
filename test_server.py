"""Offline regression tests. No game, network or third-party packages required."""
import copy
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import compact
from server import Bridge, GameError, dispatch, parse, validate


def sample():
    strike = dict(name="打击", cost=1, id="Strike_R", damage=6, has_target=True, uuid="secret")
    return dict(screen_type="NONE", room_phase="COMBAT", floor=4, current_hp=63, max_hp=75, gold=89,
                relics=[dict(name="钢笔尖", counter=8)], potions=[dict(is_empty=True), dict(name="火药水", can_use=True,
                            can_discard=True, requires_target=True)],
                combat_state=dict(turn=2, hand=[strike, dict(strike, cost=0), dict(strike, uuid="other")],
                                  player=dict(current_energy=2, max_energy=3, block=8, stance="Calm",
                                              powers=[dict(id="Strength", amount=-2)]),
                                  monsters=[dict(name="敌", current_hp=23, max_hp=30, intent="ATTACK",
                                                 move=dict(damage=5, hits=3))],
                                  draw_pile=[dict(name="hidden")], discard_pile=[], exhaust_pile=[]))


class FakeMod:
    def __init__(self):
        self.g = sample()
        self.writes = []
        self.status = []
        self.result = "OK"

    def call(self, name, **args):
        if name == "get_card_info":
            return dict(cards=[dict(id=i, name=i, cost=1, description="造成 3 点伤害。",
                                    upgraded=dict(name=i + "+", description="造成 5 点伤害。"))
                               for i in args["card_ids"]])
        if name == "get_game_state":
            if args["include"] == ["status"] and self.status:
                return self.status.pop(0)
            return dict(in_game=True, ready_for_command=True, game_state=copy.deepcopy(self.g))
        if name == "get_screen_state":
            return dict(self.g, in_game=True, ready_for_command=True, can_proceed=True)
        self.writes.append((name, args))
        if isinstance(self.result, Exception):
            raise self.result
        self.g["combat_state"]["turn"] += 1
        return self.result


class Tests(unittest.TestCase):
    def setUp(self):
        self.mod = FakeMod()
        self.b = Bridge(self.mod)
        self.s = self.b.run("state", {})[0]

    def test_combat(self):
        for token in ["p1,p3打击/1@攻6", "p2打击/0", "Strength-2", "ATTACK5×3", "防8", "Calm",
                      "2火药水@", "钢笔尖(8)", "E2/3", "抽弃耗1/0/0"]:
            self.assertIn(token, self.s)
        for token in ["uuid", "hidden", "secret", "other"]:
            self.assertNotIn(token, self.s)

    def test_commands(self):
        cmd, args = parse("p3@1 p1@1 end")
        self.assertEqual(cmd, "execute_actions")
        self.assertEqual(args["actions"], [dict(action="play_card", card_index=3, target_index=1),
                                          dict(action="play_card", card_index=1, target_index=1),
                                          dict(action="end_turn")])
        self.assertEqual(parse("c3"), ("choose", dict(choice_index=3)))
        self.assertEqual(parse("start silent 3 abc")[1], dict(character="SILENT", ascension=3, seed="ABC"))
        self.assertEqual(parse("drop2,3")[1]["actions"][0]["drop"], [2, 3])
        self.assertEqual(parse("use2@1")[1]["actions"][0]["potion_slot"], 2)

    def test_delta_and_recovery(self):
        old = sample()
        old["relics"].append(dict(name="燃烧之血"))
        new = copy.deepcopy(old)
        new["floor"] += 1
        new["relics"][0]["counter"] += 1
        text = compact.render(new, old)
        self.assertIn("遗物变化 钢笔尖(9)", text)
        self.assertIn("F5 COMBAT HP63/75 金89", text)
        self.assertNotIn("燃烧之血", text)
        self.assertNotIn("火药水", text)
        self.assertIn("火药水", compact.render(new))
        new["act"] = 2
        self.assertIn("燃烧之血", compact.render(new, old))
        new.pop("act")
        new["relics"].pop(0)
        self.assertIn("遗物 燃烧之血", compact.render(new, old))

    def test_noncombat_preflight(self):
        g = self.mod.g
        g.pop("combat_state")
        g.update(room_phase="COMPLETE", screen_type="MAP",
                 choice_list=["(x=2, y=1) Enemy", "(x=5, y=1) Flaming elite"])
        self.assertIn("c2 (5,1)Flaming elite", self.b.run("state", {})[0])
        with patch.object(self.mod, "call", wraps=self.mod.call) as call:
            self.assertEqual(self.b.ready(), self.b.last)
            self.assertEqual(call.call_count, 2)
            self.assertEqual(call.call_args_list[0].kwargs["include"], ["player", "potions", "relics"])
        self.assertIsNone(self.b.with_screen(dict(g, gold=g["gold"] + 1)))

    def test_card_queries(self):
        mock = Mock(return_value={"cards": [{"name": "打击"}]})
        with patch.object(self.mod, "call", mock):
            self.assertIn("打击", self.b.detail("card p1,p3,Strike_R"))
            mock.assert_called_once_with("get_card_info", card_ids=["Strike_R"])
        with self.assertRaises(ValueError):
            self.b.detail("card c1")
        self.b.last = dict(screen_type="CARD_REWARD", screen_state=dict(cards=[dict(id="Bash")]))
        self.assertEqual(self.b.card_id("c1"), "Bash")
        with self.assertRaises(ValueError):
            self.b.card_id("c2")

    @patch("server.time.sleep")
    def test_poll_delay_bounded(self, sleep):
        self.mod.status = [dict(in_game=True, ready_for_command=False)] * 10
        self.b.ready(after="execute_actions")
        delays = [c.args[0] for c in sleep.call_args_list]
        self.assertEqual(len(delays), 10)
        self.assertLess(delays[0], delays[-1])
        self.assertLessEqual(max(delays), .35)

    def test_combat_selection(self):
        self.mod.g.update(screen_type="HAND_SELECT", screen_state=dict(max_cards=1),
                          choice_list=["打击", "打击", "打击"], proceed_button="confirm")
        text, _ = self.b.run("state", {})
        self.assertIn("选1", text)
        self.assertIn("confirm", text)
        self.assertIn("p1,p3打击", text)
        self.assertNotIn("c2 打击", text)

    def test_full_state_after_menu(self):
        self.assertIn("钢笔尖", compact.render(sample(), {"screen_type": "MAIN_MENU"}))
        self.assertEqual("MAIN_MENU continue", compact.render(
            dict(screen_type="MAIN_MENU", available_commands=["continue", "abandon"]), sample()))

    def test_no_invalid_writes(self):
        for cmd in ("", "end p1", "p0", "c0", "abandon", "c1", "p5", "drop2,2", "p1@3", "continue",
                    "start WATCHER", "discard3", "discard1@1", "p1 nonexistent"):
            with self.subTest(cmd=cmd), self.assertRaises(ValueError):
                self.b.act(cmd)
        self.assertFalse(self.mod.writes)

    @patch("server.time.sleep")
    def test_wait_local_and_refresh(self, sleep):
        self.mod.status = [dict(in_game=True, ready_for_command=False)]
        text, error = self.b.act("end")
        self.assertFalse(error)
        self.assertIn("T3", text)
        self.assertNotIn("钢笔尖", text)
        self.assertIn("钢笔尖", self.b.run("state", {})[0])
        self.assertEqual(len(self.mod.writes), 1)

    def test_no_stale_action(self):
        self.mod.g["current_hp"] = 5
        text, error = self.b.act("end")
        self.assertTrue(error)
        self.assertIn("HP5/", text)
        self.assertFalse(self.mod.writes)

    def test_no_retry(self):
        self.mod.result = GameError("timeout")
        self.assertTrue(self.b.act("p1@1")[1])
        self.assertTrue(self.b.act("p1@1")[1])
        self.assertEqual(len(self.mod.writes), 1)

    @patch("server.time.sleep")
    def test_partial(self, _):
        self.mod.result = "OK 1/2 (screen changed)"
        text, error = self.b.act("p1@1 end")
        self.assertTrue(error)
        self.assertIn("1/2", text)
        self.assertEqual(len(self.mod.writes), 1)

    def test_choices(self):
        g = self.mod.g
        g.pop("combat_state")
        g.update(screen_type="EVENT", room_phase="EVENT", choice_list=["实际选项"],
                 screen_state=dict(options=[dict(text="禁用", disabled=True), dict(choice_index=0, text="实际选项")]))
        text = self.b.run("state", {})[0]
        self.assertIn("c1 实际选项", text)
        self.assertNotIn("禁用", text)
        g.update(screen_type="GRID", choice_list=["打击", "打击"])
        validate(*parse("c2"), g)
        with self.assertRaises(ValueError):
            validate(*parse("c1 c2"), g)

    def test_pages(self):
        self.mod.g["screen_state"] = dict(body_text="甲" * 2600, cards=[dict(uuid="secret")])
        first, _ = self.b.run("detail", dict(query="screen"))
        self.assertLess(len(first), 1220)
        self.assertIn("detail more", first)
        total = first + self.b.run("detail", dict(query="more"))[0] + self.b.run("detail", dict(query="more"))[0]
        self.assertEqual(total.count("甲"), 2600)
        self.assertNotIn("secret", total)

    def test_map_and_card(self):
        self.assertIn("2M>1,3", compact.map_text([dict(x=2, y=0, symbol="M",
                      children=[dict(x=1, y=1), dict(x=3, y=1)])]))
        self.assertEqual(compact.info(dict(name="X", cost=1, description="!D!", base_damage=3,
                         upgraded=dict(name="X+", base_damage=5))), "X/1 3 → X+/1 5")
        self.assertEqual(compact.info(dict(name="收集", cost=-1, description="抽 2 张牌。")), "收集/X 抽2")
        self.assertEqual(compact.info(dict(name="进阶之灾", cost=-2, description="不能被打出 。")), "进阶之灾/- 不能打")

    def test_short_text(self):
        self.assertEqual(compact.short_text("造成 5 点伤害。 每当目标敌人受到攻击时，你获得 2 点格挡。 消耗 。"),
                         "攻5; 目标被攻时,防2; 耗")
        self.assertEqual(compact.short_text("造成 3 点伤害 3 次。 进入 愤怒 。 将这张牌放入你的抽牌堆。"),
                         "攻3×3; →怒; 回抽牌堆")
        self.assertEqual(compact.short_text("获得 4 点格挡。 获得 2 点真言 。"), "防4; 真言2")
        raw = "造成 5 点伤害。 每当目标敌人受到攻击时，你获得 2 点格挡。 消耗 。"
        text = compact.info(dict(name="以手拒之", cost=1, description=raw,
                                 upgraded=dict(name="以手拒之+", cost=1, description=raw.replace("5", "7").replace("2", "3"))))
        self.assertEqual(text, "以手拒之/1 攻5; 目标被攻时,防2; 耗 → 以手拒之+/1 攻7; 目标被攻时,防3; 耗")

    def test_global_rules(self):
        cases = {
            "对所有敌人造成 8 点伤害。 给予所有敌人 2 层 虚弱 。": "群攻8; 群给虚弱2",
            "抽 2 张牌。 NL 丢弃 1 张牌。": "抽2; 弃1",
            "如果目标敌人的生命值小于等于 2 点， NL 则将其生命值变为0。": "若目标敌人生命≤2点,其生命→0",
            "进入 神格 。 NL 在下回合死亡。 NL 消耗 。": "→神; 下回合死亡; 耗",
            "给予所有敌人 2 层 中毒 和 2 层 虚弱 。": "群给毒2和虚弱2",
            "将一张 *平安 加入你的手牌。": "平安到手",
            "造成 3 点伤害X次。": "攻3×X",
            "造成 4 点伤害两次。": "攻4×2",
            "获得 2 点 真言 。": "真言2",
            "对所有敌人造成 4 点伤害，给予1层 易伤 。": "群攻4,易伤1",
            "每当你转换 姿态 时，获得 2 点 格挡 。": "每换姿时,防2",
            "随机给予敌人3层 中毒 2 次。": "随机毒3×2",
            "获得 [R] [R] 。 NL 抽 2 张牌。": "能+2; 抽2",
            "在你的抽牌堆中加入 3 张随机技能牌。": "3张随机技牌入抽牌堆",
            "造成 8 点伤害.你获得 5 点格挡。": "攻8; 防5",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(compact.short_text(raw), want)
        # 排版空格增减不影响压缩结果（用户关心的“描述词变一点”）
        for raw in ("获得 4 点 格挡 。", "获得4点格挡。", "获得 4点 格挡。"):
            self.assertEqual(compact.short_text(raw), "防4")
        self.assertEqual(compact.describe(dict(description="造成 !D! 点伤害。", base_damage=9)), "攻9")
        self.assertEqual(compact.describe(dict(description="抽 !M! 张牌。", base_magic_number=2)), "抽2")

    def test_full_corpus(self):
        path = Path(__file__).with_name("data") / "results" / "cards_zh.json"
        cards = json.loads(path.read_text(encoding="utf-8"))["cards"]
        self.assertEqual(len(cards), 370)
        self.assertEqual(sum(c["character"] == "WATCHER" for c in cards), 75)
        texts = [c[k] for c in cards for k in ("desc", "desc_up") if c[k]]
        out = [compact.short_text(t) for t in texts]
        self.assertEqual(len(texts), 740)
        self.assertLessEqual(sum(map(len, out)) / sum(map(len, texts)), .43)
        self.assertLessEqual(max(map(len, out)), 30)
        leftovers = re.compile(r"获得\s*\d+\s*[点层]|造成\s*\d+\s*点|抽\s*\d+\s*张|丢弃\s*\d|丢弃全手牌|给予|这张牌|你的|耗能(?:变为|降低|减少|增加|就)|保留|回合开始时|回合结束时|对所有敌人")
        self.assertEqual([s for s in out if leftovers.search(s)], [])
        # 占位符必须已全部换成真实数值
        self.assertEqual([c["id"] for c in cards if "!" in c["desc"] or "!" in c["desc_up"]], [])
        by_name = {c["name"]: c for c in cards}
        self.assertEqual(compact.short_text(by_name["审判"]["desc"]), "若目标敌人生命≤30点,其生命→0")
        self.assertEqual(compact.short_text(by_name["审判"]["desc_up"]), "若目标敌人生命≤40点,其生命→0")
        self.assertEqual(compact.short_text(by_name["以手拒之"]["desc"]), "攻5; 目标被攻时,防2; 耗")
        self.assertEqual(compact.short_text(by_name["发泄"]["desc"]), "攻3×3; →怒; 回抽牌堆")
        self.assertEqual(compact.short_text(by_name["结末"]["desc"]), "群攻12; 结束回合")

    def test_corpus_values(self):
        """抽查数值与游戏内一致（源码 baseXxx + upgradeXxx），且每张卡都有升级后描述。"""
        path = Path(__file__).with_name("data") / "results" / "cards_zh.json"
        cards = {c["id"]: c for c in json.loads(path.read_text(encoding="utf-8"))["cards"]}
        self.assertEqual([k for k, c in cards.items() if not c["desc_up"]], [])
        want = {
            # id: (字段, 基础, 升级)
            "Judgement": ("magic", 30, 40),
            "Bash": ("damage", 8, 10),
            "Halt": ("magic", 9, 14),
            "Halt_blk": ("block", 3, 4),
            "Wish": ("magic", 25, 30),
            "Eruption": ("damage", 9, 9),
            "Tantrum": ("magic", 3, 4),
            "Searing Blow": ("damage", 12, 16),
            "Shiv": ("damage", 4, 6),
            "Genetic Algorithm": ("magic", 2, 3),
        }
        for key, (field, base, up) in want.items():
            c = cards[key.split("_")[0]]["values"]
            self.assertEqual((c[field], c[field + "_up"]), (base, up), key)
        self.assertEqual((cards["Eruption"]["cost"], cards["Eruption"]["cost_up"]), (2, 1))
        self.assertEqual((cards["Body Slam"]["cost"], cards["Body Slam"]["cost_up"]), (1, 0))
        self.assertIn("小于等于 30 点", cards["Judgement"]["desc"])
        self.assertIn("小于等于 40 点", cards["Judgement"]["desc_up"])
        self.assertIn("9 点额外", cards["Halt"]["desc"])
        self.assertIn("14 点额外", cards["Halt"]["desc_up"])
        # 升级描述以源码为准：本地化里 8 张陈旧升级文案 + Grand Finale 的 cantUseText + Body Slam 的追加文本都不用
        self.assertNotIn("洞见+", cards["Pray"]["desc_up"])
        self.assertIn("60 点", cards["Grand Finale"]["desc_up"])
        self.assertIn("消耗", cards["Double Energy"]["desc_up"])
        self.assertEqual(compact.short_text(cards["Body Slam"]["desc_up"]), "攻=当前格挡")
        self.assertIn("2 点 力量", cards["Rupture"]["desc_up"])
        self.assertEqual(compact.short_text(cards["Chrysalis"]["desc_up"]), "5张随机技牌入抽牌堆; 其在本场费0; 耗")
        # 措辞可读性回归（只改措辞，不改语义与数字）
        self.assertEqual(compact.short_text(cards["ConjureBlade"]["desc_up"]), "X+1张灭除之刃入抽牌堆; 耗")
        self.assertEqual(compact.short_text(cards["Sadistic Nature"]["desc"]), "每对1名敌人造成负面状态,使其受伤5")
        self.assertEqual(compact.short_text(cards["Panache"]["desc"]), "本回合每打出5张牌,就群攻10")
        self.assertEqual(compact.short_text(cards["Panache"]["desc_up"]), "本回合每打出5张牌,就群攻14")
        self.assertEqual(compact.short_text(cards["Melter"]["desc"]), "清1名敌人格挡; 攻10")

    def test_shop_choice_text(self):
        self.assertEqual(compact.choice_text("[结末] Cost: 1 ATTACK (81 gold)"), "结末/1攻 81金")
        self.assertEqual(compact.choice_text("add potion: [瓶装奇迹] 增加 2 张 奇迹 到你的手牌。(48 gold)"),
                         "药 瓶装奇迹 增加 2 张 奇迹 到你的手牌。48金")

    def test_card_hand_query(self):
        mock = Mock(return_value={"cards": [{"name": "打击"}]})
        with patch.object(self.mod, "call", mock):
            self.assertIn("打击", self.b.detail("card hand"))
            mock.assert_called_once_with("get_card_info", card_ids=["Strike_R"])

    def test_reward_short(self):
        g = self.mod.g
        g.pop("combat_state")
        g.update(screen_type="CARD_REWARD", room_phase="COMPLETE",
                 choice_list=["审判", "化拳为空", "研习+"], can_cancel=True,
                 screen_state=dict(cards=[dict(id="Judgement", name="审判", cost=1),
                                          dict(id="EmptyFist", name="化拳为空", cost=1),
                                          dict(id="Study", name="研习+", cost=1)]))
        text = self.b.run("state", {})[0]
        self.assertIn("c1 审判/1 攻3", text)
        self.assertIn("c2 化拳为空/1 攻3", text)
        self.assertIn("c3 研习+/1 攻5", text)
        self.assertEqual(self.mod.writes, [])
        self.assertNotIn("short", self.b.last["screen_state"]["cards"][0])

    def test_rpc(self):
        msg = dict(id=1, jsonrpc="2.0", method="tools/list")
        self.assertEqual(len(dispatch(self.b, msg)["result"]["tools"]), 3)
        self.assertIsNone(dispatch(self.b, dict(method="notifications/initialized")))
        msg.update(method="tools/call", params=dict(name="act", arguments=dict(steps="p1 error")))
        self.assertTrue(dispatch(self.b, msg)["result"]["isError"])
        self.assertFalse(self.mod.writes)


if __name__ == "__main__":
    unittest.main()
