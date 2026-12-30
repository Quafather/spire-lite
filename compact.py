"""Compact, index-preserving views of MCPTheSpire 1.0.2 data."""
from collections import Counter, defaultdict
import re


def clean(text):
    return " ".join(re.sub(r"#[rgbypk]| NL ", " ", str(text)).split())


def name(item):
    return item.get("name") or item.get("id") or "?"


def card(c, live=True):
    s = name(c) + "/" + str({-1: "X", -2: "-"}.get(c.get("cost"), c.get("cost", "?")))
    if c.get("has_target"):
        s += "@"
    if live and c.get("is_playable") is False:
        s += "!"
    for key, symbol in (("damage", "攻"), ("block", "防"), ("magic_number", "M"),
                        ("draw", "抽"), ("discard", "弃"), ("heal", "疗"), ("misc", "misc")):
        if c.get(key):
            s += symbol + str(c[key])
    return s + ("耗" if c.get("exhausts") else "")


def relic(r):
    return name(r) + (f"({r['counter']})" if "counter" in r else "")


def inventory(g):
    rs = [relic(r) for r in g.get("relics", [])]
    slots = g.get("potions", [])
    ps = [f"{i}{name(p)}" + ("@" if p.get("requires_target") else "")
          + ("" if p.get("can_use") else "!") + ("" if p.get("can_discard") else "锁")
          for i, p in enumerate(slots, 1) if not p.get("is_empty")]
    return (f"{g.get('class','')} A{g.get('ascension_level',0)} Boss {g.get('act_boss','?')}",
            "遗物 " + (" ".join(rs) or "-"),
            f"药{len(ps)}/{len(slots)} " + " ".join(ps))


def inventory_lines(g, prev):
    current = inventory(g)
    if not prev:
        return [s.rstrip() for s in current]
    old = inventory(prev)
    lines = []
    for i, line in enumerate(current):
        if old[i] == line:
            continue
        if i == 1:
            before, now = prev.get("relics", []), g.get("relics", [])
            if [x.get("id", name(x)) for x in before] == [x.get("id", name(x)) for x in now]:
                changes = [relic(y) if "counter" in y else name(y) + "(无计数)"
                           for x, y in zip(before, now) if relic(x) != relic(y)]
                if len(changes) < len(now):
                    line = "遗物变化 " + " ".join(changes)
        lines.append(line.rstrip())
    return lines


def effects(unit):
    out = []
    if unit.get("block"):
        out.append(f"防{unit['block']}")
    if unit.get("stance"):
        out.append(unit["stance"])
    for power in unit.get("powers", []):
        s = power["id"] + str(power.get("amount", ""))
        if power.get("card"):
            s += "(" + name(power["card"]) + ")"
        for key in ("damage", "misc"):
            if key in power:
                s += f" {key}={power[key]}"
        if power.get("just_applied"):
            s += "*"
        out.append(s)
    for orb in unit.get("orbs", []):
        out.append(orb.get("id") or "空")
        if "passive" in orb or "evoke" in orb:
            out[-1] += f"({orb.get('passive',0)}/{orb.get('evoke',0)})"
    return "".join(" " + x for x in out)


def combat(c):
    p = c["player"]
    piles = [len(c.get(k + "_pile", [])) for k in ("draw", "discard", "exhaust")]
    out = [f"T{c['turn']} E{p['current_energy']}/{p['max_energy']}" + effects(p)
           + " 抽弃耗" + "/".join(map(str, piles))]
    for i, m in enumerate(c.get("monsters", []), 1):
        move = m.get("move", {})
        s = f"@{i}{name(m)} {m['current_hp']}/{m['max_hp']}" + effects(m)
        if m.get("half_dead"):
            s += " 半死"
        s += " " + m.get("intent", "?")
        if "damage" in move:
            s += str(move["damage"])
            if move.get("hits", 1) > 1:
                s += "×" + str(move["hits"])
        out.append(s)
    groups = defaultdict(list)
    for i, x in enumerate(c.get("hand", []), 1):
        groups[card(x)].append(f"p{i}")
    out.append(" ".join(",".join(indices) + label for label, indices in groups.items()) or "空手")
    return out


def render(g, previous=None):
    st = g["screen_type"]
    if st == "MAIN_MENU":
        cmds = g.get("available_commands", [])
        return "MAIN_MENU " + " ".join(k for k in cmds if k in ("start", "continue"))
    c = g.get("combat_state")
    label = ("COMBAT" if c else g.get("screen_name", st)) if st == "NONE" else st
    prev = previous or {}
    if "floor" not in prev or any(prev.get(k) != g.get(k) for k in ("seed", "class", "act", "ascension_level")):
        prev = {}
    new_floor = g["floor"] != prev.get("floor")
    header = []
    if new_floor:
        header.append(f"F{g['floor']}")
    if new_floor or not c or st != "NONE" or prev.get("screen_type") != st or not prev.get("combat_state"):
        header.append(label)
    if new_floor or c or any(g[k] != prev.get(k) for k in ("current_hp", "max_hp")):
        header.append(f"HP{g['current_hp']}/{g['max_hp']}")
    if new_floor or g["gold"] != prev.get("gold") or st == "SHOP_SCREEN":
        header.append(f"金{g['gold']}")
    out = [" ".join(header)]
    if c:
        out.extend(combat(c))
    out.extend(inventory_lines(g, prev))
    ss = g.get("screen_state", {})
    choices = list(g.get("choice_list", []))
    if st == "EVENT" and (new_floor or ss.get("event_id") != prev.get("screen_state", {}).get("event_id")
                          or not ss.get("event_id")):
        out.append(ss.get("event_name") or ss.get("event_id") or "")
    if st == "GAME_OVER":
        if "victory" in ss:
            out.append(("胜利" if ss["victory"] else "失败") + f" score={ss.get('score','?')}")
    if st in ("HAND_SELECT", "GRID"):
        tags = [k for k in ("for_upgrade", "for_transform", "for_purge", "any_number",
                            "can_pick_zero", "confirm_up") if ss.get(k)]
        selected = ss.get("selected_cards", ss.get("selected", []))
        out.append(" ".join([f"选{ss.get('max_cards',ss.get('num_cards','?'))}", *tags,
                             "已选=" + (",".join(map(name, selected)) or "-")]))
        if st == "HAND_SELECT" and c and choices:
            out.append("drop/keep 用上方手牌号")
            choices = []
    if st == "CARD_REWARD":
        for i, item in enumerate(ss.get("cards", [])[:len(choices)]):
            choices[i] = card(item, False)
    if st == "MAP":
        choices = [re.sub(r"^\(x=(-?\d+), y=(-?\d+)\) ", r"(\1,\2)", x) for x in choices]
        node = ss.get("current_node")
        if node and node.get("y", -1) >= 0:
            out.append(f"位置({node['x']},{node['y']})")
    if st == "COMBAT_REWARD":
        choices = [re.sub(r"^(\d+)\(\+0 bonus\) gold$", r"金\1", x) for x in choices]
    if st == "CHEST":
        out.append(ss.get("chest_type", "") + (" 已开" if ss.get("chest_open") else ""))
    # Only choice_list has the correct order and excludes disabled or unaffordable options.
    out.extend(f"c{i} {clean(v)}" for i, v in enumerate(choices, 1))
    if g.get("can_proceed"):
        out.append(g.get("proceed_button", "proceed"))
    if g.get("can_cancel"):
        out.append("skip" if g.get("cancel_button") == "skip" else "cancel")
    return "\n".join(filter(None, out))


def counted(cards):
    return " ".join(k + (f"×{n}" if n > 1 else "") for k, n in Counter(map(name, cards)).items()) or "-"


def map_text(nodes):
    rows = defaultdict(list)
    for n in nodes:
        ys = n["y"]
        targets = [str(t["x"]) if t["y"] == ys + 1 else f"({t['x']},{t['y']})"
                   for t in n.get("children", [])]
        rows[ys].append(f"{n['x']}{n.get('symbol','?')}>{','.join(targets)}")
    return "y | x房间>下一行x\n" + "\n".join(f"{y} | " + " ".join(rows[y]) for y in sorted(rows))


def info(item):
    if "error" in item:
        return item["error"]

    def describe(d):
        s = clean(d.get("description", ""))
        for k, v in (("D", "damage"), ("B", "block"), ("M", "magic_number")):
            if "base_" + v in d:
                s = s.replace("!" + k + "!", str(d["base_" + v]))
        return name(d) + ("/" + str(d["cost"]) if "cost" in d else "") + " " + s

    base = describe(item)
    if item.get("upgraded"):
        base += " → " + describe({**item, **item["upgraded"]})
    return base


def ids(g):
    ss = g.get("screen_state", {})
    groups = [g.get("combat_state", {}).get("hand", []), ss.get("cards", []),
              ss.get("relics", []), g.get("deck", []), g.get("relics", [])]
    return "\n".join(dict.fromkeys(f"{name(x)}={x['id']}" for group in groups for x in group if "id" in x))
