"""评估全局卡面压缩规则在全部 370 张卡上的覆盖率与字符降幅。

运行： python data/scripts/eval_compress.py
依赖： ../../compact.py 与 results/cards_zh.json，无需游戏或第三方库。
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent   # data/scripts
DATA = HERE.parent                       # data
RESULTS = DATA / "results"
sys.path.insert(0, str(DATA.parent))
import compact  # noqa: E402

LEFTOVER = re.compile(
    r"获得\s*\d+\s*[点层]|造成\s*\d+\s*点|抽\s*\d+\s*张|丢弃\s*\d|丢弃全手牌|给予|"
    r"这张牌|你的|耗能(?:变为|降低|减少|增加|就)|保留|回合开始时|回合结束时|对所有敌人"
)


def main():
    cards = json.loads((RESULTS / "cards_zh.json").read_text(encoding="utf-8"))["cards"]
    rows = []
    for c in cards:
        for key in ("desc", "desc_up"):
            if c[key]:
                rows.append((c["name"] + ("+" if key == "desc_up" else ""), c, c[key], compact.short_text(c[key])))
    raw = sum(len(r[2]) for r in rows)
    new = sum(len(r[3]) for r in rows)
    print(f"卡牌 {len(cards)} 张，卡面文本 {len(rows)} 条")
    print(f"压缩前 {raw} 字符 -> 压缩后 {new} 字符，保留 {new / raw:.1%}（减少 {1 - new / raw:.1%}）")
    print(f"单条最长 {max(len(r[3]) for r in rows)} 字符；未命中残留 {sum(bool(LEFTOVER.search(r[3])) for r in rows)} 条")

    by_color = defaultdict(lambda: [0, 0, 0])
    for name, c, src, out in rows:
        key = c["color"] or "COLORLESS"
        by_color[key][0] += 1
        by_color[key][1] += len(src)
        by_color[key][2] += len(out)
    print("\n按颜色：")
    for key, (n, a, b) in sorted(by_color.items()):
        print(f"  {key:<10} {n:>3} 条  {a:>5} -> {b:>5}  保留 {b / a:.1%}")
    worst = sorted(rows, key=lambda r: -len(r[3]))[:8]
    print("\n最长输出：")
    for name, c, src, out in worst:
        print(f"  {name}: {out}")


if __name__ == "__main__":
    main()
