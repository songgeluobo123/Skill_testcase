"""存量库只读统计。按用例、字段、编辑事件三个粒度独立计数。"""
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from . import prescreen, score_testcases, step_lines
else:
    import prescreen
    import score_testcases
    import step_lines


def case_key(case):
    return str(case.get("module") or "").strip(), str(case.get("id") or "").strip()


def change_summary(path, keys):
    """相同用例的同一列改过多轮时，只计一个被触及的字段。"""
    fields = set()
    edits = Counter()
    touched = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"模块", "用例编号", "字段"}.issubset(reader.fieldnames or []):
            raise ValueError("修改明细需要模块、用例编号、字段三列")
        for row in reader:
            module, cid, field = ((row.get(k) or "").strip() for k in ("模块","用例编号","字段"))
            if not (module and cid and field):
                raise ValueError(f"明细第 {reader.line_num} 行缺少模块、编号或字段")
            edits[field] += 1
            touched.add((module, cid))
            fields.add((module, cid, field))
    return dict(events=sum(edits.values()), cases=len(touched), fields=len(fields),
                events_by_field=dict(edits), fields_by_name=dict(Counter(f for _,_,f in fields)),
                by_module=dict(Counter(m for m,_ in touched)),
                unmatched=sorted(touched - keys))


def rule_index(path):
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("rules", data.get("requirements"))
    if not isinstance(data, list) or not data:
        raise ValueError("需求清单需要非空数组或 rules / requirements 数组")
    ids = set()
    for row in data:
        if isinstance(row, dict):
            if row.get("type") == "excluded":
                continue
            rid = row.get("id")
        else:
            rid = row
        if not isinstance(rid,str) or not rid.strip() or re.search(r"[\s;；,，]",rid.strip()):
            raise ValueError("需求清单须使用独立 ID 或含 id 的对象")
        rid = rid.strip()
        if rid in ids:
            raise ValueError(f"需求 ID 重复 {rid}")
        ids.add(rid)
    if not ids:
        raise ValueError("没有纳入范围的需求")
    return ids


def trace_status(case, ids):
    tokens = set(prescreen.rule_tokens(case.get("coverage_rule")))
    if not tokens:
        if str(case.get("exploratory","")).lower() in {"true","1","yes","y"}:
            return "exploratory"
        return "missing"
    if case_key(case)[0] in tokens:
        return "invalid"
    if ids is None:
        return "unverified"
    return "matched" if tokens <= ids else "invalid"


def review(cases, rules_path=None, changes_path=None):
    ids = rule_index(rules_path)
    modules = defaultdict(Counter)
    findings = []
    keys = [case_key(c) for c in cases]
    duplicate_ids = Counter(cid for _,cid in keys)
    for case, (module,cid) in zip(cases,keys):
        group = modules[module or "(未分模块)"]
        group["total"] += 1
        status = trace_status(case, ids)
        group[status] += 1
        if prescreen.norm_test_type(str(case.get("test_type") or "")) in prescreen.UI_TEST_TYPES:
            group["ui"] += 1
        if not any(str(v).strip() for v in prescreen.as_list(case.get("design_method"))):
            group["no_method"] += 1
        issues = []
        if not cid or duplicate_ids[cid] > 1:
            issues.append("编号缺失或重复")
        if not module:
            issues.append("模块缺失")
        if str(case.get("priority") or "").upper() not in prescreen.PRIORITIES:
            issues.append("优先级缺失或非法")
        action, bare_button, padding = score_testcases.step_evidence(case.get("steps"))
        if not action or bare_button:
            issues.append("步骤需明确动作和操作对象")
        if padding:
            group["padding"] += 1
            issues.extend(padding)
        expected = "\n".join(prescreen._lines(case.get("expected")))
        if not expected or any(w in prescreen.strip_display_literals(expected)
                               for w in prescreen.UNJUDGEABLE_WORDS):
            issues.append("预期缺失或不可判定")
        for field in ("precondition","steps","expected"):
            for i,line in enumerate(prescreen._lines(case.get(field)),1):
                reason = step_lines.review_reason(line)
                if step_lines.inline_offsets(line):
                    reason = "同行多编号"
                if reason:
                    issues.append(f"{field} 第{i}行 {reason}")
        if issues:
            group["review"] += 1
        if issues or status != "matched":
            findings.append(dict(module=module,id=cid,trace=status,issues=issues))
    total = sum(modules.values(), Counter())
    assert total["total"] == sum(total[k] for k in ("missing","unverified","invalid","matched","exploratory"))
    report = dict(totals=dict(total), modules={m:dict(v) for m,v in modules.items()},
                  rules_supplied=ids is not None, findings=findings)
    if changes_path:
        if any(not m or not cid for m,cid in keys) or len(set(keys)) != len(keys):
            raise ValueError("汇总修改明细需要非空且唯一的模块与用例编号组合")
        report["changes"] = change_summary(changes_path, set(keys))
    return report


def render_review(report, top):
    t = Counter(report["totals"])
    rows = ["## 追溯与编写复核", "",
            f"共 {len(report['modules'])} 个模块、{t['total']} 条。需求编号按用例统计，多个编号须全部命中清单。"
            "清单命中只证明编号存在，业务含义需对照原文。",
            f"已核对 {t['matched']}，有标注待核 {t['unverified']}，缺映射 {t['missing']}，"
            f"无效映射 {t['invalid']}，探索项 {t['exploratory']}。缺方法证据 {t['no_method']}。",
            f"含泛化套话 {t['padding']} 条，编写复核候选 {t['review']} 条。两者可能重叠。", "",
            "| 模块 | 条数 | 已核对 | 待核 | 缺映射 | 无效 | 探索 | 缺方法 | UI 占比 | 编写复核 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for module,stats in report["modules"].items():
        v = Counter(stats)
        rows.append(f"| {module} | {v['total']} | {v['matched']} | {v['unverified']} | {v['missing']} | "
                    f"{v['invalid']} | {v['exploratory']} | {v['no_method']} | "
                    f"{v['ui']/v['total']:.1%} | {v['review']} |")
    rows += ["", "### 编写复核样例", ""]
    samples = [f for f in report["findings"] if f["issues"]]
    for item in samples[:top]:
        rows.append(f"- {item['module']} / {item['id']}  " + "，".join(item["issues"]))
    if not samples:
        rows.append("未发现需复核的样例。")
    if "changes" in report:
        c = report["changes"]
        rows += ["", "### 修改明细对账", "",
                 f"记录 {c['events']} 次编辑，涉及 {c['cases']} 条用例、{c['fields']} 个不同字段。"
                 f"同一字段多次编辑计一次，含回改。与本次输入无法对应的用例有 {len(c['unmatched'])} 条。",
                 "", "| 字段 | 编辑次数 | 不同字段数 |", "|---|---:|---:|"]
        for field,n in c["events_by_field"].items():
            rows.append(f"| {field} | {n} | {c['fields_by_name'][field]} |")
    return rows
