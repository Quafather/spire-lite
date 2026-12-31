"""A local stdio MCP server for MCPTheSpire 1.0.2. Python 3.10+, standard library only."""
import http.client
import json
import os
import re
import sys
import time
from pathlib import Path

import compact


def tool(name, desc, param=None):
    props = {param: {"type": "string"}} if param else {}
    return dict(name=name, description=desc, inputSchema=dict(
        type="object", properties=props, required=list(props), additionalProperties=False),
        annotations=dict(readOnlyHint=name != "act", openWorldHint=False))


TOOLS = [
    tool("state", "杀戮尖塔1。首次/恢复时读当前决策。p手牌/费用，同牌并列编号，@需目标 !不可用 M效果数 耗消耗。编号从1起。"
         "选牌奖励附压缩卡面(攻N 防N 抽N →怒 →静 耗)。"),
    tool("act", "批量执行并等到下一决策，返回新状态，省略未变的楼层、物品等。"
         "例 p1@2 p3 end（批内手牌用初始编号，敌人按当时存活顺序，击杀或抽牌后宜分批）。"
         "c2选项，use1@2药，discard1弃药，drop1,3或keep2选手牌，proceed/skip/confirm/cancel。"
         "菜单 continue 或 start IRONCLAD|SILENT|DEFECT|WATCHER [进阶] [种子]。save存档退出。", "steps"),
    tool("detail", "按需查 deck、piles、map、screen、ids、card p1、card hand(整手压缩卡面)、card c1、relic Burning Blood、more续页。多项用逗号，卡面已压缩。", "query"),
]


class GameError(Exception):
    pass


def port():
    if "SPIRE_PORT" in os.environ:
        return int(os.environ["SPIRE_PORT"])
    config = Path(os.getenv("LOCALAPPDATA", ".")) / "ModTheSpire/MCPTheSpire/config.properties"
    if config.exists():
        m = re.search(r"(?m)^\s*port\s*[:=]\s*(\d+)", config.read_text(encoding="latin1"))
        if m:
            return int(m[1])
    return 8080


class Mod:
    def __init__(self):
        self.port = port()
        self.seq = 0

    def call(self, name, **args):
        self.seq += 1
        payload = dict(jsonrpc="2.0", id=self.seq, method="tools/call", params=dict(name=name, arguments=args))
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4 if name.startswith("get_") else 33)
        try:
            conn.request("POST", "/mcp", json.dumps(payload).encode(), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise GameError(f"MCP HTTP {response.status}")
            body = json.loads(response.read())
            if body.get("id") != self.seq or "error" in body:
                raise GameError(body.get("error", {}).get("message", "MCP 响应编号不匹配"))
            result = body["result"]
            text = result["content"][0]["text"]
            if result.get("isError"):
                raise GameError(text)
            return json.loads(text) if name.startswith("get_") else text
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError) as exc:
            raise GameError(f"无法读取 127.0.0.1:{self.port}/mcp，检查 ModTheSpire、BaseMod 和 MCPTheSpire。"
                            f"({type(exc).__name__})") from exc
        finally:
            conn.close()


def parse(steps):
    words = steps.strip().split()
    if not words or len(words) > 16:
        raise ValueError("每批 1–16 步")
    if words == ["continue"] or words == ["save"]:
        return words[0] + "_game", {}
    if words[0] == "start":
        if not 2 <= len(words) <= 4 or words[1].upper() not in ("IRONCLAD", "SILENT", "DEFECT", "WATCHER"):
            raise ValueError("start 角色 [进阶] [种子]")
        args = dict(character=words[1].upper(), ascension=int(words[2]) if len(words) > 2 else 0)
        if not 0 <= args["ascension"] <= 20:
            raise ValueError("进阶 0–20")
        if len(words) == 4:
            if not re.fullmatch("[A-Za-z0-9]{1,13}", words[3]):
                raise ValueError("种子应为 1–13 位字母数字")
            args["seed"] = words[3].upper()
        return "start_game", args
    actions = []
    for i, w in enumerate(words):
        if w in ("end", "proceed", "skip", "confirm", "cancel"):
            if i != len(words) - 1:
                raise ValueError(w + " 必须在最后")
            a = dict(action="end_turn" if w == "end" else w)
        elif m := re.fullmatch(r"(p|use|discard|c)([1-9]\d?)(?:@([1-9]\d?))?", w):
            op, n, target = m.groups()
            command, key = {"p": ("play_card", "card_index"), "use": ("use_potion", "potion_slot"),
                            "discard": ("discard_potion", "potion_slot"), "c": ("choose", "choice_index")}[op]
            a = {"action": command, key: int(n)}
            if target:
                if op not in ("p", "use"):
                    raise ValueError("只有出牌和使用药水可带目标")
                a["target_index"] = int(target)
        elif m := re.fullmatch(r"(drop|keep)([1-9]\d?(?:,[1-9]\d?)*)", w):
            nums = list(map(int, m[2].split(",")))
            if len(words) != 1 or len(set(nums)) != len(nums):
                raise ValueError("手牌选择请单独执行，编号不能重复")
            a = {"action": "select_cards", m[1]: nums}
        else:
            raise ValueError("未知步骤 " + w)
        actions.append(a)
    # The upstream batch remaps choices by label, breaking duplicate-name grids.
    if len(actions) == 1 and actions[0]["action"] == "choose":
        return "choose", {"choice_index": actions[0]["choice_index"]}
    return "execute_actions", {"actions": actions}


def validate(name, args, g):
    if name in ("start_game", "continue_game"):
        if name.split("_")[0] not in g.get("available_commands", []):
            raise ValueError("菜单不允许该操作，已有存档时请 continue")
        return
    if g["screen_type"] == "MAIN_MENU":
        raise ValueError("当前在菜单")
    choices = g.get("choice_list", [])
    if name == "choose" and args["choice_index"] > len(choices):
        raise ValueError("选项越界")
    c = g.get("combat_state", {})
    hand = c.get("hand", [])
    for a in args.get("actions", []):
        op = a["action"]
        if op == "choose":
            if g["screen_type"] != "COMBAT_REWARD" or len(set(choices)) != len(choices):
                raise ValueError("跨界面或同名选项请逐个执行 cN")
            if a["choice_index"] > len(choices):
                raise ValueError("选项越界")
        if op in ("play_card", "end_turn") and (not c or g["screen_type"] != "NONE" or g.get("is_screen_up")):
            raise ValueError("当前不能出牌或结束回合")
        if op == "select_cards":
            if g["screen_type"] != "HAND_SELECT" or max(a.get("drop") or a.get("keep")) > len(hand):
                raise ValueError("请在 HAND_SELECT 使用当前手牌号")
        if op == "play_card":
            if a["card_index"] > len(hand):
                raise ValueError("手牌越界")
            if hand[a["card_index"] - 1].get("has_target") and "target_index" not in a and len(c["monsters"]) != 1:
                raise ValueError("缺少目标 @N")
        if a.get("target_index", 0) > len(c.get("monsters", [])):
            raise ValueError("敌人越界")
        if a.get("potion_slot", 0) > len(g.get("potions", [])):
            raise ValueError("药水越界")


class Bridge:
    def __init__(self, mod):
        self.mod = mod
        self.last = None
        self.rest = ""

    def ready(self, after=None, timeout=9):
        deadline = time.monotonic() + timeout
        inventory = ["player", "potions", "relics"]
        # Preflight outside combat can combine the ready check with inventory.
        # While animating, keep probes tiny and avoid reading mutable card groups.
        preflight = not after and self.last and "floor" in self.last and not self.last.get("combat_state")
        sections = inventory if preflight else ["status"]
        delay = .15
        while True:
            probe = self.mod.call("get_game_state", include=sections)
            phase = probe.get("game_state", {})
            menu = not probe["in_game"]
            changing = (after in ("start_game", "continue_game") and menu) or (after == "save_game" and not menu)
            if probe.get("ready_for_command") and not changing:
                if menu:
                    g = self.mod.call("get_screen_state")
                    if not g["in_game"] and g["ready_for_command"]:
                        return g
                elif phase.get("room_phase") == "COMBAT" and phase.get("screen_type") != "GAME_OVER":
                    data = self.mod.call("get_game_state", include=inventory + ["screen", "combat"])
                    g = data.get("game_state", {})
                    if data.get("ready_for_command") and g.get("combat_state"):
                        c = g.get("combat_state")
                        if g["screen_type"] == "NONE":
                            if not any(m.get("intent") == "DEBUG" for m in c["monsters"]):
                                return g
                        else:
                            merged = self.with_screen(g)
                            if merged:
                                return merged
                else:
                    # Noncombat choices, descriptions and buttons all come from a single
                    # get_screen_state. Do not serialize the shop/grid/event twice.
                    data = probe if sections == inventory else self.mod.call("get_game_state", include=inventory)
                    g = data.get("game_state", {})
                    if data.get("ready_for_command") and g:
                        if g.get("screen_type") == "GAME_OVER":
                            return dict(g, can_proceed=True)
                        if g.get("room_phase") != "COMBAT":
                            merged = self.with_screen(g)
                            if merged:
                                return merged
            if time.monotonic() >= deadline:
                raise GameError("等待超时，请稍后读 state，勿重复提交动作")
            sections = ["status"]
            time.sleep(delay)
            delay = min(.35, delay + .05)

    def with_screen(self, g):
        s = self.mod.call("get_screen_state")
        shared = ("screen_type", "floor", "room_phase", "current_hp", "max_hp", "gold")
        if not s.get("ready_for_command") or not s.get("in_game") or any(s.get(k) != g.get(k) for k in shared):
            return None
        if "combat_state" in g and s.get("choice_list") != g.get("choice_list"):
            return None
        fields = ("choice_list", "screen_name", "is_screen_up", "room_type", "screen_state",
                  "can_proceed", "can_cancel", "proceed_button", "cancel_button")
        return {**g, **{k: s[k] for k in fields if k in s}}

    def enrich(self, g):
        """CARD_REWARD 画面补上压缩卡面，省去额外一次 detail card 调用。"""
        if g.get("screen_type") != "CARD_REWARD":
            return g
        cards = (g.get("screen_state") or {}).get("cards") or []
        ids = list(dict.fromkeys(c.get("id") for c in cards if c.get("id")))
        if not ids:
            return g
        try:
            infos = {x.get("id"): x for x in self.mod.call("get_card_info", card_ids=ids).get("cards", [])}
        except Exception:
            return g
        out = []
        for c in cards:
            d = infos.get(c.get("id"))
            if not d:
                out.append(c)
                continue
            if str(c.get("name", "")).endswith("+") and d.get("upgraded"):
                d = {**d, **d["upgraded"]}
            s = compact.describe(d)
            out.append(dict(c, short=s) if s else c)
        return {**g, "screen_state": {**g["screen_state"], "cards": out}}

    def show(self, g, full=False):
        text = compact.render(self.enrich(g), None if full else self.last)
        self.last = g
        return text

    def act(self, steps):
        name, args = parse(steps)
        current = self.ready()
        if self.last is None or current != self.last:
            return "未执行，先核对当前状态\n" + self.show(current, True), True
        validate(name, args, current)
        try:
            result = self.mod.call(name, **args)
        except GameError as exc:
            self.last = None
            return "可能已部分执行，先读 state，勿重放。" + str(exc)[:220], True
        try:
            time.sleep(.15)
            g = self.ready(after=name)
            text = self.show(g, full=(name == "execute_actions" and result != "OK"))
        except Exception as exc:
            self.last = None
            return f"{result[:120]}，动作已提交，先读 state，勿重放。{str(exc)[:160]}", True
        if name == "execute_actions" and result != "OK":
            return result[:180] + "\n" + text, True
        return text, False

    def card_id(self, token):
        m = re.fullmatch(r"([pc])([1-9]\d?)", token)
        if not m:
            return token
        # Indices refer to the last decision shown to the model, just like act.
        last = self.last or {}
        if m[1] == "p":
            cards = last.get("combat_state", {}).get("hand", [])
        elif last.get("screen_type") == "CARD_REWARD":
            cards = last.get("screen_state", {}).get("cards", [])
        else:
            cards = []
        index = int(m[2]) - 1
        if index >= len(cards) or not cards[index].get("id"):
            raise ValueError("请先读 state，pN 为手牌，cN 仅限选牌奖励")
        return cards[index]["id"]

    def detail(self, query):
        key, _, value = query.strip().partition(" ")
        if key == "more":
            return self.rest or "没有续页"
        if key in ("card", "relic"):
            limit = 8
            if key == "card" and value.strip() == "hand":
                hand = (self.last or {}).get("combat_state", {}).get("hand", [])
                if not hand:
                    raise ValueError("当前没有手牌")
                value = ",".join(f"p{i}" for i in range(1, len(hand) + 1))
                limit = 10
            ids = [v.strip() for v in value.split(",") if v.strip()]
            if not 1 <= len(ids) <= limit:
                raise ValueError(f"请给出 1–{limit} 个 ID")
            if key == "card":
                ids = list(dict.fromkeys(map(self.card_id, ids)))
            items = self.mod.call(f"get_{key}_info", **{key + "_ids": ids})[key + "s"]
            return "\n".join(map(compact.info, items))
        sections = {"piles": ["combat"], "map": ["map"], "deck": ["deck"],
                    "ids": ["deck", "screen", "relics", "combat"], "screen": ["screen"]}
        if key not in sections:
            raise ValueError("可查 deck piles map screen ids card relic more")
        data = self.mod.call("get_game_state", include=sections[key])
        if not data.get("ready_for_command") or not data.get("in_game"):
            raise GameError("当前不可查，请读 state")
        g = data["game_state"]
        if key == "deck":
            return f"{len(g['deck'])}张 " + compact.counted(g["deck"])
        if key == "piles":
            c = g.get("combat_state", {})
            return "\n".join(k + " " + compact.counted(c.get(k + "_pile", [])) for k in ("draw", "discard", "exhaust"))
        if key == "map":
            return compact.map_text(g["map"])
        if key == "ids":
            return compact.ids(g)
        return screen_detail(g.get("screen_state", {}))

    def run(self, name, args):
        spec = next((x for x in TOOLS if x["name"] == name), None)
        if (not spec or not isinstance(args, dict) or set(args) != set(spec["inputSchema"]["required"])
                or any(not isinstance(v, str) or len(v) > 512 for v in args.values())):
            raise ValueError("工具名或参数错误")
        error = False
        if name == "state":
            text = self.show(self.ready(), True)
        elif name == "act":
            text, error = self.act(args["steps"])
        else:
            text = self.detail(args["query"])
        self.rest = text[1200:]
        return text[:1200] + ("\n… detail more" if self.rest else ""), error


def screen_detail(obj):
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k != "uuid"}
        if isinstance(x, list):
            return list(map(strip, x))
        return x
    return json.dumps(strip(obj), ensure_ascii=False, separators=(",", ":"))


def dispatch(bridge, msg):
    if not isinstance(msg, dict):
        return dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="Invalid Request"))
    if "id" not in msg:
        return None
    reply = dict(jsonrpc="2.0", id=msg["id"])
    method, params = msg.get("method"), msg.get("params") or {}
    if not isinstance(params, dict):
        return dict(reply, error=dict(code=-32602, message="Invalid params"))
    if method == "initialize":
        supported = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
        version = params.get("protocolVersion")
        result = dict(protocolVersion=version if version in supported else supported[-1],
                      serverInfo=dict(name="spire-lite", version="1.1.0"), capabilities={"tools": {}})
    elif method == "tools/list":
        result = dict(tools=TOOLS)
    elif method == "ping":
        result = {}
    elif method == "tools/call":
        try:
            text, error = bridge.run(params.get("name"), params.get("arguments", {}))
        except Exception as exc:
            text, error = str(exc)[:240] or type(exc).__name__, True
        result = dict(content=[dict(type="text", text=text)], isError=error)
    else:
        return dict(reply, error=dict(code=-32601, message="Method not found"))
    return dict(reply, result=result)


if __name__ == "__main__":
    bridge = Bridge(Mod())
    for line in sys.stdin.buffer:
        try:
            reply = dispatch(bridge, json.loads(line))
        except ValueError:
            reply = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
        if reply is not None:
            print(json.dumps(reply, separators=(",", ":")), flush=True)
