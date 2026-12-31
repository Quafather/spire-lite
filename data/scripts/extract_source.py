"""从反编译源码 (aeubanks/sts, CFR 反编译的《杀戮尖塔》PC 版) 里抽取每张牌的
真实数值：基础伤害/格挡/ magicNumber，以及升级后的数值、费用。

运行： python data/scripts/extract_source.py
输入： data/raw/aeubanks_sts.tar.gz（自动临时解压出 cards/**/*.java；若已有 data/_src 则直接使用）
输出： data/results/src_numbers.json

抽取规则：
  - 构造方法内 this.baseDamage / this.baseBlock / this.baseMagicNumber = 整数
  - upgrade() 内 this.upgradeDamage(k) / upgradeBlock(k) / upgradeMagicNumber(k)
    → 升级后 = 基础 + k；this.upgradeBaseCost(c) → 升级后费用 = c
  - 少数非整数写法（运行时计算 / 读取 misc）在 SPECIAL 里人工核对。
"""
import json
import re
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent   # data/scripts
DATA = HERE.parent                       # data
RAW = DATA / "raw"
RESULT = DATA / "results"
SRC_NAME = "aeubanks-sts-319009d"
SRC_REL = Path(SRC_NAME) / "cards"

# 人工核对过的特例（数值来自对应 .java 文件）
SPECIAL = {
    # Halt: baseBlock=3, baseMagicNumber=9; upgrade: block+1, 愤怒额外格挡 3+6+4+1=14
    "Halt": {"blk": 3, "blk_up": 4, "mag": 9, "mag_up": 14},
    # Shiv: baseDamage = 4（有精准时运行时另加）；upgradeDamage(2)
    "Shiv": {"dmg": 4, "dmg_up": 6},
    # Genetic Algorithm: misc=1 → baseBlock=1, baseMagicNumber=2, upgradeMagicNumber(1)
    "Genetic Algorithm": {"blk": 1, "mag": 2, "mag_up": 3},
    # RitualDagger: misc=15 → baseDamage=15, baseMagicNumber=3, upgradeMagicNumber(2)
    "RitualDagger": {"dmg": 15, "mag": 3, "mag_up": 5},
    # Expunger: 基础伤害 9→15；!M!（次数）由 setX 运行时决定，卡面默认按 1 次展示
    "Expunger": {"dmg": 9, "dmg_up": 15, "mag": 1},
    # Searing Blow: 可多次升级，第一次 upgradeDamage(4 + timesUpgraded=0)
    "Searing Blow": {"dmg_up": 16},
}


def match_block(text, open_idx):
    """text[open_idx] 是 '{'，返回配对 '}' 的下标。"""
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def ctor_body(text):
    """截取构造方法体（不含嵌套的匿名类/内部类不影响，仅取整数赋值）。"""
    m = re.search(r"super\(", text)
    if not m:
        return ""
    # 往前找构造方法的 '{'
    start = text.rfind("{", 0, m.start())
    if start < 0:
        return ""
    end = match_block(text, start)
    return text[start:end + 1]


def upgrade_body(text):
    m = re.search(r"public void upgrade\(\)\s*\{", text)
    if not m:
        return ""
    end = match_block(text, m.end() - 1)
    return text[m.end() - 1:end + 1]


def int_assign(body, field):
    """取最后一次 this.<field> = 整数;"""
    vals = re.findall(r"this\." + field + r"\s*=\s*(-?\d+)\s*;", body)
    return int(vals[-1]) if vals else None


def extract_one(text):
    c = ctor_body(text)
    u = upgrade_body(text)
    r = {
        "dmg": int_assign(c, "baseDamage"),
        "blk": int_assign(c, "baseBlock"),
        "mag": int_assign(c, "baseMagicNumber"),
    }
    if r["mag"] is None:
        # 少数卡只写 this.magicNumber = 整数
        r["mag"] = int_assign(c, "magicNumber")
    for fn, key in (("upgradeDamage", "dmg"), ("upgradeBlock", "blk"), ("upgradeMagicNumber", "mag")):
        m = re.search(r"this\." + fn + r"\((-?\d+)\)", u)
        if m and r[key] is not None:
            r[key + "_up"] = r[key] + int(m.group(1))
    m = re.search(r"this\.upgradeBaseCost\((-?\d+)\)", u)
    # 只有 upgrade() 里把 rawDescription 设为 UPGRADE_DESCRIPTION 的卡，游戏升级后才真正显示
    # 本地化的 UPGRADE_DESCRIPTION；其余卡（含 8 张本地化残留旧文案、Body Slam 的追加文本、
    # Grand Finale 的 cantUseMessage）升级后仍是 DESCRIPTION + 升级后数值。
    r["upgrade_desc"] = bool(re.search(r"this\.rawDescription\s*=\s*[^;]*UPGRADE_DESCRIPTION", u))
    cost = re.search(r"super\(ID,\s*[^,]+,\s*[^,]+,\s*(-?\d+)", text)
    if cost:
        r["cost"] = int(cost.group(1))
        r["cost_up"] = int(m.group(1)) if m else r["cost"]
    return r, u


def ensure_src():
    """优先用已手动解压的 data/_src；否则临时解压 raw/aeubanks_sts.tar.gz，结束后清理。"""
    hand = DATA / "_src" / SRC_REL
    if hand.is_dir():
        return hand, None
    if not (RAW / "aeubanks_sts.tar.gz").is_file():
        raise FileNotFoundError(f"缺少源码包：{RAW / 'aeubanks_sts.tar.gz'}")
    tmp = tempfile.TemporaryDirectory()
    with tarfile.open(RAW / "aeubanks_sts.tar.gz") as tf:
        try:
            tf.extractall(tmp.name, filter="data")
        except TypeError:  # Python < 3.11.4 不支持 filter
            tf.extractall(tmp.name)
    return Path(tmp.name) / SRC_REL, tmp


def main():
    src_root, tmp = ensure_src()
    try:
        files = {}
        for f in sorted(src_root.rglob("*.java")):
            t = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(r'public static final String ID\s*=\s*"([^"]+)"', t)
            if not m or m.group(1) in files:
                continue
            if "deprecated/" in f.relative_to(src_root).as_posix():
                continue  # 旧版废弃卡同名，跳过
            files[m.group(1)] = (f.relative_to(src_root).as_posix(), t)
    finally:
        if tmp:
            tmp.cleanup()

    out = {}
    for cid, (rel, t) in files.items():
        r, u = extract_one(t)
        # 只保留出现在 upgrade() 里的直接赋值异常：记录下来，人工核对在 SPECIAL 里
        for sp in SPECIAL.get(cid, {}):
            r[sp] = SPECIAL[cid][sp]
        out[cid] = r
    RESULT.mkdir(exist_ok=True)
    (RESULT / "src_numbers.json").write_text(
        json.dumps({"source": "aeubanks/sts (CFR decompiled, PC v2.3)", "count": len(out), "cards": out},
                   ensure_ascii=False, indent=0), encoding="utf-8")
    print("cards:", len(out))


if __name__ == "__main__":
    main()
