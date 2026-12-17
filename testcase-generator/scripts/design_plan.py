"""按确认的测试点核对设计证据。可独立展开数值闭区间的三值边界。"""
import argparse
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

METHODS = {"场景法", "等价类划分", "边界值分析", "判定表法", "状态迁移法", "组合测试法", "正交分析法", "错误推测"}
VAGUE = re.compile(r"(?:应当?|结果|操作|系统|页面|功能|数据|显示|执行|符合|一切|返回|处理|均|都|为|是|可|测试)*(?:正常|正确|成功|失败|无异常|符合预期|预期|无误|通过|OK|待定|无|略|同上|TBD|待确认|按需求|符合需求)", re.I)
NUMBER = re.compile(r"^\s*(\d+)[.、．)](?!\d)\s*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def clean(value):
    return NUMBER.sub("", value.strip()).strip().rstrip("。；;")


def lines(value):
    return [s.strip() for s in value.splitlines() if s.strip()] if text(value) else []


def expand_range(r):
    """min/max 是首末可取值，step 是最小可辨单位。只适用于等距闭区间。"""
    for key in ("id", "rule", "field", "when", "accept", "reject"):
        require(text(r.get(key)), f"ranges 缺少 {key}")
    require("{value}" in r["when"], "when 须包含 {value}")
    require(r["accept"] != r["reject"], "区间内外判据不能相同")
    try:
        lo, hi, step = [Decimal(str(r[k])) for k in ("min", "max", "step")]
        require(all(x.is_finite() and abs(x.as_tuple().exponent) <= 16 and
                    len(x.as_tuple().digits) <= 16 for x in (lo, hi, step)), "数值超出精度范围")
        require(step > 0 and lo <= hi and (hi-lo) % step == 0, "区间或步长不合法")
    except (InvalidOperation, KeyError) as e:
        raise ValueError("缺少或无法解析 min/max/step") from e
    for v in sorted({lo-step, lo, lo+step, hi-step, hi, hi+step}):
        val = format(v, "f")
        ok = lo <= v <= hi
        yield dict(id=r["id"]+"@"+val, rule=r["rule"], method="边界值分析",
                   when=r["when"].replace("{value}", val),
                   then=r["accept" if ok else "reject"].replace("{value}", val),
                   data={r["field"]:val}, invalid_fields=[] if ok else [r["field"]],
                   boundary=f"{lo}..{hi} / {step}")


def load_plan(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(raw, dict) and set(raw) <= {"points", "ranges"}, "计划仅支持 points 和 ranges")
    points = raw.get("points", [])
    ranges = raw.get("ranges", [])
    require(isinstance(points, list) and isinstance(ranges, list), "points/ranges 应为数组")
    for r in ranges:
        require(isinstance(r, dict), "区间必须为对象")
        points.extend(expand_range(r))
    result = {}
    for p in points:
        require(isinstance(p, dict), "测试点须为对象")
        for key in ("id","rule","method","when","then"):
            require(text(p.get(key)), f"测试点缺少 {key}")
        pid, m = p["id"], p["method"]
        require(pid not in result, f"重复测试点 {pid}")
        require(m in METHODS, f"{pid} 未知方法 {m}")
        require(not VAGUE.fullmatch(clean(p["then"])), f"{pid} 缺少可判定预期")
        data = p.get("data", {})
        require(isinstance(data, dict), f"{pid} data 应为对象")
        invalid = p.get("invalid_fields", [])
        require(isinstance(invalid, list) and all(text(k) and k in data for k in invalid),
                f"{pid} 无效字段必须来自 data")
        for key in ("conditions","facets"):
            if key in p:
                require(isinstance(p[key],dict) and all(map(text,p[key].values())), f"{pid} {key} 格式错误")
        for key in ("given","boundary","partition","defect","array_row"):
            if key in p:
                require(text(p[key]), f"{pid} {key} 为空")
        detail = {"等价类划分":"partition","边界值分析":"boundary","错误推测":"defect",
                  "正交分析法":"array_row"}.get(m)
        if detail:
            require(detail in p, f"{pid} 缺少 {detail} 依据")
        if m in ("等价类划分","边界值分析"):
            require(data, f"{pid} 缺少代表输入 data")
        if m == "状态迁移法":
            edges = p.get("state_path")
            require(isinstance(edges,list) and edges and all(map(text,edges)) and p.get("given"),
                    f"{pid} 缺少起始条件 given 或迁移 state_path")
        if m in ("判定表法","组合测试法","正交分析法"):
            key = "conditions" if m == "判定表法" else "facets"
            dims = p.get(key)
            require(isinstance(dims,dict) and len(dims)>=2 and all(map(text,dims.values())),
                    f"{pid} {key} 至少需要两个明确条件")
        result[pid] = p
    require(result, "计划中无测试点")
    return result


def writing_issues(c):
    """只阻断可确定的问题，字数、拆分、风格建议留待作者判断。"""
    problems, notes = [], []
    title = str(c.get("name") or c.get("title") or "").strip()
    if re.match(r"^(?:测试用例|用例[编号\d]|验证(?:一下)?(?:该|此|是否|.*是否)|测试(?:该|此))",title) or re.fullmatch(
            r"(?:功能|异常|边界|正常|登录|注册|接口|提交)?(?:测试|用例|验证|功能测试)\d*",title):
        problems.append("标题缺少具体场景，改为条件和动作")
    elif re.search(r"^(?:测试|验证|用例)|(?:成功|正确|符合预期|通过)$|各种|若干",title):
        notes.append("精简标题，保留条件和动作")
    if len(title)>22:
        notes.append("标题偏长，可移除模块名或环境描述")
    pre = lines(c.get("precondition"))
    steps, expected = lines(c.get("steps")), lines(c.get("expected"))
    if any(re.search(r"^(?:同上|同前|见上|参考上|沿用上|依赖上|接上|执行上|同上一|完成上一)",clean(s)) for s in pre):
        problems.append("前置依赖上一条用例，写明初始状态")
    for field,rows in (("前置",pre),("步骤",steps),("预期",expected)):
        if len(rows)>1 and field!="前置" and not any(NUMBER.match(s) for s in rows):
            notes.append(f"{field}建议按行编号，便于对应")
        for i,s in enumerate(rows,1):
            t=clean(s)
            if re.fullmatch(r"(?:待补充|待填写|待确认|略|同上|同前|如上|见上文|TBD|TODO|N/A|XXX)",t,re.I):
                problems.append(f"{field}第{i}行含占位内容")
            if field=="步骤" and re.fullmatch(
                    r"(?:点击|点按|选择|操作|打开|输入|查看|检查|观察|执行|提交|验证|填写|进行)"
                    r"(?:相关|相应|对应|正确|错误|有效|非法|无效|指定|任意|该|此|某|一些|各种|若干)*"
                    r"(?:按钮|控件|页面|数据|信息|操作|测试|结果|内容|功能|选项|参数|值)?",t):
                problems.append(f"步骤第{i}行缺少具体对象或输入值")
            if field=="预期" and (re.fullmatch(
                    r"(?:应|系统|页面|功能|操作|数据|结果|界面|提示|返回|请求|执行|显示|处理|提交|保存|登录|验证|测试|能够|可以|的|均)*"
                    r"(?:一致|无误|成功|失败|正常|正确|无异常|符合要求|符合设计|按预期|符合预期|应显示|应提示|应跳转|应返回|正常显示|合理|无变化|无问题|通过|OK)",t,re.I)
                    or re.fullmatch(r".*(?:是否正常|是否正确|是否成功|符合预期|符合需求|与需求一致|显示正常|功能正常|处理正确|正常运行)",t)):
                problems.append(f"预期第{i}行缺少可观察结果")
            if field=="预期" and i<=len(steps) and t==clean(steps[i-1]):
                problems.append(f"预期第{i}行重复步骤")
    if len(steps)>5 or any(len(s)>65 for s in steps):
        notes.append("流程较长，复核能否把准备操作移到前置")
    if len(steps)>1 and len({clean(s) for s in steps})<len(steps):
        notes.append("步骤重复，确认是否在测试重复操作")
    if any(len(s)>80 for s in expected):
        notes.append("预期偏长，保留判定值和必要副作用")
    return problems,notes


def audit(cases, plan, rule_ids):
    errors, warnings, covered = [], [], set()
    planned = {p["rule"] for p in plan.values()}
    for rid in sorted(rule_ids - planned):
        errors.append(f"{rid} 未设计测试点")
    for rid in sorted(planned - rule_ids):
        errors.append(f"{rid} 计划引用未知规则")
    for i, c in enumerate(cases, 1):
        cid = c.get("id") or f"第{i}条"
        pid = c.get("point_id")
        p = plan.get(pid) if text(pid) else None
        if not p:
            errors.append(f"{cid} 缺少或未知 point_id={pid}")
            continue
        def fail(reason):
            errors.append(f"{cid} / {pid} {reason}")
        start = len(errors)
        for key in ("id","module","precondition","test_type","priority","steps","expected"):
            if not text(c.get(key)):
                fail(f"缺少文本字段 {key}")
        if not isinstance(c.get("priority"),str):
            fail("priority 必须为字符串")
        if c.get("priority") not in ("P0","P1","P2","P3"):
            fail("优先级应为 P0–P3")
        if c.get("coverage_rule") != p["rule"] or p["rule"] not in rule_ids:
            fail(f"需求应精确回指 {p['rule']}")
        if c.get("design_method") not in (p["method"], [p["method"]]):
            fail(f"主方法应为 {p['method']}")
        steps, expected = lines(c.get("steps")), lines(c.get("expected"))
        if len(steps) != len(expected):
            fail(f"步骤 {len(steps)} 行与预期 {len(expected)} 行不对应")
        for label, rows in (("步骤",steps),("预期",expected)):
            nums = [NUMBER.match(s) for s in rows]
            if any(nums) and any(not n or int(n[1]) != j for j,n in enumerate(nums,1)):
                fail(f"{label}编号须从 1 连续递增")
            if any(not clean(s) or VAGUE.fullmatch(clean(s)) for s in rows):
                fail(f"{label}存在空泛描述")
        pairs = [(clean(s),clean(e)) for s,e in zip(steps,expected)]
        if (clean(p["when"]),clean(p["then"])) not in pairs:
            fail(f"未在同一步核对「{p['when']}」→「{p['then']}」")
        pre = str(c.get("precondition",""))
        if "given" in p and clean(p["given"]) not in [clean(s) for s in lines(pre)]:
            fail("起始条件与计划不符")
        data = c.get("test_data",{})
        if not isinstance(data,dict) or any(k not in data or str(data[k])!=str(v) for k,v in p.get("data",{}).items()):
            fail("测试数据与计划不符")
        if c.get("invalid_fields",[]) != p.get("invalid_fields",[]):
            fail("无效输入声明与计划不符")
        if "state_path" in p and c.get("state_path") != p["state_path"]:
            fail("状态路径不匹配")
        if "facets" in p and c.get("facets") != p["facets"]:
            fail("组合取值不匹配")
        for key in ("conditions","facets"):
            for name,value in p.get(key,{}).items():
                if value not in "\n".join([pre,*steps,str(c.get("environment",""))]):
                    fail(f"未在前置、环境或步骤体现 {name}={value}")
        problems,notes = writing_issues(c)
        for problem in problems:
            fail(problem)
        warnings.extend(f"{cid} {note}" for note in notes)
        if len(errors)==start:
            covered.add(pid)
    for pid in sorted(set(plan)-covered):
        errors.append(f"缺口 {pid} [{plan[pid]['rule']}] {plan[pid]['when']}")
    return errors,warnings,len(covered)


def planned_rtm(cases, rules, plan):
    """仅在范围内所有点都已核对时导出，按显式主规则分组，不做文本猜测。"""
    by_id = {r["id"]:r for r in rules}
    require(len(by_id)==len(rules), "需求 ID 重复")
    require(len({c.get("id") for c in cases})==len(cases), "用例编号重复")
    errors,_,_ = audit(cases,plan,set(by_id))
    require(not errors, "设计核对失败 " + " / ".join(errors[:5]))
    groups = {rid:[] for rid in by_id}
    for c in cases:
        groups[c["coverage_rule"]].append(c)
    rows = []
    for rid, group in groups.items():
        r = by_id[rid]
        count = len(set(c["point_id"] for c in group))
        rows.append(dict(id=rid,module=r.get("module",""),text=r.get("text",""),
                         priority=r.get("priority",""),status="全覆盖",case_count=len(group),
                         cases=[c["id"] for c in group],gap=f"计划点 {count}/{count}，仅限已确认范围"))
    return dict(rules=rows,orphans=[],weak_only=[],
                summary=dict(full=len(rows),partial=0,uncovered=0,orphans=0))


def draft(plan):
    """单步草稿。无来源的标题、模块、优先级等留空，预审会阻断。"""
    cases = []
    for pid,p in plan.items():
        row = dict(id="TC-"+pid, point_id=pid, coverage_rule=p["rule"], design_method=[p["method"]],
                   name="", module="", priority="", test_type="", precondition=p.get("given",""),
                   steps=p["when"], expected=p["then"], test_data=p.get("data",{}))
        for key in ("invalid_fields","state_path","facets"):
            if key in p:
                row[key] = p[key]
        cases.append(row)
    return cases


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="展开测试点，供生成用例前复核")
    ap.add_argument("plan")
    ap.add_argument("--draft",help="另存单步草稿，不覆盖既有文件")
    args = ap.parse_args()
    try:
        plan = load_plan(args.plan)
        if args.draft:
            with open(args.draft,"x",encoding="utf-8") as out:
                json.dump(draft(plan),out,ensure_ascii=False,indent=2)
            print(f"已生成 {len(plan)} 条草稿，补齐标题、前置、类型、模块和优先级后再预审")
        else:
            print(json.dumps(list(plan.values()), ensure_ascii=False, indent=2))
    except (OSError,ValueError) as e:
        ap.error(str(e))
