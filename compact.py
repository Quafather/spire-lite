"""Compact, index-preserving views of MCPTheSpire 1.0.2 data.

卡面压缩分三层（规则由 data/results/cards_zh.json 全量 370 张卡面统计而来）：
  1. clean / tight：清理标记、去掉中文排版空格、统一标点；
  2. PRE_RULES：标点数字归一（一张→1张、的/你/所有 等虚词、消耗→耗 等关键词）；
  3. TEXT_RULES：按「整句→时序→攻防/能量/属性/状态→抽弃→姿态→充能球
     →牌堆手牌→费用→自成长→关键词」的顺序做保义替换。
未命中的句子原样保留。
"""
from collections import Counter, defaultdict
import re


def clean(text):
    """清理颜色标签、换行标记与强调星号；保留中文标点（choice_text 也复用）。"""
    s = str(text)
    s = re.sub(r"#[rgbypk]", "", s)
    s = re.sub(r"\s*NL\s*", " ", s)
    s = s.replace("*", "").replace("｡", "。")
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s*\.(?=\s|$|[\u4e00-\u9fff])", "。", s)
    return " ".join(s.split())


def tight(s):
    """去掉中文/数字/符号之间的排版空格，并把 ，：；、 统一成半角，便于规则匹配。"""
    s = " ".join(s.split())
    s = s.replace("，", ",").replace("：", ":").replace("；", ";").replace("、", "/")
    s = re.sub(r"\s*([,。;:!?])\s*", r"\1", s)
    s = re.sub(r"\s*([\[\]（）()])\s*", r"\1", s)
    cjk = r"\u4e00-\u9fff0-9,。;:\[\]（）()+×/"
    s = re.sub(f"(?<=[{cjk}])\\s+(?=[{cjk}A-Za-z])", "", s)
    s = re.sub(f"(?<=[A-Za-z0-9+\\]])\\s+(?=[{cjk}])", "", s)
    s = re.sub(r"[,.。;]*。[,.。;]*", "。", s)
    s = re.sub(r",+", ",", s)
    s = re.sub(r";+", ";", s)
    return s


STATUS = r"(?:易伤|虚弱|脆弱|中毒|真言|印记|人工制品|无实体|多层护甲|跟踪锁定|格挡|力量|敏捷|集中)"
NUM = r"(?:\d+|X(?:\+\d+)?)"


PRE_RULES = [
    (r"这张牌", "此牌"),
    (r"(?:它们|他们|它)", "其"),
    (r"上一张牌", "上张牌"),
    (r"一张", "1张"), (r"两张", "2张"), (r"三张", "3张"),
    (r"一名", "1名"), (r"一个", "1个"), (r"一次", "1次"), (r"两次", "2次"), (r"三次", "3次"),
    (r"一种", "1种"), (r"一份", "1份"), (r"两份", "2份"), (r"一瓶", "1瓶"), (r"一点", "1点"),
    (r"(?<![下第])一回合", "1回合"),
    (r"第一张", "第1张"),
    (r"的", ""),
    (r"你的", ""), (r"你", ""),
    (r"所有", "全"),
    (r"如果", "若"),
    (r"(?<!否)则", ""),
    (r"并且", "且"), (r"并", "且"), (r"然后", "再"),
    (r"升级过", "已升"), (r"升级", "升"),
    (r"消耗", "耗"), (r"保留", "留"), (r"固有", "固"), (r"虚无", "虚"),
]

TEXT_RULES = [
    # ---- 整句/特殊 ----
    (r"随机给予敌人(\d+)层(易伤|虚弱|脆弱|中毒)(\d+)次", lambda m: "随机" + {"中毒": "毒"}.get(m[2], m[2]) + m[1] + "×" + m[3]),
    (r"全敌人失去(" + NUM + r")力量(\d+)回合", r"全敌人失力\1(\2回合)"),
    (r"对全敌人造成在本场战斗中生成过(.+?)充能球总数(\d+)倍伤害", r"群攻=本场生成\1球数×\2"),
    (r"对全敌人造成等于(.+?)伤害", r"群攻=\1"),
    (r"造成等于(.+?)伤害", r"攻=\1"),
    (r"额外造成本场战斗中?获得真言总层数伤害", "额外攻=本场真言总数"),
    (r"造成当前格挡值伤害", "攻=当前格挡"),
    (r"造成抽牌堆中剩余牌数伤害", "攻=抽牌堆牌数"),
    (r"获得与当前弃牌堆中牌数相等格挡值", "防=弃牌堆牌数"),
    (r"获得当前弃牌堆中牌数\+(\d+)格挡值", r"防=弃牌堆牌数+\1"),
    (r"获得当前能量两倍格挡值", "防=当前能量×2"),
    (r"获得当前能量格挡值", "防=当前能量"),
    (r"获得与所造成未被格挡伤害相等格挡", "防=未被挡伤害"),
    (r"(?:每当?)?目标敌人受到攻击时", "目标被攻时"),
    (r"每有1张名字中有(.+?)牌,?伤害\+(\d+)", r"每有1张牌名含\1,攻+\2"),
    (r"全拥有(印记)敌人,?失去与层数相等生命", r"全带\1敌人失血=\1层数"),
    (r"未被格挡伤害将回复生命", "未被挡伤害转为疗"),
    (r"每张被耗牌造成(\d+)点?伤害", r"每张被耗牌攻\1"),
    (r"小刀造成伤害增加(\d+)", r"小刀伤害+\1"),
    # ---- 回合/条件/结构（前置，后续规则看到的是缩写形式） ----
    (r"每当你", "每"),
    (r"每当", "每"),
    (r"在?每回合开始时", "每回合初"),
    (r"在?每回合结束时", "每回合末"),
    (r"在?回合开始时", "回合初"),
    (r"在?回合结束时", "回合末"),
    (r"在?下个回合", "下回合"),
    (r"在?下回合", "下回合"),
    (r"在下(X(?:\+\d+)?)个回合初", r"下\1回合初"),
    (r"回合结束时", "回合末"),
    (r"在下(X(?:\+\d+)?)个回合开始时", r"下\1回合初"),
    (r"在下一回合", "下回合"),
    (r"每?在同个回合内", "本回合每"),
    (r"在这个回合内?", "本回合"),
    (r"在本回合内?", "本回合"),
    (r"在这回合", "本回合"),
    (r"在此回合", "本回合"),
    (r"本场战斗中", "本场"),
    (r"在本场战斗", "本场"),
    (r"本局游戏中", "本局"),
    (r"在接下来(\d+)回合内", r"接下来\1回合"),
    (r"在(\d+)回合结束后", r"\1回合后"),
    (r"会打出两次", "打2次"),
    (r"打出两次", "打2次"),
    (r"每次受到伤害", "每次受伤"),
    (r"每回合增加(\d+)", r"每回合+\1"),
    (r"手牌中没有", "手牌无"),
    (r"无法再从卡牌中获得格挡", "无法从牌获得防"),
    (r"从卡牌中获得格挡", "从牌获得防"),
    (r"当在手牌中时", "在手牌中时"),
    (r"在其?被打出之前", "打出前"),
    (r"当你?抽到此牌时", "抽到时"),
    (r"不能被打出", "不能打"),
    (r"只有当此牌是手中唯一1张攻击牌时才可以被打出", "仅当此牌为唯一攻牌可打"),
    (r"只有在手牌每1张牌都是攻击牌时才能被打出", "仅当全手牌为攻牌可打"),
    (r"只有当抽牌堆中没有牌时才能打出", "仅当抽牌堆空可打"),
    (r"若此牌击杀敌人", "若此牌杀敌"),
    (r"若此牌杀死了敌人", "若此牌杀敌"),
    (r"本回合无法打出3张以上牌", "本回合最多打3张"),
    # ---- 攻击 ----
    (r"都?对攻击者造成(\d+)点?伤害", r"反\1"),
    (r"对攻击者造成(\d+)点?伤害", r"反\1"),
    (r"对全敌人造成(\d+)点?伤害(\d+|X)次", r"群攻\1×\2"),
    (r"对全敌人造成(\d+)点?伤害", r"群攻\1"),
    (r"随机对敌人造成(\d+)点?伤害(\d+|X)次", r"随机攻\1×\2"),
    (r"对随机\d+名敌人造成(\d+)点?伤害", r"随机攻\1"),
    (r"造成(?:1次)?(\d+)点?伤害(\d+|X)次", r"攻\1×\2"),
    (r"造成1次(\d+)点?伤害", r"攻\1"),
    (r"造成(\d+)点额外伤害", r"攻+\1"),
    (r"造成(\d+)点?伤害", r"攻\1"),
    (r"造成(\d+)伤害", r"攻\1"),
    (r"造成X点?伤害", "攻X"),
    # ---- 能量 ----
    (r"少获得(\d+)(\[[RGBW]\])", r"能-\1"),
    (r"获得(\[[RGBW]\])\1\1", "能+3"),
    (r"获得(\[[RGBW]\])\1", "能+2"),
    (r"获得(\[[RGBW]\])", "能+1"),
    (r"获得X\+1(\[[RGBW]\])", "能+X+1"),
    (r"获得X(\[[RGBW]\])", "能+X"),
    (r"获得(\d+)点(\[[RGBW]\])", r"能+\1"),
    (r"获得与其耗能相等(\[[RGBW]\])", "能+=耗能"),
    (r"失去(\d+)点?能量", r"能-\1"),
    (r"抽到时失去(\d+)点能量", r"抽到时能-\1"),
    # ---- 防御/生命/资源 ----
    (r"去除(\d+名敌人)全格挡值?", r"清\1格挡"),
    (r"获得(\d+)点格挡X次", r"防\1×X"),
    (r"获得(\d+)点额外格挡", r"防+\1"),
    (r"获得(\d+)点?格挡", r"防\1"),
    (r"失去(\d+)点格挡", r"失防\1"),
    (r"永久获得(\d+)点最大生命", r"上限+\1"),
    (r"获得(\d+)点最大生命", r"上限\1"),
    (r"失去(\d+)点最大生命", r"上限-\1"),
    (r"回复(\d+)点?生命", r"疗\1"),
    (r"失去(\d+)点?生命", r"失血\1"),
    (r"受到(\d+)点伤害", r"受伤\1"),
    (r"使对方", "使其"),
    (r"失去相当于手牌数量生命", "失血=手牌数"),
    (r"获得(\d+)金币", r"金\1"),
    # ---- 属性 ----
    (r"获得(\d+)点?力量", r"力\1"),
    (r"获得(\d+)点?敏捷", r"敏\1"),
    (r"获得(\d+)点?集中", r"集\1"),
    (r"让\d+名敌人在本回合内失去(\d+)点?力量", r"敌失力\1(本回合)"),
    (r"使?敌人失去(" + NUM + r")点?力量", r"敌失力\1"),
    (r"失去(\d+)点?力量", r"失力\1"),
    (r"失去(\d+)点?敏捷", r"失敏\1"),
    (r"失去(\d+)点?集中", r"失集\1"),
    (r"给予敌人(\d+)回合跟踪锁定效果", r"锁定\1"),
    (r"给予(\d+)回合跟踪锁定效果", r"锁定\1"),
    (r"(\d+)点(力量|敏捷|集中)", lambda m: {"力量": "力", "敏捷": "敏", "集中": "集"}[m[2]] + m[1]),
    # ---- 状态层数 ----
    (r"获得(\d+)[点层]真言", r"真言\1"),
    (r"获得(\d+)层(" + STATUS + r")", r"自\2\1"),
    (r"给予全敌人", "群给"),
    (r"给予其", ""),
    (r"给予", ""),
    (r"(群给)?(\d+)层(易伤|虚弱|脆弱|中毒)和(易伤|虚弱|脆弱|中毒)", r"\1\3\2和\4\2"),
    (r"(群给)?(\d+|X(?:\+\d+)?)层(" + STATUS + r")", r"\1\3\2"),
    (r"中毒(\d+)", r"毒\1"),
    # ---- 抽弃预见 ----
    (r"抽牌直到将手牌抽满", "抽满手牌"),
    (r"抽牌直到手牌有(\d+)张牌", r"抽至\1手牌"),
    (r"抽(" + NUM + r")张牌", r"抽\1"),
    (r"丢弃全非攻击牌", "弃全非攻牌"),
    (r"丢弃全手牌", "弃全手牌"),
    (r"丢弃(\d+)张牌", r"弃\1"),
    (r"随机丢弃1张手牌", "随机弃1手牌"),
    (r"丢弃1张随机手牌", "随机弃1手牌"),
    (r"丢弃抽到牌中耗能不为0牌", "弃抽到非0费牌"),
    (r"预见(\d+)", r"预见\1"),
    # ---- 姿态 ----
    (r"进入愤怒", "→怒"),
    (r"进入平静", "→静"),
    (r"进入神性", "→神"),
    (r"进入神格", "→神"),
    (r"退出当前姿态", "出姿"),
    (r"退出姿态", "出姿"),
    (r"转换姿态", "换姿"),
    (r"愤怒：", "怒:"),
    (r"平静：", "静:"),
    (r"神格：", "神:"),
    (r"神性：", "神:"),
    # ---- 充能球 ----
    (r"生成闪电/冰霜/黑暗充能球各1个", "生闪电/冰霜/黑暗球各1"),
    (r"生成(\d+)个(闪电|冰霜|黑暗|等离子)?充能球", r"生\1\2球"),
    (r"生成(X(?:\+\d+)?)个(闪电|冰霜|黑暗|等离子)?充能球", r"生\1\2球"),
    (r"生成(\d+)个随机充能球", r"生\1随机球"),
    (r"生成随机充能球", "生随机球"),
    (r"获得(\d+)个充能球栏位", r"球位+\1"),
    (r"失去(\d+)个充能球栏位", r"球位-\1"),
    (r"激发最右侧充能球(X(?:\+\d+)?|\d+)次", r"激最右球×\1"),
    (r"激发最右侧充能球", "激最右球"),
    (r"激发全充能球", "激全球"),
    (r"移除全充能球", "清全球"),
    (r"使用最右侧\d+个充能球被动能力(\d+)次", r"触发最右球被动×\1"),
    (r"使用最右侧\d+个充能球被动能力", "触发最右球被动"),
    (r"使用全黑暗充能球被动能力", "触发全黑暗球被动"),
    (r"将全充能球替换为等离子充能球", "全球→等离子球"),
    (r"每有1种不同充能球", "每有1种不同球"),
    (r"(闪电|冰霜|黑暗)充能球现在会击中全敌人", r"\1球现在打群"),
    # ---- 牌堆/手牌 ----
    (r"将此牌放入抽牌堆", "回抽牌堆"),
    (r"将此牌从弃牌堆放回手牌", "回手"),
    (r"将全未耗牌重新洗牌放入抽牌堆", "全未耗牌洗回抽牌堆"),
    (r"将弃牌堆洗牌后放入抽牌堆", "弃牌堆洗入抽牌堆"),
    (r"将弃牌堆中全0耗能牌放入手牌", "弃牌堆全0费牌到手"),
    (r"从(\d+)张([^,。;]+?)中选择1张加入手牌", r"\1选1\2到手"),
    (r"从抽牌堆中选择1张?(技能牌|攻击牌|牌)放入手牌", r"抽牌堆选\1到手"),
    (r"从抽牌堆中选择(\d+)张牌放入手牌", r"抽牌堆选\1牌到手"),
    (r"选择1张已耗牌,?将其放入手牌", "选1已耗牌到手"),
    (r"将弃牌堆中1张牌放入手牌", "弃牌堆1牌到手"),
    (r"将弃牌堆中(\d+)张牌放入手牌", r"弃牌堆\1牌到手"),
    (r"将弃牌堆中(\d+)张牌加入手牌", r"弃牌堆\1牌到手"),
    (r"将弃牌堆中1张牌放到抽牌堆(?:顶部|顶端)", "弃牌堆1牌→抽牌堆顶"),
    (r"将弃牌堆中(\d+)张牌放到抽牌堆(?:顶部|顶端)", r"弃牌堆\1牌→抽牌堆顶"),
    (r"将手牌中1张牌放到抽牌堆(?:顶部|顶端)", "手牌1牌→抽牌堆顶"),
    (r"将手牌中任意张牌放到抽牌堆底部", "手牌任意张→抽牌堆底"),
    (r"将手牌中1张牌放到抽牌堆底部", "手牌1牌→抽牌堆底"),
    (r"随机将抽牌堆中(\d+)张(攻击牌)加入手牌", r"抽牌堆随机\1张\2到手"),
    (r"增加1张其复制品到手牌", "复制此牌到手"),
    (r"将(\d+)份此牌复制品放入手牌中?", r"复制此牌×\1到手"),
    (r"在抽牌堆中加入1张([^,。;]+?)(?=[。;])", r"\1入抽牌堆"),
    (r"在抽牌堆中加入(\d+)张([^,。;]+?)(?=[。;])", r"\1张\2入抽牌堆"),
    (r"在弃牌堆中加入?1张([^,。;]+?)(?=[。;])", r"\1入弃牌堆"),
    (r"在手牌中加入(\d+|X(?:\+\d+)?)张([^,。;]+)", r"\1张\2到手"),
    (r"在手牌中加入1张([^,。;]+)", r"\1到手"),
    (r"在手牌中增加1张([^,。;]+)", r"\1到手"),
    (r"将1张X数值\+(\d+)([^,。;]+?)放入抽牌堆中?", r"X+\1张\2入抽牌堆"),
    (r"将1张([^,。;]+?)放入抽牌堆中?", r"\1入抽牌堆"),
    (r"将(\d+)张([^,。;]+?)放入抽牌堆中?", r"\1张\2入抽牌堆"),
    (r"将1张([^,。;]+?)放入弃牌堆中?", r"\1入弃牌堆"),
    (r"将(\d+)张([^,。;]+?)放入弃牌堆中?", r"\1张\2入弃牌堆"),
    (r"将1张([^,。;]+?)加入手牌", r"\1到手"),
    (r"将1张([^,。;]+?)放入手牌", r"\1到手"),
    (r"将(\d+)张([^,。;]+?)加入手牌", r"\1张\2到手"),
    (r"增加1张([^,。;]+?)到手牌", r"\1到手"),
    (r"增加(\d+)张([^,。;]+?)到手牌", r"\1张\2到手"),
    (r"将手牌中1张(攻击或能力牌)复制1张", r"复制手牌1张\1"),
    (r"将手牌中1张(攻击或能力牌)复制2张", r"复制手牌1张\1×2"),
    (r"在弃牌堆放?入1张此牌复制品", "复制此牌入弃牌堆"),
    (r"回合末,?在抽牌堆顶部加入1张此牌复制品", "回合末抽牌堆顶+复制此牌"),
    (r"选择1张牌", "选1牌"),
    (r"选择抽牌堆中1张牌", "选抽牌堆1牌"),
    (r"检视抽牌堆顶部(\d+)张牌,?将1张加入手牌", r"看抽牌堆顶\1张,选1到手"),
    (r"耗另一张", "耗其余"),
    (r"耗其他牌", "耗其余牌"),
    (r"当?这名敌人死亡时", "敌死亡时"),
    (r"此敌死亡时", "敌死亡时"),
    # ---- 费用 ----
    (r"此牌在本回合耗能变为0", "此牌本回合费0"),
    (r"在本回合耗能变为0点?", "本回合费0"),
    (r"在本场战斗中?耗能为0", "本场费0"),
    (r"本场耗能为0", "本场费0"),
    (r"耗能变为0点?", "费0"),
    (r"耗能降低到(\d+)", r"费→\1"),
    (r"在本场战斗中?耗能减少(\d+)", r"本场费-\1"),
    (r"在本回合耗能减少(\d+)", r"本回合费-\1"),
    (r"耗能(?:就)?减少(\d+)", r"费-\1"),
    (r"此牌耗能增加(\d+)", r"此牌费+\1"),
    (r"耗能增加(\d+)", r"费+\1"),
    (r"费([+\-→]?\d+|→?X(?:\+\d+)?)\[[RGBW]\]", r"费\1"),
    (r"全技能牌耗能变为0", "全技能牌费0"),
    # ---- 自成长 ----
    (r"每打出1次,此牌在本局格挡值永久性增加(\d+)", r"每打出1次,此牌本局防永久+\1"),
    (r"此牌每被打出1次,在本场其伤害增加(\d+)", r"此牌每打出1次,本场其攻+\1"),
    (r"此牌每被打出1次,在本场其基础伤害减少(\d+)", r"此牌每打出1次,本场其基础攻-\1"),
    (r"此牌每被打出1次,(?:它|其)在本场基础格挡下降(\d+)", r"此牌每打出1次,其本场基础防-\1"),
    (r"其在本局伤害永久性增加(\d+)", r"其本局攻永久+\1"),
    (r"其本场伤害增加(\d+)点?", r"其本场攻+\1"),
    (r"其本场格挡增加(\d+)点?", r"其本场防+\1"),
    (r"每此牌被留时", "此牌每被留时"),
    (r"每在战斗中失去生命1次", "战斗中每失血1次"),
    # ---- 关键词缩写 ----
    (r"攻击或能力牌", "攻/能牌"),
    (r"攻击牌", "攻牌"),
    (r"技能牌", "技牌"),
    (r"翻倍", "×2"),
    (r"变为三倍", "→×3"),
    (r"三倍", "3倍"),
    (r"两倍", "2倍"),
    (r"小于等于|不高于|<=|≤", "≤"),
    (r"生命值变为0", "生命→0"),
    (r"生命值", "生命"),
    (r"充能球", "球"),
    (r"当前手牌中全牌", "当前全手牌"),
    (r"伤害增加(\d+)点?", r"攻+\1"),
    (r"未被格挡", "未被挡"),
    (r"获得格挡时", "得防时"),
    (r"从手牌中选择最多(\d+)张牌", r"手牌选最多\1张"),
    (r"从手牌中被丢弃", "被弃"),
    (r"再次", "再"),
    (r"在战斗结束时", "战斗结束"),
    (r"每从1张牌中失去生命时", "每因1张牌失血时"),
    (r"全在战斗中临时增加牌将被升", "战斗中临时增加牌均升"),
    (r"该名敌人都会", "该敌就"),
    (r"该名敌人", "该敌"),
    (r"中毒", "毒"),
    (r"（?只限会移入弃牌堆牌）?", "(仅入弃牌堆)"),
    (r"会被放置到", "会入"),
    (r"抽牌堆顶部", "抽牌堆顶"),
    (r"牌组中", "牌组"),
    (r"全拥有(印记)敌人", r"全带\1敌人"),
    (r"选择:", "选:"),
    # ---- 收尾：标点与虚词 ----
    (r"的", ""),
    (r"将", ""),
    (r"我", ""),
    (r"[。；]", "; "),
    (r"[（(]\s*攻(\d+);?\s*[）)]", r"攻\1"),
    (r"，", ","),
    (r"：", ":"),
    (r"、", "/"),
]


def short_text(text):
    s = tight(clean(text))
    for pattern, replacement in PRE_RULES:
        s = re.sub(pattern, replacement, s)
    for pattern, replacement in TEXT_RULES:
        s = re.sub(pattern, replacement, s)
    s = re.sub(r"\s*;\s*", "; ", s)
    s = re.sub(r"(?:;\s*)+", "; ", s)
    s = re.sub(r"\s*,\s*", ",", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" ;,、/")


def describe(d):
    """单张卡（或遗物）当前形态的说明，返回压缩后的文本。"""
    raw = str(d.get("description", ""))
    for k, v in (("D", "damage"), ("B", "block"), ("M", "magic_number")):
        if "base_" + v in d:
            raw = raw.replace("!" + k + "!", str(d["base_" + v]))
    return short_text(raw)


CARD_TYPE = {"ATTACK": "攻", "SKILL": "技", "POWER": "能", "CURSE": "咒", "STATUS": "状"}


def choice_text(v):
    """商店等选项文本的压缩：去掉 Cost/gold 等英文壳，保留编号顺序对应的内容。"""
    s = clean(v)
    s = re.sub(r"\[(.+?)\]\s*Cost:\s*(-?\d+)\s*([A-Z]+)?.*?\((\d+)\s*gold\)",
               lambda m: f"{m[1]}/{m[2]}{CARD_TYPE.get(m[3], '')} {m[4]}金", s)
    s = re.sub(r"\((\d+)\s*gold\)", r"\1金", s)
    s = re.sub(r"^add potion:\s*\[(.+?)\]\s*", r"药 \1 ", s)
    s = re.sub(r"^relic:\s*\[(.+?)\]\s*", r"遗物 \1 ", s)
    return s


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
            choices[i] = card(item, False) + (" " + item["short"] if item.get("short") else "")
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
    out.extend(f"c{i} {choice_text(v)}" for i, v in enumerate(choices, 1))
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

    def full(d):
        s = describe(d)
        cost = {-1: "X", -2: "-"}.get(d.get("cost"), d.get("cost"))
        return (name(d) + ("/" + str(cost) if "cost" in d else "") + (" " + s if s else "")).strip()

    base = full(item)
    if item.get("upgraded"):
        base += " → " + full({**item, **item["upgraded"]})
    return base


def ids(g):
    ss = g.get("screen_state", {})
    groups = [g.get("combat_state", {}).get("hand", []), ss.get("cards", []),
              ss.get("relics", []), g.get("deck", []), g.get("relics", [])]
    return "\n".join(dict.fromkeys(f"{name(x)}={x['id']}" for group in groups for x in group if "id" in x))
