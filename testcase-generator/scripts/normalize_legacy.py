#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""存量用例库体检（Step 7.1）：只读诊断，不改原库。

回答「接手的历史库哪里走形、先改什么」，输出七类问题清单 + 修复顺序建议。

七类（与 references/legacy_normalize.md 一一对应）：
  1 结构与语义错位（前置里写了操作动作）
  2 标题含空泛判定词（成功/正确/正常/通过/无异常）
  3 步骤不可执行（无动词白名单 / 点按钮未说位置）
  4 测试数据无效（占位符）
  5 优先级失衡（P0/P2 占比越界）
  6 语义重复（同模块+同前置+同步骤+同预期）
  7 范围性用例（逐一/分别/全部 + 只 1 条断言）

用法：
  python normalize_legacy.py 存量库.xlsx -o 体检报告.md
  python normalize_legacy.py 存量库.json -o 体检报告.md --top 10
  python normalize_legacy.py 存量库.xlsx                 # 只打印摘要

退出码：0 体检完成 / 2 输入错误 / 3 脚本崩溃 / 4 环境缺依赖（xlsx 输入需 openpyxl）

设计原则：**复用现有判据，不另立一套**——正则与工具从 prescreen.py / score_testcases.py
导入，保证体检结论与正式闸门一致。本脚本只诊断，不提供 --apply（改写属判断性工作，
见 legacy_normalize.md 7.2）。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import prescreen as ps
except Exception as e:                                    # pragma: no cover
    print(f"[错误] 无法导入 prescreen.py: {e}", file=sys.stderr)
    sys.exit(3)

import score_testcases as sc
import legacy_review
from pathlib import Path

PLACEHOLDER_DATA = re.compile(r"^(test\d*|xxx+|待定|TBD|示例|abc)$", re.I)
ACTION_IN_PRE = re.compile(r"^\s*\d*[.、]?\s*(点击|输入|勾选|进入|选择|打开|关闭|滑动)")


def load_cases(path):
    """读 xlsx 或 json，返回统一用例 dict 列表（列别名按 coverage_audit 口径）。"""
    if path.lower().endswith((".xlsx", ".xlsm", ".xltx")):
        try:
            from openpyxl import load_workbook
        except ImportError:
            print("[错误] 读 xlsx 需要 openpyxl: pip install openpyxl", file=sys.stderr)
            sys.exit(4)
        wb = load_workbook(path, data_only=True)
        ws = wb[wb.sheetnames[0]]
        header = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
        alias = {
            "id": ["用例编号", "编号", "id"],
            "module": ["功能模块", "测试模块", "所属模块", "模块"],
            "name": ["测试用例标题", "用例名称", "用例标题", "title", "name"],
            "priority": ["测试优先级", "优先级", "priority"],
            "test_type": ["测试类型", "test_type"],
            "environment": ["测试环境", "环境"],
            "precondition": ["前置条件", "precondition"],
            "steps": ["测试步骤", "步骤", "steps"],
            "expected": ["预期结果", "预期", "expected"],
            "test_data": ["测试数据", "test_data"],
            "remark": ["备注", "remark"],
            "coverage_rule": ["coverage_rule", "需求规则ID", "需求ID", "关联需求"],
            "design_method": ["设计方法", "测试设计方法", "design_method"],
            "exploratory": ["探索性", "exploratory"],
        }
        idx = {}
        for key, names in alias.items():
            for i, h in enumerate(header):
                if h in names:
                    idx[key] = i
                    break
        if "name" not in idx or "steps" not in idx:
            print(f"[错误] 未识别到「用例标题/测试步骤」列，实际表头: {header}", file=sys.stderr)
            sys.exit(2)
        cases = []
        for r in ws.iter_rows(min_row=2, values_only=True):
            if not any(v not in (None, "") for v in r):
                continue
            def g(k):
                i = idx.get(k)
                if i is None or i >= len(r) or r[i] is None:
                    return ""
                return re.sub(r"\r", "\n", str(r[i])).strip()
            cases.append({k: g(k) for k in alias})
        wb.close()
        return cases

    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict) and "cases" in data:
        return data["cases"]
    if isinstance(data, list):
        return data
    print("[错误] JSON 需为用例数组或含 cases 键的对象", file=sys.stderr)
    sys.exit(2)


def is_placeholder_data(v, case=None):
    if not v:
        return False
    case = case or {}
    invalid = case.get("invalid_fields") or []
    negative = (re.search(r"非法|无效|格式错误", str(case.get("steps","")) + ps.case_title(case))
                and re.search(r"拦截|拒绝|格式错误|无效", str(case.get("expected",""))))
    items = v.items() if isinstance(v,dict) else [
        line.split("=",1) if "=" in line else ("",line) for line in str(v).splitlines()
    ]
    for key, value in items:
        token = str(value).strip()
        if token.lower() == "abc" and (key in invalid or negative):
            continue
        if PLACEHOLDER_DATA.fullmatch(token):
            return True
    return False


def diagnose(cases, scope="library"):
    """返回七类问题 dict：{类名: {"count": n, "items": [(id, 说明)], "mech": bool}}"""
    out = {k: {"count": 0, "items": [], "mech": mech} for k, mech in [
        ("结构与语义错位", False), ("标题含空泛判定词", False),
        ("步骤不可执行", False), ("测试数据无效", False),
        ("优先级失衡", False), ("语义重复", False), ("范围性用例", False)]}

    p0 = sum(1 for c in cases if str(c.get("priority", "")).upper() == "P0")
    p2 = sum(1 for c in cases if str(c.get("priority", "")).upper() == "P2")
    total = max(1, len(cases))

    seen = {}
    for c in cases:
        cid = c.get("id") or "?"
        name = ps.case_title(c)
        pre = "\n".join(ps._lines(c.get("precondition")))
        steps = "\n".join(ps._lines(c.get("steps")))
        exp = "\n".join(ps._lines(c.get("expected")))

        # 1 前置里写操作
        bad_pre = [ln for ln in pre.split("\n") if ACTION_IN_PRE.match(ln)]
        if bad_pre:
            out["结构与语义错位"]["count"] += 1
            if len(out["结构与语义错位"]["items"]) < 99:
                out["结构与语义错位"]["items"].append((cid, bad_pre[0].strip()[:40]))

        # 2 标题空泛
        hit = re.findall(r"(?:成功|正确|通过|正常|正常显示|无异常)$", name.strip())
        if hit:
            out["标题含空泛判定词"]["count"] += 1
            if len(out["标题含空泛判定词"]["items"]) < 99:
                out["标题含空泛判定词"]["items"].append((cid, f"{name[:24]}（{hit[0]}）"))

        # 3 与评分器共享动作、对象和套话判定。
        has_verb, vague_pos, _ = sc.step_evidence(c.get("steps"))
        if not has_verb or vague_pos:
            out["步骤不可执行"]["count"] += 1
            if len(out["步骤不可执行"]["items"]) < 99:
                why = "缺少动作或对象" if not has_verb else "点击按钮未明确目标"
                out["步骤不可执行"]["items"].append((cid, f"{why}：{steps[:36]}"))

        # 4 数据占位
        if is_placeholder_data(c.get("test_data"), c):
            out["测试数据无效"]["count"] += 1
            if len(out["测试数据无效"]["items"]) < 99:
                out["测试数据无效"]["items"].append((cid, str(c.get("test_data"))[:30]))

        # 6 语义重复
        key = (str(c.get("module", "")), ps.norm(pre), ps.norm(steps), ps.norm(exp))
        seen.setdefault(key, []).append(cid)

        # 7 范围性（复用 prescreen 的 range_evidence，保证与第 14 项同口径）
        r_hit, r_objs, r_nexp, _rw = ps.range_evidence(c)
        if r_hit and r_objs >= 3 and r_nexp <= 1:
            out["范围性用例"]["count"] += 1
            if len(out["范围性用例"]["items"]) < 99:
                out["范围性用例"]["items"].append((cid, steps[:40]))

    # 5 优先级失衡（整库级）
    p0r, p2r = p0 / total, p2 / total
    if scope == "library" and (not 0.10 <= p0r <= 0.25 or not 0.25 <= p2r <= 0.40):
        out["优先级失衡"]["count"] = 1
        out["优先级失衡"]["items"] = [("整库", f"P0 {p0r:.0%} / P2 {p2r:.0%}（P0 应 10%~25%，P2 应 25%~40%）")]

    # 6 汇总重复组
    dups = [(k, v) for k, v in seen.items() if len(v) > 1]
    if dups:
        out["语义重复"]["count"] = len(dups)
        out["语义重复"]["items"] = [(v[0], f"重复 {len(v)} 条：{','.join(v[:5])}") for _k, v in dups[:20]]

    return out


def render(path, cases, res, top, report=None, scope="library"):
    lines = [f"# 存量用例库体检报告", "",
             f"> 对象：`{os.path.basename(path)}`　|　用例总数：**{len(cases)}**",
             f"> 口径：七类判据与 `prescreen.py` / `score_testcases.py` 同源（`legacy_normalize.md`）", ""]
    from collections import Counter
    mods = Counter(str(c.get("module", "") or "(未分模块)") for c in cases)
    lines += ["## 一、概况", "",
              "| 模块 | 条数 |", "|---|---|"]
    lines += [f"| {m} | {n} |" for m, n in mods.most_common()]
    lines += ["", "## 二、七类问题", "",
              "| # | 问题 | 影响 | 可机械修 |", "|---|---|---|---|"]
    order = list(res)
    for i, k in enumerate(order, 1):
        d = res[k]
        if k == "优先级失衡" and scope == "module":
            lines.append(f"| {i} | {k} | 仅整库判断 | 模块仅报告分布 |")
            continue
        lines.append(f"| {i} | {k} | {d['count']} | {'是' if d['mech'] else '否（人工）'} |")
    lines.append("")

    for i, k in enumerate(order, 1):
        d = res[k]
        if k == "优先级失衡" and scope == "module":
            lines += ["### 模块优先级分布", ""]
            for label in ("P0","P1","P2","P3"):
                n = sum(str(c.get("priority","")).upper() == label for c in cases)
                lines.append(f"- {label} {n} 条，占 {n/len(cases):.1%}")
            lines.append("")
            continue
        lines += [f"### {i}. {k}（{d['count']} 条）", ""]
        if not d["items"]:
            lines += ["- 无。", ""]
            continue
        for cid, why in d["items"][:top]:
            lines.append(f"- `{cid}` {why}")
        if d["count"] > top:
            lines.append(f"- … 其余 {d['count'] - top} 条见原始库")
        mech = "可脚本批量修复" if d["mech"] else "需逐条判断"
        lines += ["", f"> 修复方式：{mech}（见 `legacy_normalize.md` 7.2）", ""]

    if report:
        lines.extend(legacy_review.render_review(report,top))
    lines += ["", "## 三、建议顺序", "",
              "先核对可执行性和预期，再复核分支、重复与来源。保留缺映射清单，按原始需求逐条核验。",
              "遇到泛化位置、观察模板或疑似数字粘连，查原始材料后决定写法。", "",
              "## 四、复查命令", "", "```bash",
              f"python scripts/prescreen.py cases.json --scope {scope} --requirement-rules rules.json",
              "python scripts/score_testcases.py cases.json", "```", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="存量用例库体检（只读，不改原库）")
    ap.add_argument("input", help="存量库 .xlsx / .xlsm 或用例 JSON")
    ap.add_argument("-o", "--output", help="体检报告 .md 路径（不给则只打印摘要）")
    ap.add_argument("--top", type=int, default=8, help="每类列出的样本数（默认 8）")
    ap.add_argument("--scope", choices=("library","module"), default="library",
                    help="模块子集使用 module，优先级比例仅展示")
    ap.add_argument("--changes", help="可选，按模块、用例编号和字段对账修改明细 CSV")
    ap.add_argument("--requirement-rules", help="可选，核对清单内的需求 ID")
    ap.add_argument("--audit-json", help="导出完整追溯与待复核清单 JSON")
    args = ap.parse_args()
    inputs = {Path(p).resolve() for p in (args.input,args.changes,args.requirement_rules) if p}
    outputs = [Path(p).resolve() for p in (args.output,args.audit_json) if p]
    if inputs.intersection(outputs) or len(set(outputs)) != len(outputs):
        ap.error("输入文件和各报告须使用不同路径")
    if args.top < 1:
        ap.error("--top 须为正数")

    if not os.path.exists(args.input):
        print(f"[错误] 文件不存在: {args.input}", file=sys.stderr)
        return 2
    try:
        cases = load_cases(args.input)
    except (OSError,ValueError) as e:
        ap.error(str(e))
    if not isinstance(cases,list) or not all(isinstance(c,dict) for c in cases):
        ap.error("用例须为对象数组")
    if not cases:
        print("[错误] 未读到任何用例", file=sys.stderr)
        return 2

    try:
        report = legacy_review.review(cases, args.requirement_rules, args.changes)
    except (OSError,ValueError) as e:
        ap.error(str(e))
    res = diagnose(cases,args.scope)
    report["scope"] = args.scope
    report["diagnostics"] = {k:v["count"] for k,v in res.items()}
    if args.scope == "module":
        report["diagnostics"]["优先级失衡"] = None
    print(f"[i] 体检 {len(cases)} 条用例")
    for k, d in res.items():
        if args.scope == "module" and k == "优先级失衡":
            print("    优先级比例仅整库判断，当前为模块范围")
            continue
        print(f"    {k:12s} {d['count']:4d} 条  {'机械可修' if d['mech'] else '需人工'}")

    print(f"[i] 模块数 {len(report['modules'])}，追溯与编写统计 {report['totals']}")
    if args.audit_json:
        Path(args.audit_json).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if args.output:
        md = render(args.input, cases, res, args.top, report, args.scope)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"[✓] 体检报告: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n[内部错误] normalize_legacy.py 自身崩溃（exit 3），不是数据问题。", file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)
