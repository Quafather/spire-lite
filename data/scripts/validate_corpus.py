"""全量校验《杀戮尖塔 1》卡面语料与压缩规则。

运行： python data/scripts/validate_corpus.py
需要： data/results/cards_zh.json、data/results/src_numbers.json、
       data/raw/zhs_cards.json、data/raw/eng_cards.json、data/raw/wiki_cards.json
（本脚本不需要源码目录，只读取已生成的数值表。）

检查项：
  A1 结构完整性：370 张卡、ID 唯一、desc/desc_up 非空、无占位符/标记残留、费用合法
  A2 文本自洽：desc/desc_up 必须等于“原文 + values 重新填充”的结果
  A3 中英文模板差异仅限已知白名单
  A4 升级描述规则：仅 79 张 upgrade_desc 卡用本地化升级文案；其余与基础文本仅数字不同
  A5 与社区卡表（spire-gym）的数值变化方向一致（One Two 词/数字写法差异除外）
  B1 压缩输出无残留模板、无格式异常
  B2 压缩后数字保真（只允许已知的“默认 1 省略”）
  B3 状态层数自身/敌方标记、能量符号保真
  B4 规则捕获组审计：数字捕获组不能在替换串中丢失
  B5 排版鲁棒性：去空格 / 数字两侧加空格 / 中文句号与半角句点互换 结果不变
  B6 压缩率与最长长度基线
  C1 运行时模拟：按 MCPTheSpire getCardInfo 的字段裁减规则构造字典，compact.info 与语料一致
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent   # data/scripts
DATA = HERE.parent                       # data
RAW = DATA / "raw"
RESULTS = DATA / "results"
sys.path.insert(0, str(DATA.parent))
import compact  # noqa: E402

# 允许省略的数字：默认数量 1（如“增加1张 小刀到手”“加入1张 洞见入抽牌堆”“最右侧的1个球”）
DIGIT_DROP_OK = {"Cloak And Dagger", "Jack Of All Trades", "Loop", "Pray", "ReachHeaven", "Seek"}
# 中英文模板写法不同（不影响数值）：升级描述仅中文有、中文写死“伤害+N”而英文用 !M! 等
EN_TEMPLATE_DIFF_OK = {"CarveReality", "DeceiveReality", "Perfected Strike", "Pray", "ReachHeaven", "Rip and Tear", "WheelKick"}
# 规则允许丢弃的捕获组内容：能量颜色符号 [R/G/B/W]、句尾标点
GROUP_DROP_OK = re.compile(r"^\\?\[\[?RGBW\]?\\?\]?$|^\[。；\]$|^\[（\(]")

fails = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (("  " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def fill(raw, vals):
    return re.sub(r"!(D|B|M)!", lambda m: str(vals[m.group(1)]), raw)


def nums(s):
    return collections.Counter(re.findall(r"\d+", s))


def values(c):
    v = c["values"]
    dmg, blk, mag = v["damage"], v["block"], v["magic"]
    return ({"D": dmg, "B": blk, "M": mag},
            {"D": v["damage_up"] if v["damage_up"] is not None else dmg,
             "B": v["block_up"] if v["block_up"] is not None else blk,
             "M": v["magic_up"] if v["magic_up"] is not None else mag})


def main():
    D = json.loads((RESULTS / "cards_zh.json").read_text(encoding="utf-8"))
    cards = D["cards"]
    src = json.loads((RESULTS / "src_numbers.json").read_text(encoding="utf-8"))["cards"]
    zhs = json.loads((RAW / "zhs_cards.json").read_text(encoding="utf-8"))
    eng = json.loads((RAW / "eng_cards.json").read_text(encoding="utf-8"))
    wiki = {c["game_id"]: c for c in json.loads((RAW / "wiki_cards.json").read_text(encoding="utf-8"))["cards"]}
    by = {c["id"]: c for c in cards}
    entries = [(c["id"], c["name"], "基", c["desc"]) for c in cards] + \
              [(c["id"], c["name"], "升", c["desc_up"]) for c in cards]
    out = {(cid, tag): compact.short_text(raw) for cid, _, tag, raw in entries}

    print("== A 数据层 ==")
    check("A1 370 张卡、ID 唯一", len(cards) == 370 and len(by) == 370)
    check("A1 四职业各 75", all(sum(c["character"] == k for c in cards) == 75 for k in ("IRONCLAD", "SILENT", "DEFECT", "WATCHER")))
    check("A1 740 条卡面均非空", all(c["desc"] and c["desc_up"] for c in cards))
    bad = [(c["id"], k) for c in cards for k in ("desc", "desc_up") if re.search(r"![DBM]!|#[a-z]", c[k])]
    check("A1 无占位符/颜色标记残留（NL 保留给 clean() 清理）", not bad, bad[:5])
    bad = [(c["id"], c["cost"], c["cost_up"]) for c in cards if c["cost_up"] is not None and c["cost_up"] > c["cost"]]
    check("A1 升级费用不高于基础费用", not bad, bad[:5])
    bad = [(c["id"], c["cost"]) for c in cards if c["cost"] is None or not -2 <= c["cost"] <= 5]
    check("A1 费用在 -2..5 范围（-1=X，-2=不可打出）", not bad, bad[:5])

    bad = []
    for c in cards:
        vb, vu = values(c)
        if c["desc"] != fill(c["desc_raw"], vb) or c["desc_up"] != fill(c["desc_up_raw"] or c["desc_raw"], vu):
            bad.append(c["id"])
    check("A2 desc/desc_up 与原文+values 自洽", not bad, bad[:5])

    def phs(t):
        return sorted(re.findall(r"!(D|B|M)!", t or ""))
    diffs = set()
    for c in cards:
        z, e = zhs[c["id"]], eng.get(c["id"], {})
        for zk in ("DESCRIPTION", "UPGRADE_DESCRIPTION"):
            zt, et = z.get(zk) or "", e.get(zk) or ""
            if zt.strip().lower().startswith("deprecated"):
                zt = ""
            if et.strip().lower().startswith("deprecated"):
                et = ""
            if zt and et and phs(zt) != phs(et):
                diffs.add(c["id"])
    check("A3 中英文占位符差异仅在白名单", diffs <= EN_TEMPLATE_DIFF_OK, sorted(diffs - EN_TEMPLATE_DIFF_OK))

    up_ids = {cid for cid, s in src.items() if s.get("upgrade_desc")}
    check("A4 upgrade_desc 卡共 79 张", len(up_ids & set(by)) == 79, len(up_ids & set(by)))
    bad = []
    for c in cards:
        if c["id"] in up_ids:
            continue
        if c["id"] != "Rupture" and re.sub(r"\d+", "#", c["desc"]) != re.sub(r"\d+", "#", c["desc_up"]):
            bad.append(c["id"])
    check("A4 非 upgrade_desc 卡升级文本仅数字不同（撕裂是单列的硬编码修正）", not bad, bad[:5])
    changed_same = [c["id"] for c in cards
                    if c["desc"] == c["desc_up"] and any(
                        c["values"][k + "_up"] not in (None, c["values"][k]) for k in ("damage", "block", "magic"))]
    check("A4 数值变化时升级文本有体现（硬编码已修正）", not changed_same, changed_same[:5])

    bad = []
    for c in cards:
        w = wiki[c["id"]]
        b, u = (w.get("base") or {}).get("description") or "", (w.get("upgraded") or {}).get("description") or ""
        if b and u and (nums(b) != nums(u)) != (nums(c["desc"]) != nums(c["desc_up"])):
            bad.append(c["id"])
    check("A5 数值是否随升级变化与社区卡表一致（仅 Dual Wield 中英文数词写法差异）", set(bad) <= {"Dual Wield"}, bad)

    print("== B 压缩层 ==")
    leftovers = re.compile(r"获得\s*\d+\s*[点层]|造成\s*\d+\s*点|抽\s*\d+\s*张|丢弃\s*\d|丢弃全手牌|给予|这张牌|你的|耗能(?:变为|降低|减少|增加|就)|保留|回合开始时|回合结束时|对所有敌人")
    check("B1 无残留未压缩模板", not [s for s in out.values() if leftovers.search(s)])
    fmt = re.compile(r";;|,,|::|\(\)|（|）|\[|\]|^\s*[;,:]|[;,:]\s*$| ;| ,|  |\s;\s*;")
    bad = [(cid, tag, out[(cid, tag)]) for cid, _, tag, _ in entries if fmt.search(out[(cid, tag)]) or out[(cid, tag)] != out[(cid, tag)].strip()]
    check("B1 输出无重复/悬空标点", not bad, bad[:5])

    bad = []
    for cid, _, tag, raw in entries:
        missing = nums(compact.tight(compact.clean(raw))) - nums(out[(cid, tag)])
        if missing:
            if cid in DIGIT_DROP_OK and set(missing) <= {"1"}:
                continue
            bad.append((cid, tag, dict(missing), out[(cid, tag)]))
    check("B2 压缩后数字保真（仅默认 1 可省略）", not bad, bad[:5])

    STAT = {"易伤": "易伤", "虚弱": "虚弱", "脆弱": "脆弱", "中毒": "毒", "真言": "真言", "印记": "印记",
            "人工制品": "人工制品", "无实体": "无实体", "多层护甲": "多层护甲", "跟踪锁定": "锁定"}
    bad = []
    for cid, _, tag, raw in entries:
        o = out[(cid, tag)].replace(" ", "")
        for m in re.finditer(r"获得\s*(\d+)\s*[点层]\s*(" + "|".join(STAT) + ")", raw):
            n, st = m.group(1), m.group(2)
            want = ("自" if st in ("易伤", "虚弱", "脆弱", "中毒") else "") + STAT[st] + n
            if want not in o:
                bad.append((cid, tag, want))
        for m in re.finditer(r"给予[^。;]*?(\d+)\s*层\s*(" + "|".join(STAT) + ")", raw):
            if STAT[m.group(2)] not in o or m.group(1) not in o:
                bad.append((cid, tag, m.group(0)))
    check("B3 状态层数（自身/敌方）保真", not bad, bad[:5])
    check("B3 能量颜色符号全部压缩", not [(cid, tag) for cid, _, tag, _ in entries if re.search(r"\[[RGBW]\]", out[(cid, tag)])])

    bad = []
    for i, (p, r) in enumerate(compact.TEXT_RULES):
        if not isinstance(r, str):
            continue
        ng = re.compile(p).groups
        for gi in range(1, ng + 1):
            if f"\\{gi}" not in r:
                # 允许：能量颜色 [RGBW]、句末标点、收尾去括号规则（丢弃的是符号不是信息）
                if not GROUP_DROP_OK.search(p) and not re.search(r"RGBW|。；|；\?", p):
                    bad.append((i, p, r))
                    break
    check("B4 规则不丢失数字捕获组（颜色/标点捕获除外）", not bad, bad[:5])

    bad = []
    for cid, _, tag, raw in entries:
        base = out[(cid, tag)]
        variants = [raw.replace(" ", ""), re.sub(r"(\d+)", r" \1 ", raw),
                    re.sub(r"(?<=[\u4e00-\u9fff])。", ".", raw).replace("，", ",")]
        for v in variants:
            if compact.short_text(v) != base:
                bad.append((cid, tag))
                break
    check("B5 排版变化（空格/标点）不影响结果", not bad, bad[:8])

    total_in, total_out = sum(len(r) for _, _, _, r in entries), sum(map(len, out.values()))
    ratio = total_out / total_in
    longest = max(len(s) for s in out.values())
    check("B6 保留率 ≤ 43% 且单条 ≤ 30 字符", ratio <= .43 and longest <= 30, f"{total_in}->{total_out} 字符，保留 {ratio:.1%}，最长 {longest}")

    print("== C 运行时模拟 ==")

    def like_mod(c):
        v = c["values"]
        d = {"id": c["id"], "name": c["name"], "type": c["type"], "rarity": c["rarity"],
             "cost": c["cost"], "description": c["desc_raw"]}
        for k, key in (("damage", "base_damage"), ("block", "base_block"), ("magic", "base_magic_number")):
            if v[k] and v[k] > 0:
                d[key] = v[k]
        up = {"name": c["name"] + "+", "description": c["desc_up_raw"] or c["desc_raw"]}
        if c["cost_up"] != c["cost"]:
            up["cost"] = c["cost_up"]
        for k, key in (("damage", "base_damage"), ("block", "base_block"), ("magic", "base_magic_number")):
            if v[k + "_up"] != v[k]:
                up[key] = v[k + "_up"]
        d["upgraded"] = up
        return d

    bad = []
    for c in cards:
        got = compact.info(like_mod(c))
        cb, cu = {-1: "X", -2: "-"}.get(c["cost"], c["cost"]), {-1: "X", -2: "-"}.get(c["cost_up"], c["cost_up"])
        exp = f"{c['name']}/{cb} {out[(c['id'], '基')]} → {c['name']}+/{cu} {out[(c['id'], '升')]}"
        if got != exp or "!" in got:
            bad.append((c["id"], got, exp))
    check("C1 按模组字段裁减规则模拟，compact.info 全量一致且无 ! 残留", not bad, bad[:3])
    check("C1 X 费与不可打出卡费用显示为 X / -",
          compact.info(dict(name="收集", cost=-1, description="抽 2 张牌。")).startswith("收集/X ")
          and compact.info(dict(name="进阶之灾", cost=-2, description="不能被打出 。")).startswith("进阶之灾/- "))

    print("== 规则库统计（仅供参考，不计入失败） ==")
    texts = []
    for _, _, _, raw in entries:
        s = compact.tight(compact.clean(raw))
        for p, r in compact.PRE_RULES:
            s = re.sub(p, r, s)
        texts.append(s)
    hit = [0] * len(compact.TEXT_RULES)
    for s in texts:
        for i, (p, r) in enumerate(compact.TEXT_RULES):
            s, n = re.subn(p, r, s)
            hit[i] += n
    print(f"  PRE_RULES {len(compact.PRE_RULES)} 条，TEXT_RULES {len(compact.TEXT_RULES)} 条；"
          f"语料上未命中的 TEXT 规则 {sum(1 for n in hit if n == 0)} 条（多为运行时动态文案或已被前置规则覆盖）")

    print()
    if fails:
        print("FAILED:", len(fails), fails)
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
