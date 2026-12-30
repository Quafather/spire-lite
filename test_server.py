"""Offline regression tests. No game, network or third-party packages required."""
import copy
import unittest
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

    def test_rpc(self):
        msg = dict(id=1, jsonrpc="2.0", method="tools/list")
        self.assertEqual(len(dispatch(self.b, msg)["result"]["tools"]), 3)
        self.assertIsNone(dispatch(self.b, dict(method="notifications/initialized")))
        msg.update(method="tools/call", params=dict(name="act", arguments=dict(steps="p1 error")))
        self.assertTrue(dispatch(self.b, msg)["result"]["isError"])
        self.assertFalse(self.mod.writes)


if __name__ == "__main__":
    unittest.main()
