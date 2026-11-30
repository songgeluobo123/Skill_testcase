#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
assertion_lexicon.py — 8 类断言的唯一定义（v1.13.0 · P0）

为什么单独一个模块
------------------
同一件事在技能里有三份词表，已经在分叉：
  · mutation_audit 叫 TEXT（逐字文案），defect_audit 叫 TXT —— 同一个东西两个缩写；
  · UNIQ 在 mutation_audit 指「优先级序」，在 defect_audit 指「唯一性计数」—— 同名两义。
再加第 8 类（INV 影响面），分叉只会更多。所以先立唯一定义，其余脚本以后只 import。

本模块**不改变任何既有判据**：词表逐字照抄 defect_audit.py（v1.8.0）的
ACT_WORDS / NEG_WORDS / BND_WORDS / UNIQ_WORDS / QUOTE_RE / NUM_RE / UNIT_AFTER_RE，
保证「同一段 expected，两个脚本给出同一类断言」。
P0 阶段 defect_audit / mutation_audit 尚未改成 import 本模块（那是 P3），
所以两边短时间并存——但**判据同源**，不会给出相反结论。

8 类断言
--------
强（单独命中即可判红）：NUM 具体数值 / TXT 逐字文案 / ACT 结果态 / UNIQ 唯一性计数 / INV 影响面
弱（单独命中不算数）：NEG 否定结果 / BND 边界两侧
需求侧（用例侧无法覆盖，只能退回需求）：PHEN 现象级

第 8 类 INV（影响面不变量）是本版新增，定义只有一句话：
    **改了什么之后，什么必须没动。**
它必须两槽位同时命中才算，见 detect_inv() 的注释——这条约束来自真实库抽检：
靠"不变 / 不受影响"这类词面命中，精确率只有 50%（69 条命中里人工核 6 条，真阳性 3 条）。

用法
----
  python scripts/assertion_lexicon.py --text "其他用户体重应仍为 58.0kg，变更条数应为 1"
  python scripts/assertion_lexicon.py --text "..." --require          # 看"该断哪几类"
  python scripts/assertion_lexicon.py --text "..." --format json

退出码：0 正常；2 参数错；3 崩溃。
"""

import argparse
import json
import re
import sys

VERSION = "1.13.0"

# ---------------------------------------------------------------- 8 类定义

ASSERTION_CLASSES = {
    "NUM": {"name": "具体数值", "strength": "strong",
            "desc": "逐数/逐字给出数值（含单位），不能只写“显示正确”",
            "killer": "数值±1 / 换单位"},
    "TXT": {"name": "逐字文案", "strength": "strong",
            "desc": "引号内给出原文，不能只写“提示正确”",
            "killer": "改一个字"},
    "ACT": {"name": "结果态", "strength": "strong",
            "desc": "状态变更后的可观测现象（跳转/置灰/清空/保存生效）",
            "killer": "动作漏做 / 结果态缺失"},
    "UNIQ": {"name": "唯一性计数", "strength": "strong",
             "desc": "“仅一条”“同一”“只允许一次”，防重复与多建",
             "killer": "多建一条 / 少建一条"},
    "INV": {"name": "影响面不变量", "strength": "strong",
            "desc": "其他<对象>应仍为<具体值>；失败后状态应回退（两槽位：对象范围 + 保持内容）",
            "killer": "波及面过大 / 失败后未回退"},
    "NEG": {"name": "否定结果", "strength": "weak",
            "desc": "显式否定（不出现/不再弹出/无新增）——单独命中不算强断言",
            "killer": "去掉否定词"},
    "BND": {"name": "边界两侧", "strength": "weak",
            "desc": "边界两侧结果不同（未达 / 已达）——单独命中不算强断言",
            "killer": "边界方向翻转"},
    "PHEN": {"name": "现象级", "strength": "n/a",
             "desc": "需求侧：先能描述“错成什么样”，才谈得上判红（用例侧无法覆盖）",
             "killer": "（需求侧，无法变异）"},
}

CLASS_ORDER = ["NUM", "TXT", "ACT", "UNIQ", "INV", "NEG", "BND", "PHEN"]
STRONG_CLASSES = {"NUM", "TXT", "ACT", "UNIQ", "INV"}
WEAK_CLASSES = {"NEG", "BND"}
REQUIREMENT_ONLY = {"PHEN"}

# ---------------------------------------------------------------- 词表（与 defect_audit 同源）

ACT_WORDS = ("停止", "归零", "跳转", "弹出", "消失", "置灰", "禁用", "不可用", "清空",
             "重置", "锁定", "登出", "退出", "返回首页", "无反应", "无响应", "不显示",
             "无法进入", "无法继续", "中断", "重启", "恢复", "同步", "生效", "保存",
             "记录", "生成", "刷新", "选中", "聚焦", "遮挡", "重合", "溢出")

NEG_WORDS = ("不", "无", "未", "没有", "禁止", "不允许", "不应", "不能", "无法")
# 需求侧要求「必须有否定断言」时用的窄口径：只有这些词才构成“验证不出现”的语义。
# 单个“不/无”在中文里到处都是（“不卡顿”“无需操作”），拿它要求 NEG 断言会满屏误伤。
NEG_REQUIRE_WORDS = ("不允许", "禁止", "不应", "不能", "不得", "不出现", "不再", "无新增",
                     "不可", "不会被", "不再弹出")

BND_WORDS = ("超过", "超出", "未达", "不足", "不低于", "不超过", "至少", "最多",
             "上限", "下限", "以内", "以上", "以下")

UNIQ_WORDS = ("仅一个", "仅有一条", "仅一条", "仅有", "只允许", "只能", "唯一", "同一", "单个",
              "一条", "一次", "单次")

QUOTE_RE = re.compile(r"[“\"'‘「]([^”\"'’」]{2,60})[”\"'’」]")
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|次|秒|分钟|小时|天|个|条|人|台|步|元|字符|个字|km/h|ms|km|kg|cm|mm)?")
UNIT_AFTER_RE = re.compile(r"\s*(%|次|秒|分钟|小时|天|个|条|人|台|步|元|字符|个字|km/h|ms|km|kg|cm|mm)")

# ---------------------------------------------------------------- INV 两槽位

# 槽位 1：对象范围 —— “别的谁”。必须点名一类**业务对象**，不是“同一个东西”。
# 刻意不收 “语种”“文字”“图标”“按钮” 这类同页面元素：它们是同对象的另一属性/邻接 UI，
# 断言“图标位置没变”不是影响面（§2.5 抽检里那条被判“弱阳性”的就是它）。
INV_OBJECT = re.compile(
    # ① 限定词 + 业务对象（“其他设备”“其余用户”“另一账号”）
    r"(?:其他|其它|其余|别的|另一|非目标|剩余)(?:的)?\s*"
    r"(?:用户|设备|记录|条目|订单|账号|会话|机型|端|成员|课程|计划|历史|数据|列|行|项|台|条)"
    # ② 限定词 + 数量词（“其它两列”“其余 3 台”——数量词本身已指明对象范围）
    r"|(?:其他|其它|其余|别的|另一|剩余)\s*[一两二三四五六七八九十\d]{1,2}\s*"
    r"(?:个|台|条|项|列|行|张|位|组|端)"
    # ③ 编号式对象（“用户A”“设备B”）。刻意不收裸数字：
    #    “RPE已记录2. 锚点不变”这类列表序号会让 “记录2” 被当成对象——实测就是这么误判的。
    r"|(?:用户|设备|记录|账号|订单)\s*[A-Z]\b"
    r"|第\s*[2-9]\s*台"
)

# 槽位 2：保持内容 —— “没动成什么样”，且必须能落到值或状态上。
INV_HOLD = re.compile(
    r"仍为|仍应|仍保持|保持为|保持原值|维持原状|不变|未发生变化|没有变化|无变化"
    r"|未被(?:修改|改写|覆盖|删除|污染|影响)"
    r"|原值|原先的值"
    r"|保持(?:待机|关闭|熄灭|原状态|未\S{0,6})"
)

# 失败后不变量（第二种 INV 形态）：操作失败时，本体必须回退/不落库/不留脏数据。
#
# 两个刻意的约束（真实库 21 条命中里，误判全部来自这两点）：
#   ① 失败词不能被否定：“无中断、无回退”是在夸流程完整，不是“失败后回退”；
#   ② 只在同分句内配（[^。；\n]，≤24 字）：跨度一放宽，就会把
#      “异常提示随跳转消失…不残留”这种 UI 提示清理，配成业务状态回退。
INV_FAILED = re.compile(
    r"(?:(?<![无不未])(?:失败|超时|中断|断网|被拒|拒绝|报错|未成功))"
    r"[^。；\n]{0,24}?"
    r"(?:回退|回滚|恢复至|恢复到|回到上一次|保持原值|状态不变"
    r"|(?:不|未)(?:写入|落库|入库|残留|留脏数据))"
)

# 明确不算 INV 的写法（留档，防止后人放宽）：
#   “功能不受影响”      —— 无对象范围，纯弱词
#   “不出现其它语种月名”  —— 是 NEG（否定），不是 INV
#   “内容位置保持不变”    —— 同对象不变，不是“别的没动”
#   “其他设备应同步”      —— 只有对象、没有保持内容，是正向断言不是不变量
INV_REJECT_HINTS = ("不受影响", "无异常", "不影响")

# INV 的“弱写法”：**点明了对象，但保持内容不可判定**。
# 典型：“其他设备不受影响”——方向对了，判不了红。这种不该算“缺”，
# 也不该放过：报告里单独一档，建议改写成“其他<对象>应仍为<具体值>”。
INV_WEAK = re.compile(r"不受影响|不影响|无影响|无异常|无变化不影响|不会影响")


def detect_inv_weak(text):
    """返回弱写法命中的原词；不是弱写法则返回 ''。"""
    t = text or ""
    if not INV_OBJECT.search(t):
        return ""
    m = INV_WEAK.search(t)
    return m.group(0) if m else ""


def num_strong(s, tail=""):
    """数值是否有区分力：带单位/百分号、小数、或 ≥2 位整数。
    单个数字（尤其是 "1." "2." 这类列表序号）在 expected 里必然命中，不能算断言。"""
    if tail and UNIT_AFTER_RE.match(tail):
        return True
    if "." in s:
        return True
    return len(s) >= 2


def detect_inv(text):
    """判定影响面不变量。返回明细，供报告给出“为什么算/不算”。

    判据（三条，缺一不可，别放宽）：
      1. 命中对象范围（INV_OBJECT） + 命中保持内容（INV_HOLD）  = 标准 INV
         或 命中失败后回退（INV_FAILED）                        = 失败后 INV
      2. 只有对象、没有保持内容 → **不算**（那是正向断言：“其他设备应同步”）
      3. 只有保持内容、没有对象 → **不算**（那是同对象不变：“内容位置保持不变”）
    """
    t = text or ""
    out = {"hit": False, "kind": "", "object": "", "hold": "", "reject": ""}

    m_fail = INV_FAILED.search(t)
    if m_fail:
        out.update(hit=True, kind="failure", hold=m_fail.group(0)[:40])
        return out

    m_obj = INV_OBJECT.search(t)
    m_hold = INV_HOLD.search(t)
    if m_obj and m_hold:
        out.update(hit=True, kind="scope", object=m_obj.group(0)[:24],
                   hold=m_hold.group(0)[:16])
        return out

    # 下面只为了给报告一句人话解释，不影响判定
    if m_obj:
        out["reject"] = "只有对象范围、没有保持内容（正向断言，非不变量）"
    elif m_hold:
        out["reject"] = "只有同对象“不变”、没有点明别的对象"
    return out


# ---------------------------------------------------------------- 用例侧：实际断了哪几类

def classify_expected(text):
    """用例 expected 实际覆盖了哪几类断言（返回 set）。"""
    t = text or ""
    hit = set()

    for q in QUOTE_RE.findall(t):
        if len(q.strip()) >= 2:
            hit.add("TXT")
            break

    for m in NUM_RE.finditer(t):
        if num_strong(m.group(0), t[m.end():m.end() + 4]):
            hit.add("NUM")
            break

    if any(w in t for w in ACT_WORDS):
        hit.add("ACT")
    if any(w in t for w in UNIQ_WORDS):
        hit.add("UNIQ")
    if any(w in t for w in NEG_WORDS):
        hit.add("NEG")
    if any(w in t for w in BND_WORDS):
        hit.add("BND")
    if detect_inv(t)["hit"]:
        hit.add("INV")
    return hit


# ---------------------------------------------------------------- 需求侧：该断哪几类

# 限定语义：出现即要求“其他对象没被波及”有断言
INV_SCOPE_CUES = ("仅", "只", "当前", "单一", "唯一", "各自", "互不", "独立", "其余", "其他")

# 需求侧抽“可枚举对象”的词（用于 INV 建议文案里的 <对象>）
OBJ_NOUNS = ("用户", "设备", "记录", "条目", "订单", "账号", "会话", "机型", "端",
             "成员", "课程", "计划", "数据", "列", "行", "项", "台")


def classify_requirement(text):
    """从规则文本反推“这条需求应该断哪几类”。

    刻意保守：只从文本里**读得出来的**要求，不脑补。
    读不出 3 类以上的规则，报告里标“需求侧信息不足”——那是需求写得笼统，
    不是用例的锅（沿用 analysis_gate.md H1：禁止假设）。
    """
    t = text or ""
    need = set()

    for m in NUM_RE.finditer(t):
        if num_strong(m.group(0), t[m.end():m.end() + 4]):
            need.add("NUM")
            break

    if any(len(q.strip()) >= 2 for q in QUOTE_RE.findall(t)):
        need.add("TXT")

    if any(w in t for w in ACT_WORDS):
        need.add("ACT")

    if any(w in t for w in UNIQ_WORDS):
        need.add("UNIQ")

    if any(w in t for w in BND_WORDS):
        need.add("BND")

    if any(w in t for w in NEG_REQUIRE_WORDS):
        need.add("NEG")

    # INV：限定语义 + 可枚举对象，二者同时成立才要求影响面断言。
    # 例：“仅目标设备（1 台）进入升级状态，其余 3 台保持待机” → 要求 INV
    #     “修改体重” → 不要求（没有对象范围，硬要求就是满屏告警）
    if detect_inv(t)["hit"]:
        need.add("INV")
    elif any(c in t for c in INV_SCOPE_CUES) and any(n in t for n in OBJ_NOUNS):
        need.add("INV")

    return need


def suggest_for(cls, rule_text="", extra_obj=""):
    """给缺口类出一句可直接抄进 expected 的建议。"""
    t = rule_text or ""
    obj = next((o for o in OBJ_NOUNS if o in t), extra_obj or "对象")
    return {
        "NUM": f"补具体数值：<字段> 应为 <含单位的具体值>，不是“显示正确”",
        "TXT": f"补逐字文案：提示应为“<原文>”（逐字），不是“提示正确”",
        "ACT": f"补结果态证据：操作后 <可观测状态>（跳转/置灰/清空/保存成功）",
        "UNIQ": f"补计数断言：仅新增 1 条，不出现重复条目",
        "INV": f"补影响面断言：其他{obj}应仍为<原值>，本次变更条数应为 1",
        "NEG": f"补显式否定：不出现 <具体错误现象>",
        "BND": f"补边界两侧：未达 <阈值> 与已达 <阈值> 结果不同",
        "PHEN": "现象级缺口属需求侧，退回需求补充“错成什么样”",
    }.get(cls, "")


def describe(cls):
    c = ASSERTION_CLASSES.get(cls)
    return f"{cls} {c['name']}" if c else cls


# ---------------------------------------------------------------- CLI

def _print_text(text, as_json, require=False):
    got = classify_expected(text)
    need = classify_requirement(text) if require else set()
    inv = detect_inv(text)
    if as_json:
        print(json.dumps({
            "text": text,
            "covered": [c for c in CLASS_ORDER if c in got],
            "required": [c for c in CLASS_ORDER if c in need],
            "missing": [c for c in CLASS_ORDER if c in need and c not in got],
            "inv": inv,
        }, ensure_ascii=False, indent=2))
        return
    print(f"原文：{text}")
    print("覆盖类：" + ("、".join(describe(c) for c in CLASS_ORDER if c in got) or "（无）"))
    if require:
        print("应断类：" + ("、".join(describe(c) for c in CLASS_ORDER if c in need) or "（无）"))
        miss = [c for c in CLASS_ORDER if c in need and c not in got]
        print("缺口类：" + ("、".join(describe(c) for c in miss) or "（无）"))
    if inv["hit"]:
        print(f"INV：命中（{inv['kind']}）{inv['object'] or inv['hold']}")
    else:
        print(f"INV：不算{('（' + inv['reject'] + '）') if inv['reject'] else ''}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="8 类断言唯一定义 / 单条文本判决")
    ap.add_argument("--text", help="待判定的文本（expected 或规则）")
    ap.add_argument("--require", action="store_true", help="按需求侧口径，同时输出“该断哪几类”")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--list-classes", action="store_true", help="打印 8 类定义")
    args = ap.parse_args(argv)

    if args.list_classes:
        for c in CLASS_ORDER:
            d = ASSERTION_CLASSES[c]
            print(f"{c:5s} {d['name']:8s} [{d['strength']:6s}] {d['desc']}")
        return 0

    if not args.text:
        ap.print_help()
        return 2

    _print_text(args.text, args.format == "json", args.require)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(3)
