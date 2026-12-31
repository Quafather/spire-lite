"""把官方简中本地化、结构化卡牌表和反编译源码数值合并成一份带真实数值的中文卡面数据
cards_zh.json。

运行： python data/scripts/build_cards.py（先运行 extract_source.py）
输入： raw/zhs_cards.json  raw/eng_cards.json  raw/wiki_cards.json  results/src_numbers.json
输出： results/cards_zh.json

字段说明：
  desc / desc_up  已把 !D!/!B!/!M! 换成真实数值的卡面（升级描述缺失时按官方规则沿用
                  基础文本、套用升级后的数值）
  desc_raw / desc_up_raw  官方简中原文（含占位符）
  values          基础与升级后的 伤害/格挡/magicNumber/费用
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent   # data/scripts
RAW = HERE.parent / "raw"
RESULT = HERE.parent / "results"

# 官方简中把数字写死、升级后不显示新值的个别卡，按源码升级数值补成占位符模板
UP_FIX = {
    # 源码 baseMagicNumber=1，upgradeMagicNumber(1) → 2；简中 DESCRIPTION 写死“获得1点力量”
    "Rupture": "每当你从一张牌中失去生命时，获得 !M! 点 力量 。",
}


def fill(text, vals):
    """把 !D!/!B!/!M! 换成数值；缺值直接报错，避免再出现“审判=2”这种兜底错值。"""
    if not text:
        return ""

    def sub(m):
        v = vals.get(m.group(1))
        if v is None:
            raise ValueError(f"no value for !{m.group(1)}! in: {text[:60]}")
        return str(v)

    return re.sub(r"!(D|B|M)!", sub, text)


def clean_up_text(upd):
    upd = (upd or "").strip()
    if upd.upper().startswith("DEPRECATED"):
        return ""
    return upd


def main():
    wiki = json.loads((RAW / "wiki_cards.json").read_text(encoding="utf-8"))["cards"]
    zhs = json.loads((RAW / "zhs_cards.json").read_text(encoding="utf-8"))
    eng = json.loads((RAW / "eng_cards.json").read_text(encoding="utf-8"))
    src = json.loads((RESULT / "src_numbers.json").read_text(encoding="utf-8"))["cards"]

    cards, skipped, no_src = [], [], []
    for r in wiki:
        gid = r["game_id"]
        z = zhs.get(gid)
        if not z:
            skipped.append(gid)
            continue
        name = z.get("NAME", gid)
        desc = z.get("DESCRIPTION", "")
        base, up = r.get("base") or {}, r.get("upgraded") or {}
        s = src.get(gid) or {}
        if not s:
            no_src.append(gid)
        # 仅当源码 upgrade() 真正切到 UPGRADE_DESCRIPTION 时才用本地化的升级描述；
        # 否则升级后仍是基础文本套升级数值（见根目录 README.md“卡牌语料（data 目录）”）。
        use_up_desc = s.get("upgrade_desc", True) if s else True
        upd = clean_up_text(z.get("UPGRADE_DESCRIPTION")) if use_up_desc else ""
        if gid in UP_FIX:
            upd = UP_FIX[gid]
        if "DEPRECATED" in name.upper() or desc.strip().upper() == "DEPRECATED":
            skipped.append(gid)
            continue
        dmg, blk, mag = s.get("dmg"), s.get("blk"), s.get("mag")
        dmg_up = s.get("dmg_up", dmg)
        blk_up = s.get("blk_up", blk)
        mag_up = s.get("mag_up", mag)
        # 源码缺失时退回到 spire-gym 的印刷数值（仅 !D!/!B!）
        if dmg is None:
            dmg, dmg_up = base.get("printed_damage"), up.get("printed_damage", base.get("printed_damage"))
        if blk is None:
            blk, blk_up = base.get("printed_block"), up.get("printed_block", base.get("printed_block"))
        vbase = {"D": dmg, "B": blk, "M": mag}
        vup = {"D": dmg_up, "B": blk_up, "M": mag_up}
        rec = {
            "id": gid,
            "name": name,
            "name_en": r.get("name") or eng.get(gid, {}).get("NAME", gid),
            "character": r.get("character"),
            "color": r.get("color"),
            "rarity": r.get("rarity"),
            "type": r.get("type"),
            "cost": s.get("cost", base.get("cost")),
            "cost_up": s.get("cost_up", up.get("cost")),
            "desc": fill(desc, vbase),
            "desc_up": fill(upd or desc, vup),
            "desc_raw": desc,
            "desc_up_raw": upd,
            "desc_en": base.get("description") or "",
            "desc_up_en": up.get("description") or "",
            "keywords": base.get("keywords", []),
            "availability": (r.get("availability") or {}).get("kind"),
            "values": {
                "damage": dmg, "damage_up": dmg_up,
                "block": blk, "block_up": blk_up,
                "magic": mag, "magic_up": mag_up,
            },
        }
        cards.append(rec)

    out = {
        "source": {
            "text": "https://github.com/bowans/slay-the-spire-zht-localization (localization/zhs/cards.json，游戏官方简中)",
            "structure": "https://github.com/klottick/spire-gym (data/cards/cards.json, CC BY-SA 4.0, PC v2.3)",
            "numbers": "https://github.com/aeubanks/sts (CFR 反编译 PC 版源码 cards/**/*.java，抽取 baseDamage/baseBlock/baseMagicNumber 及 upgrade 增量)",
            "note": "desc/desc_up 已用源码真实数值填充 !D!/!B!/!M!；只有源码 upgrade() 真正切到 UPGRADE_DESCRIPTION 的 79 张卡使用本地化升级描述，其余沿用基础文本并套用升级后数值；撕裂(Rupture)的升级后力量按源码补为 2。",
        },
        "count": len(cards),
        "cards": cards,
    }
    RESULT.mkdir(exist_ok=True)
    (RESULT / "cards_zh.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("cards:", len(cards), "skipped:", len(skipped), skipped, "no_src:", no_src)
    from collections import Counter
    print(Counter(c["character"] for c in cards))
    print(Counter(c["type"] for c in cards))


if __name__ == "__main__":
    main()
