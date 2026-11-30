#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
assertion_spectrum.py — 断言谱：需求（或模块）× 8 类断言的缺口表（v1.13.0 · P0）

要解决的问题
------------
技能现有六道闸门量的都是"这条用例**写了没有 / 杀不杀得死**"：
  prescreen 14 项看结构与措辞、matrix_lint 看等价类消费、mutation_audit 看变异体、
  coverage_audit 看需求挂没挂上、defect_audit 看缺陷逃逸、score 给四维分。
**没有一道问：这条需求的预期，该断言哪几个维度。**

于是出现两个同时成立的事实（T5102 实测 2411 条）：
  · 45.75% 的预期含不可判定弱词（两月未改善）；
  · 多对象/多端场景 24 条里只有 1 条断言了"其他对象没动"（缺 95.8%）——
    而 prescreen 14 项对这 24 条**全部放行**。

本脚本把 defect_audit 里已有的 7 类断言缺口分类，从"事故复盘时"搬到"生成/评审时"，
并补上它自己也缺的第 8 类 INV（影响面不变量）。定义见 assertion_lexicon.py。

三条设计约束（都是历史教训，别改）
--------------------------------
1. **只读，默认不阻断**：退出码恒 0（--gate warn 也只多打一行警告，不改退出码）。
   11-16 的 OPC 方案被否，症结不在价值判断，而在"新增必填结构，存量库一条都填不出来"。
2. **不新增 Excel 列**：谱是报告，不是用例字段。to_excel 的列与格式一个字不动。
3. **不脑补**：required（该断哪几类）只从需求/标题文本里读得出来的推，
   读不出 3 类以上的标"需求侧信息不足"，不判用例的罪。
   PHEN 属需求侧，回填建议一律指向需求，不在用例侧凑。

两种粒度（自动选择）
------------------
· 给了 rules（requirements.json）且用例挂了 coverage_rule → **逐需求**（首选）
· 否则按「功能模块」聚合 → **模块级**（真实库常见：没有 coverage_rule 列）
  模块级不是降级凑数：它照样能指出"这个模块整体没有一条影响面断言"。

用法
----
  python scripts/assertion_spectrum.py 用例库.xlsx
  python scripts/assertion_spectrum.py 用例库.xlsx requirements.json --min-classes-per-rule 3
  python scripts/assertion_spectrum.py 用例库.xlsx --only INV,NUM -o 谱.md
  python scripts/assertion_spectrum.py 用例库.xlsx --format json
  python scripts/assertion_spectrum.py 用例库.xlsx --samples 5      # 每个缺口类给 5 条原文摘录

退出码：0 恒（--gate off 默认，只读）｜2 输入/参数错误｜3 脚本崩溃｜4 环境缺依赖
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import assertion_lexicon as L
except ImportError:                                   # 作为包被 import 时
    from . import assertion_lexicon as L              # type: ignore

VERSION = L.VERSION

DEFAULT_MIN_CLASSES = 3
DEFAULT_GAP_WARN = 0.50
DEFAULT_INV_MIN_RATIO = 0.60
DEFAULT_INV_MIN_SCENES = 3

# 「多对象/多端场景」识别：只有这类用例才**存在**影响面断言的机会。
#
# 为什么不用一个 "同步" 就完事：真实库里“同步”大量指蓝牙同步、数据同步成功，
# 与“改 A 是否波及 B”无关，宽口径筛出的分母会把 INV 覆盖率稀释成噪声。
# 这里只认**明确点名了第二个对象**的写法（其他设备/另一台/多端/批量/跨设备…）。
MULTI_SCENE = re.compile(
    r"其他设备|其它设备|其余设备|其他用户|其它用户|其余用户|另一台|另一设备|另一账号|另一用户"
    r"|其他端|其它端|多台|多端|三端|双端|跨设备|跨端"
    r"|批量(?:下发|同步|配置|修改|导入|设置|升级)|所有设备|全部设备|所有用户|全部用户"
    r"|同时登录|其他账号|家庭组|账号共享"
)


# ---------------------------------------------------------------- 读入

def norm(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "\n".join(str(x) for x in v)
    return str(v)


def load_cases(path):
    """用例读入：Excel 复用 coverage_audit 的表头别名（不维护第二套）。"""
    low = path.lower()
    if low.endswith((".xlsx", ".xlsm", ".xls")):
        import coverage_audit
        return coverage_audit.load_cases(path)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "cases" in data:
        data = data["cases"]
    if not isinstance(data, list):
        raise ValueError("用例文件需为数组，或含 cases 键的对象")
    return data


def load_rules(path):
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        for k in ("rules", "requirements", "requirement_rules"):
            if k in data:
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError("需求文件需为数组，或含 rules/requirements 键的对象")
    out = []
    for r in data:
        if not isinstance(r, dict):
            continue
        if r.get("included") is False or r.get("type") == "excluded":
            continue
        rid = r.get("id")
        text = norm(r.get("text") or r.get("rule") or r.get("requirement") or "")
        if not rid or not text:
            continue
        rr = dict(r)
        rr["text"] = text
        out.append(rr)
    return out


def case_title(c):
    for k in ("name", "title", "用例名称", "用例标题"):
        v = c.get(k)
        if v:
            return norm(v).strip()
    return ""


def case_expected(c):
    for k in ("expected", "预期结果", "预期"):
        if c.get(k):
            return norm(c.get(k))
    return ""


def case_module(c):
    return norm(c.get("module") or c.get("功能模块") or c.get("测试模块") or "").strip()


def case_priority(c):
    for k in ("priority", "测试优先级", "优先级"):
        v = norm(c.get(k)).strip().upper()
        if v in ("P0", "P1", "P2", "P3"):
            return v
    return ""


def case_ids(c):
    return {t.strip() for t in norm(c.get("coverage_rule") or c.get("需求规则") or "").split(";") if t.strip()}


def norm_mod(s):
    s = re.sub(r"^[\s.．、·\-—0-9]+", "", norm(s))
    return re.sub(r"\s+", "", s)


# ---------------------------------------------------------------- 谱计算

def _priority_of(cases, fallback=""):
    """单元优先级：取该单元用例里最高的 P0>P1>P2>P3（没有就空）。"""
    seen = [case_priority(c) for c in cases]
    for p in ("P0", "P1", "P2", "P3"):
        if p in seen:
            return p
    return fallback


def scan_scenes(cases):
    """挑出「多对象/多端场景」用例，并看其中有几条真的断言了影响面。

    为什么 INV 必须单独按场景算，而不是"单元里有一条命中就算覆盖"：
    模块级有 396 条用例，只要有 1 条写了"其他两列保持不变"，整个模块的 INV 就全绿——
    这和 coverage_audit 早期"模块名相同就算覆盖"是同一个假覆盖陷阱。
    INV 是**场景属性**，分母只能是存在第二对象的那些用例，不是模块总条数。

    返回 (scenes, hit, weak, reason)：reason 记录每条是靠哪个词被认成场景的，
    报告里要打出来——否则人工无法判断"这条到底算不算多对象场景"。
    """
    scenes, hit, weak, reason = [], [], [], {}
    for c in cases:
        blob = " ".join([case_title(c), norm(c.get("steps") or c.get("测试步骤") or "")])
        m = MULTI_SCENE.search(blob)
        if not m:
            continue
        scenes.append(c)
        reason[id(c)] = m.group(0)
        exp = case_expected(c)
        if L.detect_inv(exp)["hit"]:
            hit.append(c)
        elif L.detect_inv_weak(exp):
            weak.append(c)
    return scenes, hit, weak, reason


def _scene_object(scenes):
    """从场景用例原文里抽真实对象，用于建议文案（别一律写“其他设备”）。"""
    blob = " ".join(case_title(c) + " " + norm(c.get("steps") or "") for c in scenes)
    for pat, name in ((r"端|屏", "端"), (r"设备|台", "设备"), (r"用户", "用户"),
                      (r"账号", "账号"), (r"课程", "课程"), (r"计划", "计划"),
                      (r"记录", "记录"), (r"列|行", "列")):
        if re.search(pat, blob):
            return name
    return "对象"


def build_unit(key, label, cases, source_text, min_classes, prio="",
               inv_min_ratio=DEFAULT_INV_MIN_RATIO, inv_min_scenes=DEFAULT_INV_MIN_SCENES):
    required = L.classify_requirement(source_text)
    inv_cue = "INV" in required        # 需求侧含限定语义（仅/当前/只 + 对象）

    covered = set()
    for c in cases:
        covered |= L.classify_expected(case_expected(c))

    scenes, inv_hit, inv_weak, reason = scan_scenes(cases)
    if not scenes:
        # 没有多对象场景用例：不下"缺 INV"的结论（会给非多对象模块满屏告警），
        # 但需求侧明明写着"仅/当前"，就该有人确认一次——单列成"待确认"。
        inv_status, inv_ratio = ("cue_only" if inv_cue else "n/a"), None
    else:
        inv_ratio = len(inv_hit) / len(scenes)
        if inv_ratio >= inv_min_ratio:
            inv_status = "ok"
        elif len(scenes) < inv_min_scenes:
            inv_status = "gap_thin"          # 证据薄，但仍如实报缺口
        else:
            inv_status = "gap"

    # INV 不按"单元里出现一次就算覆盖"，而按场景比例；其余类仍按"单元内有覆盖"
    gap = {c for c in required if c != "INV" and c not in covered}
    if inv_status in ("gap", "gap_thin"):
        gap.add("INV")
        required = required | {"INV"}
    elif inv_status == "ok":
        required = required | {"INV"}

    # 展示口径：INV 只有在场景判定通过时才算"已覆盖"。
    # 否则会出现"INV 覆盖 —（无多对象场景）却显示已覆盖 INV"的自相矛盾。
    covered_out = [c for c in L.CLASS_ORDER
                   if c in covered and (c != "INV" or inv_status == "ok")]
    strong_covered = set(covered_out) & L.STRONG_CLASSES

    if not cases:
        verdict = "零用例"
    elif gap:
        # 缺口优先于"需求侧信息不足"：需求写得笼统不能掩盖已经确认的缺口。
        # 反过来的话，一个场景实存、0 条断言的单元会被标成"信息不足"，等于放它过去。
        verdict = "缺口"
    elif len(required) < min_classes:
        verdict = "需求侧信息不足"
    elif not strong_covered:
        verdict = "仅弱断言"
    else:
        verdict = "达标"

    obj = (_scene_object(scenes) if scenes
           else next((o for o in L.OBJ_NOUNS if o in source_text), ""))
    advice = []
    for c in L.CLASS_ORDER:
        if c not in gap:
            continue
        adv = L.suggest_for(c, source_text, extra_obj=obj)
        if c == "INV" and scenes:
            adv = (f"补影响面断言：其他{obj}应仍为<原值>，本次变更条数应为 1"
                   f"（该单元 {len(scenes)} 条多对象场景里仅 {len(inv_hit)} 条有）")
            if inv_weak:
                adv += (f"；另有 {len(inv_weak)} 条写成“不受影响”这类弱写法，"
                        f"方向对但判不了红，需补具体值")
        advice.append(adv)

    return {
        "key": key,
        "label": label,
        "priority": _priority_of(cases, prio),
        "case_count": len(cases),
        "required": [c for c in L.CLASS_ORDER if c in required],
        "covered": covered_out,
        "gap": [c for c in L.CLASS_ORDER if c in gap],
        "verdict": verdict,
        "obj": obj,
        "inv_status": inv_status,
        "inv_scene_total": len(scenes),
        "inv_scene_hit": len(inv_hit),
        "inv_weak": len(inv_weak),
        "inv_ratio": inv_ratio,
        "advice": advice[:2],
        "cases": cases,
        "scenes": scenes,
        "scene_reason": reason,
        "scene_hit_ids": {id(c) for c in inv_hit},
    }


def build_spectrum(cases, rules, min_classes=DEFAULT_MIN_CLASSES,
                   only=None, gap_warn=DEFAULT_GAP_WARN,
                   inv_min_ratio=DEFAULT_INV_MIN_RATIO,
                   inv_min_scenes=DEFAULT_INV_MIN_SCENES):
    rules = rules or []
    only = set(only or [])
    kw = dict(inv_min_ratio=inv_min_ratio, inv_min_scenes=inv_min_scenes)

    if rules:
        rule_ids = {r["id"] for r in rules}
        explicit = any(case_ids(c) for c in cases)
        by_rule = defaultdict(list)
        matched_by = "coverage_rule"

        if explicit:
            for c in cases:
                for rid in case_ids(c) & rule_ids:
                    by_rule[rid].append(c)
            # 有些规则完全没人挂：若规则自带 module，就按模块兜底（并标注）
            module_fallback = [r for r in rules if not by_rule[r["id"]] and norm_mod(r.get("module"))]
            if module_fallback:
                matched_by = "coverage_rule+module"
                for r in module_fallback:
                    rm = norm_mod(r.get("module"))
                    by_rule[r["id"]] = [c for c in cases
                                        if rm and (rm in norm_mod(case_module(c))
                                                   or norm_mod(case_module(c)) in rm)]
        else:
            # 库里一条 coverage_rule 都没有 → 逐需求模式无意义，按模块聚合（如实标注）
            matched_by = "module"
            for r in rules:
                rm = norm_mod(r.get("module"))
                if rm:
                    by_rule[r["id"]] = [c for c in cases
                                        if rm in norm_mod(case_module(c))
                                        or norm_mod(case_module(c)) in rm]

        rows = [build_unit(r["id"], r["text"][:40], by_rule[r["id"]], r["text"],
                           min_classes, norm(r.get("priority")).upper(), **kw)
                for r in rules]
        mode = f"逐需求（匹配方式：{matched_by}）"
    else:
        groups = defaultdict(list)
        for c in cases:
            groups[case_module(c) or "（未填模块）"].append(c)
        rows = []
        for mod, cs in groups.items():
            # 模块级的"该断什么"来自该模块所有标题：标题是这批用例想验什么的自述
            src = "；".join(case_title(c) for c in cs[:200])
            rows.append(build_unit(mod, mod, cs, src, min_classes, **kw))
        mode = "模块聚合（用例库无 coverage_rule，未提供需求清单）"

    if only:
        for r in rows:
            r["gap"] = [c for c in r["gap"] if c in only]
            r["required"] = [c for c in r["required"] if c in only]
            r["covered"] = [c for c in r["covered"] if c in only]
            if r["verdict"] == "缺口" and not r["gap"]:
                r["verdict"] = "达标"

    stat = Counter(r["verdict"] for r in rows)
    gap_dist = Counter()
    for r in rows:
        for c in r["gap"]:
            gap_dist[c] += 1

    scenes = sum(r["inv_scene_total"] for r in rows)
    scene_hit = sum(r["inv_scene_hit"] for r in rows)
    scene_weak = sum(r["inv_weak"] for r in rows)

    # 全库逐类覆盖率：模块级"至少有一条命中"几乎必然全绿，没有区分力；
    # 换成"含该类断言的用例占比"才有信息量——也是 P1 校准词表的依据。
    cls_hit = Counter()
    for c in cases:
        for cls in L.classify_expected(case_expected(c)):
            cls_hit[cls] += 1
    class_cov = [(c, cls_hit[c], (cls_hit[c] / len(cases)) if cases else 0.0)
                 for c in L.CLASS_ORDER if c != "PHEN"]

    total = len(rows) or 1
    return {
        "generated_at": None,
        "version": VERSION,
        "mode": mode,
        "case_total": len(cases),
        "unit_total": len(rows),
        "verdicts": dict(stat),
        "gap_rate": (total - stat.get("达标", 0)) / total,
        "gap_dist": [(c, gap_dist[c]) for c in L.CLASS_ORDER if gap_dist[c]],
        "class_coverage": class_cov,
        "inv_scene_total": scenes,
        "inv_scene_hit": scene_hit,
        "inv_weak": scene_weak,
        "inv_ratio": (scene_hit / scenes) if scenes else None,
        "rows": rows,
        "gap_warn": gap_warn,
    }


# ---------------------------------------------------------------- 输出

def _clip(s, n=100):
    s = re.sub(r"\s+", " ", norm(s)).strip()
    return s[:n] + ("…" if len(s) > n else "")


def _verdict_mark(v):
    return {"达标": "✅ 达标", "缺口": "⚠️ 缺口", "仅弱断言": "⚠️ 仅弱断言",
            "需求侧信息不足": "· 需求侧信息不足", "零用例": "· 零用例"}.get(v, v)


def render_markdown(res, samples=3, scene_limit=30):
    a = []
    st = res["verdicts"]
    a.append("# 断言谱（Assertion Spectrum）")
    a.append("")
    a.append(f"> 口径：需求/模块 × 8 类断言（定义见 `scripts/assertion_lexicon.py`）"
             f"｜技能版本 v{res['version']}")
    a.append(f"> 粒度：{res['mode']}｜用例 {res['case_total']} 条 → 单元 {res['unit_total']} 个")
    a.append("> **只读报告，不阻断任何导出**（本脚本退出码恒 0）")
    a.append("")
    a.append("## 一、总览")
    a.append("")
    a.append("| 判定 | 单元数 | 占比 |")
    a.append("|---|---|---|")
    for k in ("达标", "缺口", "仅弱断言", "需求侧信息不足", "零用例"):
        if st.get(k):
            a.append(f"| {k} | {st[k]} | {100.0 * st[k] / max(res['unit_total'], 1):.1f}% |")
    a.append(f"| **合计** | {res['unit_total']} | 100% |")
    a.append("")
    if res["inv_scene_total"]:
        r = res["inv_ratio"]
        a.append(f"**影响面（INV）总览**：多对象/多端场景用例 {res['inv_scene_total']} 条，"
                 f"其中 {res['inv_scene_hit']} 条断言了“其他对象没动”（覆盖率 {100 * r:.1f}%）"
                 + (f"，另有 {res['inv_weak']} 条写成“不受影响”这类弱写法（方向对、判不了红）"
                    if res.get("inv_weak") else "。"))
        a.append("")
        a.append("> INV 的分母只能是**场景用例**，不是模块总条数——"
                 "否则一条用例写了“其他列表不变”，整个模块的 INV 就全绿，那是假覆盖。")
        a.append("> 别和下方“逐类覆盖率”里的 INV 混着看：那张表数的是**全库含 INV 写法的用例**"
                 "（含同对象不变、失败后回退），分母是全库条数；这里是多对象场景，分母是场景条数。")
        a.append("")
    if res["gap_dist"]:
        a.append("**缺口类分布**（一个单元可能同时缺多类）：")
        a.append("")
        a.append("| 类 | 含义 | 缺失单元数 |")
        a.append("|---|---|---|")
        for c, n in res["gap_dist"]:
            a.append(f"| {L.describe(c)} | {L.ASSERTION_CLASSES[c]['desc']} | {n} |")
        a.append("")

    if res.get("class_coverage"):
        a.append("**各类断言在全库的用例覆盖率**（含该类断言的用例 / 全部用例）：")
        a.append("")
        a.append("| 类 | 强度 | 含该类断言用例 | 占比 |")
        a.append("|---|---|---|---|")
        for c, n, rate in res["class_coverage"]:
            a.append(f"| {L.describe(c)} | {L.ASSERTION_CLASSES[c]['strength']} | {n} | {100 * rate:.1f}% |")
        a.append("")
        a.append("> 模块级“至少有一条命中”几乎必然全绿，所以谱表里 NUM/ACT 这类看着都覆盖；"
                 "上表才是真实密度。ACT/NEG 靠词表命中，覆盖率天然偏高"
                 "（“保存/同步/记录”“不/无”几乎无处不在），**不能当作断言质量好的证据**；"
                 "P1 校准词表时以上表为依据。")
        a.append("")

    a.append("## 二、谱表")
    a.append("")
    a.append("| 单元 | 优先级 | 用例 | 多对象场景 | INV 覆盖 | 已覆盖类 | 缺口 | 判定 |")
    a.append("|---|---|---|---|---|---|---|---|")
    for r in res["rows"]:
        cov = "、".join(r["covered"]) or "—"
        gap = "、".join(r["gap"]) or "—"
        if "INV" in r["gap"] and r["inv_status"] == "gap_thin":
            gap = gap.replace("INV", f"INV(仅{r['inv_scene_total']}条场景)")
        scene = f"{r['inv_scene_hit']}/{r['inv_scene_total']}" if r["inv_scene_total"] else "—"
        invp = f"{100 * r['inv_ratio']:.0f}%" if r["inv_ratio"] is not None else "—"
        if r["inv_weak"]:
            invp += f" +弱{r['inv_weak']}"
        a.append(f"| {r['label'][:34]} | {r['priority'] or '—'} | {r['case_count']} | "
                 f"{scene} | {invp} | {cov} | {gap} | {_verdict_mark(r['verdict'])} |")
    a.append("")

    # 缺口明细：按类分组，附原文摘录（证明“真没有”，不是脚本看漏）
    a.append("## 三、缺口明细（按类）")
    a.append("")
    gap_rows = [r for r in res["rows"] if r["gap"]]
    if not gap_rows:
        a.append("无缺口。")
        a.append("")
    for cls in L.CLASS_ORDER:
        rs = [r for r in gap_rows if cls in r["gap"]]
        if not rs:
            continue
        d = L.ASSERTION_CLASSES[cls]
        a.append(f"### {cls} {d['name']}（{len(rs)} 个单元）")
        a.append("")
        a.append(f"> 该断什么：{d['desc']}")
        a.append("")
        for r in rs[:12]:
            a.append(f"- **{r['label'][:34]}**（{r['case_count']} 条用例，{r['priority'] or '无优先级'}）")
            for adv in r["advice"]:
                a.append(f"  - 建议：{adv}")
            # 原文摘录：让评审的人看到“确实没有”，而不是相信脚本
            pool = [c for c in r["scenes"] if id(c) not in r["scene_hit_ids"]] if cls == "INV" else r["cases"]
            shown = 0
            for c in pool:
                exp = case_expected(c)
                if not exp:
                    continue
                a.append(f"  - 原文（{case_title(c)[:26]}）：{_clip(exp, 90)}")
                shown += 1
                if shown >= samples:
                    break
        if len(rs) > 12:
            a.append(f"- …另有 {len(rs) - 12} 个单元，见 JSON 输出")
        a.append("")

    # 待确认：需求写了"仅/当前/只"，但库里一条多对象场景都没有
    cue_rows = [r for r in res["rows"] if r["inv_status"] == "cue_only"]
    if cue_rows:
        a.append("### 待确认：需求含限定语义，但库里没有多对象场景用例")
        a.append("")
        a.append("> 这些单元的需求写着“仅/当前/只”，理论上应该有“其他对象没被波及”的断言；"
                 "但用例里连一句多对象场景都没有，脚本**不下缺口结论**，只提请确认："
                 "是真只有一个对象，还是场景漏设计了。")
        a.append("")
        for r in cue_rows[:12]:
            a.append(f"- **{r['label'][:34]}**（{r['case_count']} 条用例）："
                     f"先确认是否真存在第二个{r.get('obj') or '对象'}；"
                     f"若存在，补“其他{r.get('obj') or '对象'}应仍为<原值>”")
        if len(cue_rows) > 12:
            a.append(f"- …另有 {len(cue_rows) - 12} 个单元")
        a.append("")

    # 多对象场景逐条清单：这是能直接返工的东西
    a.append("## 四、多对象场景清单（缺 INV，可逐条返工）")
    a.append("")
    miss = []
    for r in res["rows"]:
        for c in r["scenes"]:
            if id(c) not in r["scene_hit_ids"]:
                miss.append((r, c))
    if not miss:
        a.append("无缺 INV 的多对象场景用例。")
        a.append("")
    else:
        a.append(f"共 {len(miss)} 条，下表列前 {min(len(miss), scene_limit)} 条。"
                 f"补断言时**在原 expected 里加一句**，不新增用例。")
        a.append("")
        a.append("| # | 模块 | 用例 | 命中依据 | 现有预期（摘录） |")
        a.append("|---|---|---|---|---|")
        for i, (r, c) in enumerate(miss[:scene_limit], 1):
            why = r["scene_reason"].get(id(c), "")
            a.append(f"| {i} | {r['label'][:20]} | {case_title(c)[:30]} | {why} | "
                     f"{_clip(case_expected(c), 70)} |")
        if len(miss) > scene_limit:
            a.append(f"| … | | 另有 {len(miss) - scene_limit} 条 | | |")
        a.append("")
        a.append("> “命中依据”是该用例被判成多对象场景的那个词。若它其实不是多对象场景"
                 "（例如“批量导出”），请直接忽略该行——这类误判不会影响其他单元的判决。")
        a.append("")

    # 抽检样本：达标项也要给证据，否则无法人工核验判决
    a.append("## 五、达标项的证据（供人工复核）")
    a.append("")
    ok_rows = [r for r in res["rows"] if r["verdict"] == "达标"]
    if not ok_rows:
        a.append("无达标项。")
        a.append("")
    for r in ok_rows[:12]:
        hits = []
        for c in r["cases"]:
            exp = case_expected(c)
            got = L.classify_expected(exp) & set(r["required"])
            if got:
                hits.append(f"{case_title(c)[:22]} → 命中 {'、'.join(sorted(got))}：{_clip(exp, 70)}")
            if len(hits) >= 2:
                break
        a.append(f"- **{r['label'][:34]}**（{r['case_count']} 条，覆盖 {'、'.join(r['covered'])}）")
        for h in hits:
            a.append(f"  - {h}")
    a.append("")

    a.append("## 六、怎么用这份谱")
    a.append("")
    a.append("1. 先看 `INV` 缺口——这一类现有 6 道闸门全部放行，是最大盲区。")
    a.append("2. 补断言优先在**已有用例**的 expected 里加，**不新增用例**"
             "（defect_loop.md 既有口径）。")
    a.append("3. `需求侧信息不足` 的单元不要改用例，退回需求补“错成什么样”（PHEN）。")
    a.append("4. 标 `(仅N条场景)` 的 INV 缺口样本太少，先确认场景是否真的存在，再决定补不补。")
    a.append("")
    return "\n".join(a)


def render_json(res):
    out = dict(res)
    drop = ("cases", "scenes", "scene_hit_ids", "scene_reason")
    out["rows"] = [{k: v for k, v in r.items() if k not in drop} for r in res["rows"]]
    # 抽检样本单独给，避免把 2400 条用例塞进 JSON
    out["samples"] = []
    for r in res["rows"]:
        if not r["gap"]:
            continue
        for c in r["cases"][:2]:
            out["samples"].append({
                "unit": r["key"], "gap": r["gap"], "case": case_title(c),
                "expected": _clip(case_expected(c), 160),
            })
    return json.dumps(out, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="断言谱：需求/模块 × 8 类断言的缺口表（只读，不阻断）")
    ap.add_argument("cases", help="用例库（.xlsx 或 test_cases.json）")
    ap.add_argument("rules", nargs="?", help="需求清单 requirements.json（可选）")
    ap.add_argument("--min-classes-per-rule", type=int, default=DEFAULT_MIN_CLASSES,
                    help=f"单条需求至少要能读出几类断言，否则标“需求侧信息不足”（默认 {DEFAULT_MIN_CLASSES}）")
    ap.add_argument("--strict-inv", action="store_true",
                    help="（已废弃，保留兼容）INV 改为按场景比例判定后不再需要此开关")
    ap.add_argument("--inv-min-ratio", type=float, default=DEFAULT_INV_MIN_RATIO,
                    help=f"多对象场景里 INV 覆盖率低于此值算缺口（默认 {DEFAULT_INV_MIN_RATIO}）")
    ap.add_argument("--inv-min-scenes", type=int, default=DEFAULT_INV_MIN_SCENES,
                    help=f"场景少于 N 条时缺口标“样本少”（默认 {DEFAULT_INV_MIN_SCENES}）")
    ap.add_argument("--scene-limit", type=int, default=30,
                    help="多对象场景清单最多列几条（默认 30）")
    ap.add_argument("--only", help="只看这几类缺口，逗号分隔，如 INV,NUM")
    ap.add_argument("--samples", type=int, default=3, help="每个缺口类给几条原文摘录（默认 3）")
    ap.add_argument("--gate", choices=["off", "warn"], default="off",
                    help="off=纯报告（默认）；warn=缺口率超线时多打一行警告（退出码仍 0）")
    ap.add_argument("--gap-warn", type=float, default=DEFAULT_GAP_WARN, help="warn 模式的告警线（默认 0.5）")
    ap.add_argument("--format", choices=["md", "json"], default="md")
    ap.add_argument("-o", "--out", help="报告输出路径（默认打印到 stdout）")
    args = ap.parse_args(argv)

    only = [c.strip().upper() for c in (args.only or "").split(",") if c.strip()]
    bad = [c for c in only if c not in L.ASSERTION_CLASSES]
    if bad:
        print(f"[错误] 未知断言类：{','.join(bad)}（可选：{','.join(L.CLASS_ORDER)}）", file=sys.stderr)
        return 2

    try:
        cases = load_cases(args.cases)
    except FileNotFoundError:
        print(f"[错误] 用例文件不存在：{args.cases}", file=sys.stderr)
        return 2
    except ImportError as e:
        print(f"[环境] 读 Excel 需要 openpyxl（{e}）。换含 openpyxl 的解释器重跑："
              f"C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe",
              file=sys.stderr)
        return 4
    except Exception as e:
        print(f"[错误] 读取用例库失败：{e}", file=sys.stderr)
        return 2

    if not cases:
        print("[错误] 未解析到任何用例（检查表头是否含 功能模块/用例名称/预期结果）", file=sys.stderr)
        return 2

    try:
        rules = load_rules(args.rules)
    except Exception as e:
        print(f"[错误] 读取需求清单失败：{e}", file=sys.stderr)
        return 2

    res = build_spectrum(cases, rules, args.min_classes_per_rule,
                         only, args.gap_warn,
                         args.inv_min_ratio, args.inv_min_scenes)
    from datetime import datetime
    res["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    text = (render_json(res) if args.format == "json"
            else render_markdown(res, args.samples, args.scene_limit))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"[✓] 断言谱已写入 {args.out}")
    else:
        print(text)

    st = res["verdicts"]
    print(f"    {res['unit_total']} 个单元：达标 {st.get('达标', 0)} / 缺口 {st.get('缺口', 0)} / "
          f"仅弱断言 {st.get('仅弱断言', 0)} / 需求侧信息不足 {st.get('需求侧信息不足', 0)} / "
          f"零用例 {st.get('零用例', 0)}；缺口类 "
          f"{'、'.join(f'{c}×{n}' for c, n in res['gap_dist']) or '无'}", file=sys.stderr)

    if args.gate == "warn" and res["gap_rate"] > args.gap_warn:
        print(f"[警告] 缺口率 {100 * res['gap_rate']:.1f}% 高于 {100 * args.gap_warn:.0f}%"
              f"（warn 模式不阻断，退出码仍 0）", file=sys.stderr)

    # 模块聚合模式是从标题推"该断什么"，标题写得笼统时读不出 3 类——这是数据特征，
    # 不是工具坏了。过半单元都这样时必须说一句，否则用户会以为谱没用。
    n_info = st.get("需求侧信息不足", 0)
    if res["unit_total"] and n_info / res["unit_total"] > 0.5:
        print(f"[提示] {n_info}/{res['unit_total']} 个单元读不出 3 类断言要求"
              f"（标题信息量不足）。可试 --min-classes-per-rule 2，"
              f"或提供 requirements.json 走逐需求模式。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    # 退出码：0=只读通过（恒 0）/ 2=输入·参数错 / 3=脚本崩溃 / 4=环境缺依赖。
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n[内部错误] assertion_spectrum.py 自身崩溃（exit 3），不是用例质量问题。",
              file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)
