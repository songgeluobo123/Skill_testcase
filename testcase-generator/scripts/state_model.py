#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""state_model.py — 状态模型（Step 3.6 中间产物）的 lint / cover / render

为什么需要它
------------
技能里六种设计方法，五种都有机械判据，只有「状态迁移法」既没有产物也没有度量：
`quality_prescreen.md` 第 12 项原文写着"场景法 / 状态迁移法 / 错误推测 → 无结构化判据 →
不检查"。于是同一条需求，写 6 条只覆盖主流程的用例、和写 6 条补齐回滚与往返的用例，
在预审、评分、变异三道闸门上的输出可以**逐字相同**（实测 0-switch 71% vs 100%、
1-switch 56% vs 100%，全部不可见）。

本脚本把这件事变成算术：先要一张状态图，再数"这几条边有没有用例走过"。

三个子命令
----------
  lint    查模型自身（不可达 / 无入边 / 无出边 / 缺动作 / 非法对未声明 / 编造 R-ID）
  cover   查用例覆盖（状态 / 0-switch / 1-switch / 非法尝试 / round-trip）
  render  把模型渲染成 Markdown，供检查点⓪人审

模型格式（state_model.json，**唯一事实来源**）
--------------------------------------------
  {
    "module": "设备端-OTA升级",
    "requirement_rules": ["R-OTA-01", "R-OTA-02"],
    "states": [{"id":"S1","name":"待机","initial":true},
               {"id":"S5","name":"回滚中","terminal":true}],
    "transitions": [{"id":"T1","from":"S1","event":"开始升级","to":"S2",
                     "guard":"电量≥30%","action":"进度从 0% 增长","rule":"R-OTA-01"}],
    "invalid":     [{"id":"X1","from":"S5","event":"点击取消","to":"S5",
                     "expect":"无响应，回滚不可中断","rule":"R-OTA-02"}]
  }

  · states / transitions / invalid 里的 from·to 可写状态 **id 或名称**（内部统一成 id）
  · 迁移 id 必须显式写：用例的 `state_path` 靠它回指（"从 A 切到 B" 这种文本推断不做，
    上一期断言谱已经证明词面判定的精确率只有 50%——状态迁移是设计意图，不是措辞）
  · `action` 是"这条边走过去时看得见什么"。没有它，只写得出"升级成功"，
    写不出"回滚成功但没发告警"这类半缺陷（Richard Seidl 的原话）

用例侧只加一个**可选**字段，缺省即"未归因"（向后兼容，老库不用改）：
  {"id": "TC-OTA-003", "state_path": ["T1","T2","T5","T6"]}
  也认 "T1→T2→T5" 字符串与 "T1,T2,T5" 逗号分隔。

退出码（与全技能一致）
----------------------
  0 通过（可带告警）｜1 不达标｜2 输入/参数错误｜3 脚本自身崩溃
  分工要点：lint 把模型缺陷当**结论**（exit 1，逐条列出）；
            cover 遇到不成立的模型则**拒绝出数**（exit 2，先修模型再谈覆盖）。
            这两种"跑不起来"的原因完全不同，混用会把修模型的人引去改用例。

为什么行尾全是新增/可选
----------------------
  默认 15 列导出、预审 14 项、评分四维一律不动。状态维度只在自己这一层做算术，
  想用就 `--with-state` / `state_model.py cover`，不想用完全不触发。
"""
import argparse
import io
import json
import re
import sys

# 路径写法容忍："T1→T2"、"T1->T2"、"T1,T2"、"T1 T2"
SPLIT_PATH = re.compile(r"[→>\-；;,，\s]+")
REQ_RULE = re.compile(r"R-[0-9A-Za-z_.\-]+")

# 缺 action / 缺 expect 这类"模型不全"默认只告警（Step 3.6 建模型阶段本来就是粗的）；
# 检查点⓪ 人审必须用 --strict，此时升为阻断。
WARN_CODES_STRICT_BLOCK = {"M6", "M7c"}


class ModelUnusable(Exception):
    """模型结构不成立（缺 id、引用未声明状态、空迁移…），cover 无法出数。"""

    def __init__(self, msgs):
        self.msgs = msgs if isinstance(msgs, list) else [str(msgs)]
        super().__init__("；".join(self.msgs))


def ss(v):
    return "" if v is None else str(v).strip()


class Model(object):
    """解析宽松、判定严格：解析阶段把结构问题攒进 self.errors，不中途抛。

    中途抛的坏处：模型里有两个笔误时，人只看得到第一个，改完再跑又看到第二个——
    一轮一轮挤牙膏。lint 的职责是一次把话说完。
    """

    def __init__(self, raw):
        if not isinstance(raw, dict):
            raise ModelUnusable("模型文件顶层必须是 JSON 对象（含 states / transitions）")
        self.errors = []            # [(code, msg)]
        self.module = ss(raw.get("module"))
        self.requirement_rules = [ss(x) for x in (raw.get("requirement_rules") or []) if ss(x)]

        # ---------- 状态 ----------
        self.states = []
        self.sid, self.by_name = {}, {}
        for i, st in enumerate(raw.get("states") or [], 1):
            if isinstance(st, str):
                st = {"name": st}
            if not isinstance(st, dict):
                self.errors.append(("M2", "states 第 %d 项既不是字符串也不是对象" % i))
                continue
            sid = ss(st.get("id")) or "S%d" % i
            name = ss(st.get("name")) or sid
            if sid in self.sid:
                self.errors.append(("M2", "状态 id 重复：`%s`" % sid))
                continue
            if name in self.by_name:
                self.errors.append(("M2", "状态名称重复：`%s`（id 分别是 %s / %s）"
                                    % (name, self.by_name[name]["id"], sid)))
                continue
            node = {"id": sid, "name": name,
                    "initial": bool(st.get("initial")), "terminal": bool(st.get("terminal"))}
            self.states.append(node)
            self.sid[sid] = node
            self.by_name[name] = node
        if not self.states:
            self.errors.append(("M1", "states 为空：至少要有 1 个状态"))

        # ---------- 迁移 ----------
        self.transitions = []
        self.tmap = {}
        for i, tr in enumerate(raw.get("transitions") or [], 1):
            if not isinstance(tr, dict):
                self.errors.append(("M2", "transitions 第 %d 项不是对象" % i))
                continue
            tid = ss(tr.get("id"))
            if not tid:
                self.errors.append(
                    ("M2", "transitions 第 %d 项缺 id —— 迁移必须显式写 id，"
                           "用例的 state_path 靠它回指" % i))
                continue
            if tid in self.tmap:
                self.errors.append(("M2", "迁移 id 重复：`%s`" % tid))
                continue
            frm = self._ref(tr.get("from"), "迁移 %s 的 from" % tid)
            to = self._ref(tr.get("to"), "迁移 %s 的 to" % tid)
            ev = ss(tr.get("event"))
            if not ev:
                self.errors.append(("M2", "迁移 `%s` 缺 event（边靠「状态+事件」定位）" % tid))
            if not frm or not to:
                continue
            node = {"id": tid, "from": frm, "to": to, "event": ev,
                    "guard": ss(tr.get("guard")), "action": ss(tr.get("action")),
                    "rule": ss(tr.get("rule")), "kind": "legal", "expect": ""}
            self.transitions.append(node)
            self.tmap[tid] = node
        if not self.transitions:
            self.errors.append(("M1", "transitions 为空：没有迁移就没有可覆盖的边，"
                                      "模型等于没建"))

        # ---------- 非法迁移 ----------
        self.invalid = []
        for i, iv in enumerate(raw.get("invalid") or [], 1):
            if not isinstance(iv, dict):
                self.errors.append(("M2", "invalid 第 %d 项不是对象" % i))
                continue
            tid = ss(iv.get("id"))
            if not tid:
                self.errors.append(("M2", "invalid 第 %d 项缺 id（非法边同样要能回指）" % i))
                continue
            if tid in self.tmap:
                self.errors.append(("M2", "非法迁移 id `%s` 与合法迁移重名" % tid))
                continue
            frm = self._ref(iv.get("from"), "非法迁移 %s 的 from" % tid)
            to = self._ref(iv.get("to"), "非法迁移 %s 的 to" % tid) if ss(iv.get("to")) else frm
            ev = ss(iv.get("event"))
            if not ev:
                self.errors.append(("M2", "非法迁移 `%s` 缺 event" % tid))
            if not frm:
                continue
            node = {"id": tid, "from": frm, "to": to or frm, "event": ev,
                    "guard": "", "action": "", "expect": ss(iv.get("expect")),
                    "rule": ss(iv.get("rule")), "kind": "invalid"}
            self.invalid.append(node)
            self.tmap[tid] = node

        self.legal_pairs = self._pairs()

    # ---------- 工具 ----------
    def _ref(self, v, where):
        t = ss(v)
        if not t:
            self.errors.append(("M2", "%s 为空" % where))
            return None
        if t in self.sid:
            return t
        if t in self.by_name:
            return self.by_name[t]["id"]
        self.errors.append(("M2", "%s 引用了未声明的状态 `%s`" % (where, t)))
        return None

    def _pairs(self):
        """合法相邻对：a.to == b.from（1-switch 的分母）。"""
        pairs = []
        for a in self.transitions:
            for b in self.transitions:
                if self.tmap[a["id"]]["to"] == b["from"]:
                    pairs.append((a["id"], b["id"]))
        return pairs

    def name_of(self, sid):
        n = self.sid.get(sid)
        return n["name"] if n else sid

    def initials(self):
        return [x["id"] for x in self.states if x["initial"]]

    def reachable(self):
        """从初始状态沿合法迁移做 BFS。没有初始状态时返回 None（不可判定）。"""
        ini = self.initials()
        if not ini:
            return None
        out = set(ini)
        changed = True
        while changed:
            changed = False
            for t in self.transitions:
                if t["from"] in out and t["to"] not in out:
                    out.add(t["to"])
                    changed = True
        return out


# ============================ lint ============================

def lint_model(model, args, rule_ids=None):
    """返回 (issues, stats)。issues 元素 = (level, code, msg)，level: block/warn。"""
    issues = []
    strict = args.strict

    # M1/M2 结构问题（解析期收集）
    for code, msg in model.errors:
        issues.append(("block", code, msg))

    # M3 初始状态必须恰好 1 个
    ini = model.initials()
    if len(ini) == 0 and model.states:
        issues.append(("block", "M3", "没有标 initial 的状态——覆盖算术没有起点，"
                                    "所有可达性判断都做不了"))
    elif len(ini) > 1:
        issues.append(("block", "M3", "%d 个状态标了 initial（%s）——一个模型只能有一个入口，"
                                    "多个入口说明混进了两条业务流"
                                    % (len(ini), "、".join(model.name_of(x) for x in ini))))

    # M4 不可达状态（人最容易写出来的错：画了一条"回滚中"却没有任何边指向它）
    reach = model.reachable()
    if reach is not None:
        out_ids = {t["from"] for t in model.transitions}
        for st in model.states:
            if st["id"] not in reach:
                why = ("且没有任何迁移指向它" if st["id"] not in out_ids
                       else "有出边但没有入边")
                issues.append(("block", "M4",
                               "状态 `%s` 从初始状态不可达（%s）——要么补边，要么删状态；"
                               "留着它会让覆盖率的分母虚高" % (st["name"], why)))

    # M5 非终态无出边（死胡同）
    has_out = {t["from"] for t in model.transitions}
    for st in model.states:
        if st["id"] not in has_out and not st["terminal"]:
            issues.append(("warn", "M5",
                           "状态 `%s` 没有出边也没标 terminal——如果它确实是终点，"
                           "加 \"terminal\": true；否则这里就是漏写的迁移" % st["name"]))

    # M6 迁移缺动作（本工具最想要的一条：没有可观测结果的边，写不出断言）
    for t in model.transitions:
        if not t["action"]:
            issues.append(("warn" if not strict else "block", "M6",
                           "迁移 `%s`（%s → %s）缺 action：这条边走过后**看得见什么**？"
                           "没有它只能断言「成功/失败」，写不出「回滚成功但没发告警」"
                           % (t["id"], model.name_of(t["from"]), model.name_of(t["to"]))))

    # M7 非法迁移
    legal_key = {(t["from"], t["event"]): t["id"] for t in model.transitions}
    for x in model.invalid:
        k = (x["from"], x["event"])
        if k in legal_key:
            issues.append(("block", "M7a",
                           "非法迁移 `%s`（%s · %s）与合法迁移 `%s` 同一个「状态+事件」——"
                           "同一个输入不可能既合法又非法，其中一条写错了"
                           % (x["id"], model.name_of(x["from"]), x["event"], legal_key[k])))
        if not x["expect"]:
            issues.append(("warn" if not strict else "block", "M7c",
                           "非法迁移 `%s`（%s · %s）缺 expect：系统应当**拒绝**成什么样？"
                           "（状态不变？提示什么？记不记日志？）"
                           % (x["id"], model.name_of(x["from"]), x["event"])))
    if model.transitions and not model.invalid:
        issues.append(("warn", "M7b",
                       "没有任何非法迁移声明——状态表里那些空格子（不该发生的事件）"
                       "正是「系统应当拒绝」的用例来源，Guru99 把这列为建表的理由"))

    # M8 需求绑定（编造 R-ID 是矩阵 L4 已经拦过的老问题，这里同一口径）
    unbound = []
    for t in model.transitions + model.invalid:
        if not t["rule"]:
            unbound.append(t["id"])
        elif rule_ids is not None:
            for rid in REQ_RULE.findall(t["rule"]):
                if rid not in rule_ids:
                    issues.append(("block", "M8",
                                   "迁移 `%s` 绑的 `%s` 不在需求清单内" % (t["id"], rid)))
    if unbound:
        # 聚成一条：14 条边各刷一行只会把真正的阻断项挤出屏幕
        issues.append(("warn", "M8",
                       "%d 条迁移未绑 rule（R-ID）：%s——绑不上 R-ID 的边，多半是凭想象画的"
                       % (len(unbound), "、".join("`%s`" % x for x in unbound[:12])
                          + ("…" if len(unbound) > 12 else ""))))

    # M9 重复边（同一 from+event+to 写两遍：常见于把"重试"当独立边）
    seen = {}
    for t in model.transitions:
        k = (t["from"], t["event"], t["to"])
        if k in seen:
            issues.append(("warn", "M9", "迁移 `%s` 与 `%s` 完全重复（%s · %s → %s）"
                           % (t["id"], seen[k], model.name_of(t["from"]), t["event"],
                              model.name_of(t["to"]))))
        else:
            seen[k] = t["id"]

    stats = {
        "module": model.module,
        "states": len(model.states),
        "transitions": len(model.transitions),
        "pairs": len(model.legal_pairs),
        "invalid": len(model.invalid),
        "initial": len(ini),
    }
    return issues, stats


def render_lint(issues, stats, args):
    blocks = [i for i in issues if i[0] == "block"]
    warns = [i for i in issues if i[0] == "warn"]
    L = ["# 状态模型 Lint 报告\n", "## 一、总览\n", "| 指标 | 值 |", "|---|---|"]
    L.append("| 模块 | %s |" % (stats["module"] or "（未声明）"))
    L.append("| 状态 / 合法迁移 / 迁移对 / 非法声明 | %d / %d / %d / %d |"
             % (stats["states"], stats["transitions"], stats["pairs"], stats["invalid"]))
    L.append("| 初始状态数 | %d |" % stats["initial"])
    L.append("| 档位 | **%s** |" % ("strict（缺动作/缺期望即阻断）" if args.strict else "default"))
    L.append("| 阻断项 / 告警项 | %d / %d |\n" % (len(blocks), len(warns)))

    if blocks:
        L.append("## 二、阻断项（模型不成立，先修再谈覆盖）\n")
        for _, code, msg in blocks:
            L.append("- `%s` %s" % (code, msg))
        L.append("")
    if warns:
        L.append("## 三、告警\n")
        for _, code, msg in warns:
            L.append("- `%s` %s" % (code, msg))
        L.append("")

    L.append("## 四、结论\n")
    if blocks:
        L.append("**不通过**：%d 项阻断。模型错 → 覆盖算术全错，"
                 "而「看起来完整」的模型比缺失的模型更危险，必须先修。" % len(blocks))
    elif warns:
        L.append("**通过（带 %d 条告警）**：可以进 Step 5 生成用例；"
                 "但检查点⓪ 人审时应把告警逐条消掉，尤其是 `M6` 缺动作。" % len(warns))
    else:
        L.append("**通过**：模型结构完整、边有动作、非法边已声明。")
    return "\n".join(L)


# ============================ cover ============================

def normalize_path(raw):
    """state_path → [迁移 id]。空值返回 []（= 未归因，与"写了但写错"区分开）。"""
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        out = []
        for x in raw:
            out.extend(normalize_path(x))
        return out
    return [x for x in SPLIT_PATH.split(str(raw)) if x]


def case_id_of(c):
    return ss(c.get("id") or c.get("用例编号") or c.get("case_id"))


def analyze(model, cases, module_re=None):
    """返回覆盖分析结果 dict。刻意不做文本推断：只认显式 state_path。"""
    unknown = []            # [(case_id, [坏 id])]
    attributed = []         # [(case_id, [tid])]
    for c in cases:
        if not isinstance(c, dict):
            continue
        cid = case_id_of(c)
        path = normalize_path(c.get("state_path"))
        if not path:
            continue
        bad = [p for p in path if p not in model.tmap]
        if bad:
            unknown.append((cid, bad))
            continue
        attributed.append((cid, path))

    covered_legal, covered_pairs, covered_invalid = set(), set(), set()
    # 只由"走过的边"推状态，不用 initial 兜底：一条路径都没有时报 20% 状态覆盖
    # 会让人以为"至少测了个开头"，这是虚高。
    states_seen = set()
    per_trans = {}          # tid -> [case_id]
    round_trips = []        # (case_id, [tid])
    broken = []             # (case_id, i, a, b)

    for cid, path in attributed:
        for tid in path:
            node = model.tmap[tid]
            if node["kind"] == "legal":
                covered_legal.add(tid)
                states_seen.add(node["from"])
                states_seen.add(node["to"])
            else:
                covered_invalid.add(tid)
            per_trans.setdefault(tid, []).append(cid)
        for a, b in zip(path, path[1:]):
            if model.tmap[a]["to"] == model.tmap[b]["from"]:
                if model.tmap[a]["kind"] == "legal" and model.tmap[b]["kind"] == "legal":
                    covered_pairs.add((a, b))
            else:
                broken.append((cid, a, b))
        if len(path) >= 2:
            head, tail = model.tmap[path[0]], model.tmap[path[-1]]
            if head["from"] == tail["to"]:
                round_trips.append((cid, path))

    legal = model.transitions
    missing_legal = [t for t in legal if t["id"] not in covered_legal]
    missing_invalid = [x for x in model.invalid if x["id"] not in covered_invalid]

    # 未归因：落在本模块但没写 state_path 的用例 → 不计入覆盖（沿用假覆盖教训）
    unattributed, module_total = [], 0
    for c in cases:
        if not isinstance(c, dict):
            continue
        mod = ss(c.get("module") or c.get("功能模块"))
        if module_re is not None:
            hit = bool(module_re.search(mod))
        elif model.module:
            hit = (mod == model.module)
        else:
            hit = False
        if not hit:
            continue
        module_total += 1
        if not normalize_path(c.get("state_path")):
            unattributed.append(case_id_of(c))

    n_legal = len(legal)
    n_pairs = len(model.legal_pairs)
    return {
        "module": model.module,
        "states_total": len(model.states),
        "states_covered": len(states_seen),
        "legal_total": n_legal,
        "legal_covered": len(covered_legal),
        "pairs_total": n_pairs,
        "pairs_covered": len(covered_pairs),
        "invalid_total": len(model.invalid),
        "invalid_covered": len(covered_invalid),
        "cases_total": sum(1 for c in cases if isinstance(c, dict)),
        "cases_attributed": len(attributed),
        "module_cases": module_total,
        "unattributed": unattributed,
        "missing_legal": [{"id": t["id"], "from": model.name_of(t["from"]),
                           "to": model.name_of(t["to"]), "event": t["event"],
                           "rule": t["rule"]} for t in missing_legal],
        "missing_invalid": [{"id": x["id"], "from": model.name_of(x["from"]),
                             "event": x["event"], "rule": x["rule"]}
                            for x in missing_invalid],
        "broken": [{"case": c, "a": a, "b": b,
                    "a_to": model.name_of(model.tmap[a]["to"]),
                    "b_from": model.name_of(model.tmap[b]["from"])} for c, a, b in broken],
        "round_trips": [{"case": c, "path": p} for c, p in round_trips],
        "unknown": unknown,
        "per_trans": per_trans,
    }


def ratio(a, b):
    return (float(a) / b) if b else 0.0


def evaluate_gate(res, args):
    """返回 (failed_checks, evaluated) —— 没有分母的层级不参与判定。"""
    checks, evaluated = [], []
    if res["legal_total"]:
        evaluated.append(("0-switch 迁移覆盖", res["legal_covered"], res["legal_total"],
                          args.min_0switch))
        if ratio(res["legal_covered"], res["legal_total"]) < args.min_0switch:
            checks.append(("0-switch 迁移覆盖",
                           "%.0f%% < %.0f%%" % (ratio(res["legal_covered"], res["legal_total"]) * 100,
                                                args.min_0switch * 100)))
    if res["pairs_total"] and args.min_1switch > 0:
        evaluated.append(("1-switch 迁移对覆盖", res["pairs_covered"], res["pairs_total"],
                          args.min_1switch))
        if ratio(res["pairs_covered"], res["pairs_total"]) < args.min_1switch:
            checks.append(("1-switch 迁移对覆盖",
                           "%.0f%% < %.0f%%" % (ratio(res["pairs_covered"], res["pairs_total"]) * 100,
                                                args.min_1switch * 100)))
    if res["invalid_total"] and args.min_invalid > 0:
        evaluated.append(("非法迁移尝试", res["invalid_covered"], res["invalid_total"],
                          args.min_invalid))
        if ratio(res["invalid_covered"], res["invalid_total"]) < args.min_invalid:
            checks.append(("非法迁移尝试",
                           "%.0f%% < %.0f%%" % (ratio(res["invalid_covered"], res["invalid_total"]) * 100,
                                                args.min_invalid * 100)))
    return checks, evaluated


def render_cover(res, args, failed, evaluated):
    L = ["# 状态覆盖报告\n", "## 一、总览\n", "| 指标 | 值 |", "|---|---|"]
    L.append("| 模块 | %s |" % (res["module"] or "（未声明）"))
    L.append("| 模型规模 | 状态 %d / 合法迁移 %d / 迁移对 %d / 非法声明 %d |"
             % (res["states_total"], res["legal_total"], res["pairs_total"],
                res["invalid_total"]))
    L.append("| 用例总数 | %d |" % res["cases_total"])
    L.append("| 已归因（写了 state_path） | %d |" % res["cases_attributed"])
    if res["module_cases"]:
        L.append("| 本模块用例 / 其中未归因 | %d / **%d** |"
                 % (res["module_cases"], len(res["unattributed"])))
    else:
        L.append("| 本模块用例 | 未计算（模型未声明 module，或模块名对不上；"
                 "可用 --module-match 指定正则） |")
    L.append("")

    L.append("## 二、覆盖算术\n")
    L.append("| 层级 | 覆盖 | 总数 | 覆盖率 | 门槛 | 判定 |")
    L.append("|---|---|---|---|---|---|")
    gate_of = {n: (a, b, m) for n, a, b, m in evaluated}
    rows = [("状态覆盖（仅供参考，不设门槛）", res["states_covered"], res["states_total"], None)]
    rows.append(("0-switch 迁移覆盖", res["legal_covered"], res["legal_total"], args.min_0switch))
    rows.append(("1-switch 迁移对覆盖", res["pairs_covered"], res["pairs_total"],
                 args.min_1switch if args.min_1switch > 0 else None))
    rows.append(("非法迁移尝试", res["invalid_covered"], res["invalid_total"],
                 args.min_invalid if args.min_invalid > 0 else None))
    failed_names = {n for n, _ in failed}
    for label, a, b, thr in rows:
        if b == 0:
            L.append("| %s | %d | 0 | — | — | 无分母，不判 |" % (label, a))
            continue
        r = ratio(a, b) * 100
        if label.startswith("状态覆盖"):
            L.append("| %s | %d | %d | %.0f%% | — | — |" % (label, a, b, r))
        elif thr is None:
            L.append("| %s | %d | %d | %.0f%% | 未启用 | — |" % (label, a, b, r))
        else:
            v = "❌ 未达标" if label in failed_names else "✅"
            L.append("| %s | %d | %d | %.0f%% | %.0f%% | %s |"
                     % (label, a, b, r, thr * 100, v))
    L.append("| round-trip（起止同状态闭环） | %d 条路径 | — | — | 不设门槛 | 仅报告 |"
             % len(res["round_trips"]))
    L.append("")

    if res["missing_legal"]:
        L.append("## 三、未被消费的合法迁移（%d 条）\n" % len(res["missing_legal"]))
        L.append("> 这些边在模型里存在、但没有任何用例走过。逐条补用例，或判断该边不该存在。\n")
        L.append("| 迁移 ID | 起 → 目标 | 事件 | 覆盖 R-ID |")
        L.append("|---|---|---|---|")
        for t in res["missing_legal"]:
            L.append("| `%s` | %s → %s | %s | %s |"
                     % (t["id"], t["from"], t["to"], t["event"], t["rule"] or "—"))
        L.append("")

    if res["missing_invalid"]:
        L.append("## 四、未被尝试的非法迁移（%d 条）\n" % len(res["missing_invalid"]))
        L.append("| 迁移 ID | 所在状态 | 事件 | 覆盖 R-ID |")
        L.append("|---|---|---|---|")
        for x in res["missing_invalid"]:
            L.append("| `%s` | %s | %s | %s |"
                     % (x["id"], x["from"], x["event"], x["rule"] or "—"))
        L.append("")

    if res["unattributed"]:
        L.append("## 五、本模块未归因用例（%d 条，不计入覆盖）\n" % len(res["unattributed"]))
        L.append("> 落在本模块但没有 `state_path`。它们可能测的是别的维度（文案/UI），"
                 "也可能是漏写的流程用例——必须人工过一遍，**不能算作已覆盖**。\n")
        L.append("、".join("`%s`" % x for x in res["unattributed"][:15])
                 + ("…" if len(res["unattributed"]) > 15 else ""))
        L.append("")

    if res["broken"]:
        L.append("## 六、路径断裂（%d 处）\n" % len(res["broken"]))
        L.append("> 相邻两跳接不上（`前一条的目标状态` ≠ `后一条的起状态`）："
                 "要么 state_path 顺序写错，要么模型缺一条中间边。\n")
        L.append("| 用例 | 前跳 | 后跳 | 断点 |")
        L.append("|---|---|---|---|")
        for b in res["broken"][:20]:
            L.append("| `%s` | `%s` | `%s` | %s ≠ %s |"
                     % (b["case"], b["a"], b["b"], b["a_to"], b["b_from"]))
        L.append("")

    L.append("## 七、结论\n")
    if args.gate == "off":
        L.append("**仅出数（`--gate off`）**：以上为覆盖现状，未做通过/不通过判定。")
    elif failed:
        head = "**告警（不阻断）**" if args.gate == "warn" else "**不达标**"
        L.append("%s（%d 项）：" % (head, len(failed)) + "；".join(
            "%s %s" % (n, d) for n, d in failed)
            + "。缺口清单见第三节" + ("/第四节" if res["missing_invalid"] else "") + "。")
    else:
        L.append("**达标**：已声明的迁移%s都被用例走过。"
                 % ("与非法尝试" if res["invalid_total"] else ""))
    if res["unattributed"]:
        L.append("\n> 注意：本模块仍有 %d 条用例未归因，覆盖率的**分母是模型、分子是显式声明的路径**，"
                 "未归因用例既不抬高也不压低它——这正是要人工过一遍的原因。"
                 % len(res["unattributed"]))
    return "\n".join(L)


# ============================ render ============================

def render_model(model):
    L = ["# 状态模型 — %s\n" % (model.module or "（未声明模块）")]
    L.append("> 由 `state_model.py render` 从 `state_model.json` 生成，**改模型请改 JSON 再重渲染**。"
             "两份文件各改一半是这类产物最常见的坏法。\n")

    L.append("## 一、状态（%d）\n" % len(model.states))
    L.append("| 状态 ID | 名称 | 初始 | 终态 |")
    L.append("|---|---|---|---|")
    for st in model.states:
        L.append("| `%s` | %s | %s | %s |" % (st["id"], st["name"],
                                              "✅" if st["initial"] else "",
                                              "✅" if st["terminal"] else ""))
    L.append("")

    L.append("## 二、合法迁移（%d）\n" % len(model.transitions))
    L.append("> 一行一条边；`迁移动作/可观测结果` 空着的那行，用例就写不出断言。\n")
    L.append("| 迁移 ID | 起状态 | 事件 | 守卫 | 目标状态 | 迁移动作/可观测结果 | 覆盖 R-ID |")
    L.append("|---|---|---|---|---|---|---|")
    for t in model.transitions:
        L.append("| `%s` | %s | %s | %s | %s | %s | %s |"
                 % (t["id"], model.name_of(t["from"]), t["event"], t["guard"] or "—",
                    model.name_of(t["to"]), t["action"] or "**（缺）**", t["rule"] or "—"))
    L.append("")

    L.append("## 三、非法迁移（%d）\n" % len(model.invalid))
    if model.invalid:
        L.append("| 迁移 ID | 所在状态 | 事件 | 期望行为 | 覆盖 R-ID |")
        L.append("|---|---|---|---|---|")
        for x in model.invalid:
            L.append("| `%s` | %s | %s | %s | %s |"
                     % (x["id"], model.name_of(x["from"]), x["event"],
                        x["expect"] or "**（缺）**", x["rule"] or "—"))
    else:
        L.append("> 一条都没有。状态表里的空格子（不该发生的事件）是「系统应当拒绝」的用例来源。")
    L.append("")

    L.append("## 四、规模\n")
    L.append("- 状态 %d / 合法迁移 %d / 合法迁移对 %d / 非法声明 %d"
             % (len(model.states), len(model.transitions), len(model.legal_pairs),
                len(model.invalid)))
    return "\n".join(L)


# ============================ CLI ============================

def load_json(path, what):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception as e:
        raise ModelUnusable("读取%s失败：%s" % (what, e))


def load_cases(path):
    raw = load_json(path, "用例库")
    if isinstance(raw, dict) and "cases" in raw:
        raw = raw["cases"]
    if not isinstance(raw, list):
        raise ModelUnusable("用例库需为数组，或含 'cases' 键的对象")
    return raw


def build_parser():
    ap = argparse.ArgumentParser(
        description="状态模型 lint / cover / render（Step 3.6 状态迁移法的中间产物）",
        epilog="退出码：0 通过（可带告警）｜1 不达标｜2 输入/参数错误｜3 脚本崩溃")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("-o", "--output", help="报告输出路径（默认 stdout）")
        p.add_argument("--format", choices=["markdown", "json"], default="markdown")
        p.add_argument("--quiet", action="store_true", help="只输出结论行")

    lp = sub.add_parser("lint", help="查模型自身")
    lp.add_argument("model", help="state_model.json")
    lp.add_argument("--strict", action="store_true",
                    help="缺 action / 缺 expect 升为阻断（检查点⓪ 人审用这一档）")
    lp.add_argument("--requirement-rules", help="需求规则清单 JSON，校验 R-ID 非编造")
    common(lp)

    cp = sub.add_parser("cover", help="查用例覆盖")
    cp.add_argument("model", help="state_model.json")
    cp.add_argument("cases", help="test_cases.json（Step 5 产物）")
    cp.add_argument("--gate", choices=["off", "warn", "block"], default="off",
                    help="off=只出数（默认）；warn=只告警；block=未达门槛退 1")
    cp.add_argument("--min-0switch", type=float, default=0.9,
                    help="迁移覆盖率下限（默认 0.90）")
    cp.add_argument("--min-1switch", type=float, default=0.0,
                    help="迁移对覆盖率下限（默认 0 = 不判，只报告）")
    cp.add_argument("--min-invalid", type=float, default=0.5,
                    help="已声明非法迁移的尝试比例下限（默认 0.50）")
    cp.add_argument("--module-match", help="按正则匹配本模块用例（模型 module 名与库不一致时用）")
    common(cp)

    rp = sub.add_parser("render", help="渲染模型为 Markdown（人审用）")
    rp.add_argument("model", help="state_model.json")
    common(rp)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2

    try:
        model = Model(load_json(args.model, "状态模型"))
    except ModelUnusable as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 2

    # ---------- lint ----------
    if args.cmd == "lint":
        rule_ids = None
        if args.requirement_rules:
            try:
                raw = load_json(args.requirement_rules, "需求清单")
            except ModelUnusable as e:
                print("[错误] %s" % e, file=sys.stderr)
                return 2
            if isinstance(raw, dict) and "rules" in raw:
                raw = raw["rules"]

            def rid_of(x):
                if isinstance(x, dict):
                    return ss(x.get("id"))
                mo = REQ_RULE.search(str(x))
                return mo.group(0) if mo else ""
            rule_ids = {rid_of(x) for x in raw if rid_of(x)}

        issues, stats = lint_model(model, args, rule_ids)
        blocks = [i for i in issues if i[0] == "block"]
        if args.format == "json":
            out = json.dumps({
                "model": args.model, "module": model.module, "stats": stats,
                "strict": bool(args.strict),
                "block": [{"code": c, "msg": m} for _, c, m in blocks],
                "warn": [{"code": c, "msg": m} for lv, c, m in issues if lv == "warn"],
                "pass": not blocks}, ensure_ascii=False, indent=2)
        else:
            out = render_lint(issues, stats, args)
        emit(out, args)
        if args.quiet:
            print("%s 状态 %d / 迁移 %d / 阻断 %d"
                  % ("PASS" if not blocks else "FAIL", stats["states"],
                     stats["transitions"], len(blocks)))
        return 0 if not blocks else 1

    # cover / render 都要求模型成立（否则算术没有意义）
    if model.errors:
        print("[错误] 模型结构不成立，无法出数（exit 2）。先用 lint 修模型：", file=sys.stderr)
        for code, msg in model.errors[:10]:
            print("  - `%s` %s" % (code, msg), file=sys.stderr)
        return 2

    # ---------- render ----------
    if args.cmd == "render":
        emit(render_model(model), args)
        return 0

    # ---------- cover ----------
    try:
        cases = load_cases(args.cases)
    except ModelUnusable as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 2
    module_re = re.compile(args.module_match) if args.module_match else None
    res = analyze(model, cases, module_re)

    if res["unknown"]:
        # 引用了不存在的迁移 ID：覆盖算术做不下去，也说明用例与模型脱节。
        # 判 2 而不是 1 —— 这是"你给我的东西对不上"，不是"用例质量不达标"。
        print("[错误] 用例引用了模型里不存在的迁移 ID，无法计算覆盖（exit 2）：",
              file=sys.stderr)
        for cid, bad in res["unknown"][:20]:
            print("  - %s: %s" % (cid or "(无 id)", "、".join(bad)), file=sys.stderr)
        if len(res["unknown"]) > 20:
            print("  … 其余 %d 条" % (len(res["unknown"]) - 20), file=sys.stderr)
        print("  常见原因：迁移改名后没更新 state_path，或把状态名当成了迁移 ID。",
              file=sys.stderr)
        return 2

    failed, evaluated = evaluate_gate(res, args)
    gated = args.gate != "off"

    if args.format == "json":
        payload = {k: v for k, v in res.items() if k != "per_trans"}
        payload["per_trans"] = {k: v for k, v in res["per_trans"].items()}
        payload["gate"] = args.gate
        payload["failed"] = [{"check": n, "detail": d} for n, d in failed] if gated else []
        payload["pass"] = (not failed) if gated else None
        out = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        out = render_cover(res, args, failed if gated else [], evaluated)
    emit(out, args)

    if args.quiet:
        print("%s 0-switch %d/%d 1-switch %d/%d 非法 %d/%d 未归因 %d"
              % ("PASS" if not (gated and failed) else "FAIL",
                 res["legal_covered"], res["legal_total"],
                 res["pairs_covered"], res["pairs_total"],
                 res["invalid_covered"], res["invalid_total"],
                 len(res["unattributed"])))
    if gated and failed and args.gate == "block":
        return 1
    return 0


def emit(out, args):
    if args.output:
        io.open(args.output, "w", encoding="utf-8").write(out)
        if not args.quiet:
            print("[已写出] %s" % args.output)
    elif not args.quiet:
        print(out)


if __name__ == "__main__":
    # 3 必须与 1/2 分开：未捕获异常统一表现为 exit 1 时，会被读成"用例不达标"，
    # 于是有人去补用例，而真正要修的是脚本。
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n[内部错误] state_model.py 自身崩溃（exit 3），不是数据不达标。",
              file=sys.stderr)
        print("请把下面的堆栈连同输入样例一起报给技能维护者：", file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)
