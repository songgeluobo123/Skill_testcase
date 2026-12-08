#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rule_contract.py（Step 1.5 规则契约）回归测试。

**最要紧的一组是「三态判定的五个反例」**：U1 范围声明 / U2 算法中间式 / U3 原则机制 /
U4 无判别要素 / U5 符号占位。这五种形状就是真实需求集里"永远判不了通过/失败"的规则，
它们此前会以 100% 覆盖率出现在报告里（实测：一条范围声明 + 10 条合格用例，预审 14 项
全绿、评分 10/10 条 100 分）。

第二组是**"别把可测的判成不可测"**：开关集 14 条短规则（平均 38 字）必须 0 条 untestable。
判据宁可宽一点落到 needs_info（人审），也不能把可测规则判死——判死会让人不再信任这张表。

其余反例对应真实会犯的错：
  · measurable 却缺槽位 → 下游会拿空槽位去生成断言
  · kind 自造第九类 → 与 assertion_lexicon 分叉（1.12.1 的教训）
  · untestable 不写 reason → "不可测"变成偷懒的垃圾桶
  · 表格型只给 1 行 → 1527 字/102 段的规则被一个百分比代表
  · 用例引用不存在的契约 ID → 假覆盖（RTM 模板踩过的坑）

运行：python tests/test_rule_contract.py
"""
import json
import os
import subprocess
import sys
import tempfile

SKILL = os.environ.get("TC_SKILL") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SKILL, "scripts", "rule_contract.py")
PY = sys.executable
TMP = tempfile.mkdtemp(prefix="rule_contract_")

PREFIX = "VOI"


def w(name, obj):
    p = os.path.join(TMP, name)
    with open(p, "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    return p


def run(*args):
    return subprocess.run([PY, SCRIPT] + list(args), capture_output=True,
                          text=True, encoding="utf-8")


# ---------------------------------------------------------------------------
# 需求集：一条规则一种形状，正好覆盖 U1–U5 + 可测 + 需补充
# ---------------------------------------------------------------------------
REQS = [
    {"id": "R-VOI-01", "module": "设备端-语音", "section": "1", "source_line": 13,
     "text": "3. AI 动态生成不属于本期交付范围，仅需要明确后续与本地、云端之间的边界。"},
    {"id": "R-VOI-02", "module": "设备端-语音", "section": "2", "source_line": 20,
     "text": "算 Δ = |新速度 − 当前速度|"},
    {"id": "R-VOI-03", "module": "设备端-语音", "section": "2", "source_line": 21,
     "text": "训练事件 / 状态变化驱动播报。"},
    {"id": "R-VOI-04", "module": "设备端-语音", "section": "2", "source_line": 22,
     "text": "保证体验流畅、内容合理。"},
    {"id": "R-VOI-05", "module": "设备端-语音", "section": "3", "source_line": 30,
     "text": "Δ ≥ 阈值？否 → 静默执行，不播"},
    {"id": "R-VOI-06", "module": "设备端-语音", "section": "3", "source_line": 41,
     "text": "云端生成超时 800ms 时，播报文案改用本地标准文案，不等待"},
    {"id": "R-VOI-07", "module": "设备端-语音", "section": "3", "source_line": 42,
     "text": "页面提示应尽量友好"},
    {"id": "R-VOI-08", "module": "设备端-语音", "section": "4", "source_line": 50,
     "text": "表【场景 | 中文模板】：阶段开始 + 速度上调 | 「{阶段名}开始，速度上调至 {速度}。」；"
             "阶段开始 + 速度下调 | 「{阶段名}开始，速度下调至 {速度}。」；"
             "阶段结束 | 「训练结束，共 {时长}。」"},
]
REQS_PATH = w("reqs.json", {"rules": REQS})

# 表格型：3 条记录 → 期望拆 3 行
TABLE_REQ = [{"id": "R-TAB-01", "module": "设备端-语音", "section": "4", "source_line": 50,
              "text": REQS[7]["text"]}]
TABLE_PATH = w("req_table.json", TABLE_REQ)

# 开关集样的短规则：实体 + 逐字文案，绝不能判 untestable
SHORT_REQ = [
    {"id": "R-SW-01", "module": "AI教练", "section": "2", "source_line": 10,
     "text": "麦克风和摄像头由同一个物理总开关控制"},
    {"id": "R-SW-02", "module": "AI教练", "section": "3", "source_line": 12,
     "text": "提示弹窗标题应显示为\"打开麦克风与摄像头\""},
    {"id": "R-SW-03", "module": "AI教练", "section": "3", "source_line": 14,
     "text": "物理总开关关闭时，用户仍可进入 AI 教练界面"},
    {"id": "R-SW-04", "module": "AI教练", "section": "3", "source_line": 16,
     "text": "提示弹窗为模态弹窗，未关闭前不可操作底层 AI 教练页面"},
    {"id": "R-SW-05", "module": "AI教练", "section": "3", "source_line": 18,
     "text": "物理总开关未开启时，自我介绍完成后不开始录音，输入框置灰不可点击"},
]
SHORT_PATH = w("req_short.json", SHORT_REQ)


def rc(rows, **kw):
    d = {"version": "V1.0.1", "requirement_set": "测试集", "rows": rows, "excluded": []}
    d.update(kw)
    return d


def row(i, status="measurable", **kw):
    base = {"id": "RC-VOI-%02d" % i, "rule": "R-VOI-06", "module": "设备端-语音",
            "priority": "P1", "trigger": "云端生成超时", "observe": "播报文案",
            "threshold": "800ms", "kind": ["NUM"], "status": status,
            "source": {"section": "3", "line": 41}, "text": "示例"}
    if status == "measurable":
        pass
    elif status == "needs_info":
        base["threshold"] = None
        base["reason"] = "槽位不全（threshold）"
    elif status == "untestable":
        base.update({"trigger": None, "observe": None, "threshold": None, "kind": [],
                     "reason": "U1 范围声明：只声明本期做不做"})
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# 先跑 split，后续断言复用它的产物
# ---------------------------------------------------------------------------
OUT = os.path.join(TMP, "rc.json")
r_split = run("split", REQS_PATH, "-o", OUT, "--prefix", PREFIX,
              "--module", "设备端-语音", "--set-name", "测试集", "--version", "V1.0.1")
CONTRACT = json.load(open(OUT, encoding="utf-8")) if os.path.isfile(OUT) else {"rows": []}
BY_RULE = {}
for r in CONTRACT.get("rows", []):
    BY_RULE.setdefault(r.get("rule"), []).append(r)


def st(rid):
    return [x["status"] for x in BY_RULE.get(rid, [])]


OUT_T = os.path.join(TMP, "rc_table.json")
r_tab = run("split", TABLE_PATH, "-o", OUT_T, "--prefix", "TAB")
CON_T = json.load(open(OUT_T, encoding="utf-8")) if os.path.isfile(OUT_T) else {"rows": []}

OUT_S = os.path.join(TMP, "rc_short.json")
r_sh = run("split", SHORT_PATH, "-o", OUT_S, "--prefix", "SW")
CON_S = json.load(open(OUT_S, encoding="utf-8")) if os.path.isfile(OUT_S) else {"rows": []}

# 已就绪的契约（供 lint / cover / render 用）
GOOD = w("good.json", rc([row(1), row(2)])
         )
BAD_R1 = w("bad_r1.json", rc([row(1, threshold=None)]))
BAD_R2 = w("bad_r2.json", rc([row(1, kind=["NUM", "COLOR"])]))
BAD_R3 = w("bad_r3.json", rc([row(1, "untestable", reason=None)]))
WARN_R4 = w("warn_r4.json", rc([row(1, source={})]))
WARN_R5 = w("warn_r5.json", rc([row(1, trigger="超时并且离线", threshold="800ms 以及 1s")]))
BAD_R6 = w("bad_r6.json", rc([row(1, **{"shape": "table", "rule": "R-TAB-01"})]))
DUP_ID = w("dup.json", rc([row(1), row(1)]))
BAD_STATUS = w("bad_status.json", rc([row(1, "measurable_like")]))
MANY_UN = w("many_un.json", rc([row(1, "untestable"), row(2, "untestable"),
                                row(3, "untestable"), row(4)]))
PHANTOM_RULE = w("phantom_rule.json", rc([row(1, rule="R-NOT-EXIST")]))
BROKEN = w("broken.json", "{not json")
NOT_CONTRACT = w("notc.json", {"foo": 1})

# cover 用
CASES = w("cases.json", [
    {"id": "TC-VOI-001", "name": "用例1", "expected": "文案为本地标准文案", "contract_id": "RC-VOI-01"},
    {"id": "TC-VOI-002", "name": "用例2", "expected": "无播报", "contract_id": ["RC-VOI-02"]},
])
CASES_NONE = w("cases_none.json", [
    {"id": "TC-VOI-009", "name": "未回指", "expected": "随便"},
])
CASES_PHANTOM = w("cases_phantom.json", [
    {"id": "TC-VOI-010", "name": "编造回指", "expected": "随便", "contract_id": "RC-VOI-99"},
])

# ---------------------------------------------------------------------------
# 断言
# ---------------------------------------------------------------------------
checks = {}


def add(k, v):
    checks[k] = bool(v)


# A. split
add("split 退出码 0", r_split.returncode == 0)
add("split 打印规则→行统计", "条规则 →" in r_split.stdout)
add("split 契约 ID 用 --prefix", all(r["id"].startswith("RC-%s-" % PREFIX)
                                 for r in CONTRACT["rows"]))
add("split 契约 ID 全局唯一",
    len({r["id"] for r in CONTRACT["rows"]}) == len(CONTRACT["rows"]))
add("split 一规则多行（8 条规则 → 多行）", len(CONTRACT["rows"]) > len(REQS))
add("split 去掉开头编号（'3. AI 动态…' 不应留 '3.'）",
    "3. AI" not in str(BY_RULE.get("R-VOI-01", [{}])[0].get("text", "")))
add("split 表格型按记录拆成 3 行", len(CON_T["rows"]) == 3)
add("split 表格每条记录都回指源规则",
    all(r.get("rule") == "R-TAB-01" for r in CON_T["rows"]))
add("split 表格标记 parent_table", all(r.get("parent_table") for r in CON_T["rows"]))
add("split 表格记录带优先级时不把 P0 当数值",
    all("P0" not in str(r.get("threshold") or "") for r in CON_T["rows"]))

# B0. 表格型脏数据（2026-12-08 修的四个真坑，此前 0 覆盖）
#   · 单元格内含「；」→ 一条记录被切成碎片（R-011 15 条算成 22 行）
#   · 「是否播 = 提前3s播」是结果不是属性 → 曾判成缺 observe
#   · 编号列「P0-HR1」里的 1 曾混进 threshold
#   · 决策树「条件 → 结论」：条件侧没进 trigger、"→ 不播"没进 observe
DIRTY = [
    {"id": "R-DRT-01", "module": "设备端-语音", "section": "5", "source_line": 70,
     "text": "表【训练节点 | 触发条件 | 优先级 | 播报内容 | 冲突处理规则 | 是否必须播】："
             "速度上调 | Δ取max(1.0 km/h, 8%×当前值)；变化后维持≥5s才播；提前3s播 | P1 | "
             "中文\"准备加速，跟上节奏。\" | 优先于阶段解释 | 是；"
             "训练进度过半 | 已完成 50%，只触发一次 | P4 | 中文\"已完成一半。\" | 可延迟或取消 | 否"},
    {"id": "R-DRT-02", "module": "设备端-语音", "section": "5", "source_line": 80,
     "text": "表【场景 | 是否播】：8 → 10 km/h（持续30s） | 提前3s播；8 → 8.3 km/h | 不播"},
    {"id": "R-DRT-03", "module": "设备端-语音", "section": "5", "source_line": 90,
     "text": "表【编号 | 触发条件 | 说明】：P0-HR1 | HR ≥ 95% HRmax，持续 ≥ 10s | 接近理论最大心率"},
    {"id": "R-DRT-04", "module": "设备端-语音", "section": "6", "source_line": 95,
     "text": "冷却/冲突检查（20s、5s内多参数合并）→ 冲突则延迟/合并/取消"},
    {"id": "R-DRT-05", "module": "设备端-语音", "section": "6", "source_line": 96,
     "text": "20s 内是否已有同类播报？是 → 延迟 / 合并 / 取消"},
    {"id": "R-DRT-06", "module": "设备端-语音", "section": "7", "source_line": 99,
     "text": "表【系统事件类型 | 处理 | 模板规则】：安全事件 | 系统优先，课程文案取消 | 无；"
             "参数变化 | 可拼接 | 模板A：课程文案 + 参数变化；模板B：课程文案 + 阶段切换"},
]
DIRTY_PATH = w("req_dirty.json", DIRTY)
OUT_D = os.path.join(TMP, "rc_dirty.json")
run("split", DIRTY_PATH, "-o", OUT_D, "--prefix", "DRT")
CON_D = json.load(open(OUT_D, encoding="utf-8")) if os.path.isfile(OUT_D) else {"rows": []}
DBY = {}
for _r in CON_D.get("rows", []):
    DBY.setdefault(_r.get("rule"), []).append(_r)


def drow(rid, i=0):
    return (DBY.get(rid) or [{}])[i]


add("表格内分号不切碎记录（6 列表 2 条记录 = 2 行）", len(DBY.get("R-DRT-01", [])) == 2)
add("单元格内分号内容不丢（'变化后维持≥5s才播' 留在 trigger）",
    "变化后维持" in str(drow("R-DRT-01").get("trigger")))
add("播报内容列进 observe 而不是 trigger",
    "准备加速" in str(drow("R-DRT-01").get("observe")))
add("优先级列仍只进 priority（P1 不进阈值）",
    drow("R-DRT-01").get("priority") == "P1"
    and "P1" not in str(drow("R-DRT-01").get("threshold") or ""))
add("「是否播 = 提前3s播」判 observe（结果不是属性）",
    "提前3s播" in str(drow("R-DRT-02").get("observe")))
add("编号列 P0-HR1 的 1 不进 threshold",
    "HR1" not in str(drow("R-DRT-03").get("threshold") or ""))
add("决策树箭头前的条件进 trigger",
    "冷却" in str(drow("R-DRT-04").get("trigger")))
add("疑问句式条件进 trigger",
    "是否已有同类播报" in str(drow("R-DRT-05").get("trigger")))
add("箭头后的结论进 observe",
    "延迟" in str(drow("R-DRT-04").get("observe")))
add("尾部残余记录并入上一条最后一格（模板A/模板B 同格，不另起一行）",
    len(DBY.get("R-DRT-06", [])) == 2
    and "模板B" in str(drow("R-DRT-06", 1).get("observe"))
    and "模板A" in str(drow("R-DRT-06", 1).get("observe")))

# B. 三态：U1–U5
add("U1 范围声明 → untestable", st("R-VOI-01") and all(s == "untestable" for s in st("R-VOI-01")))
add("U1 的理由以 U1 开头",
    all((r.get("reason") or "").startswith("U1") for r in BY_RULE.get("R-VOI-01", [{}])))
add("U2 算法中间式 → untestable", st("R-VOI-02") and all(s == "untestable" for s in st("R-VOI-02")))
add("U2 的理由以 U2 开头",
    all((r.get("reason") or "").startswith("U2") for r in BY_RULE.get("R-VOI-02", [{}])))
add("U3 原则机制 → untestable", st("R-VOI-03") and all(s == "untestable" for s in st("R-VOI-03")))
add("U3 的理由以 U3 开头",
    all((r.get("reason") or "").startswith("U3") for r in BY_RULE.get("R-VOI-03", [{}])))
add("U4 无判别要素 → untestable", st("R-VOI-04") and all(s == "untestable" for s in st("R-VOI-04")))
add("U5 符号占位 → untestable", st("R-VOI-05") and all(s == "untestable" for s in st("R-VOI-05")))
add("可测规则（800ms + 播报文案）→ measurable",
    st("R-VOI-06") == ["measurable"])
add("可测行的 kind 命中 NUM",
    "NUM" in (BY_RULE.get("R-VOI-06", [{}])[0].get("kind") or []))
add("可测行四槽位齐全",
    all(BY_RULE.get("R-VOI-06", [{}])[0].get(k) for k in ("trigger", "observe", "threshold")))
add("模糊词规则 → needs_info（不是 untestable）", st("R-VOI-07") == ["needs_info"])
add("表格型逐字文案行判 measurable",
    any(x["status"] == "measurable" and "TXT" in x["kind"] for x in BY_RULE.get("R-VOI-08", [])))
add("全部 untestable 规则进 excluded 清单",
    {e["rule"] for e in CONTRACT.get("excluded", [])} >= {"R-VOI-01", "R-VOI-04", "R-VOI-05"})

# B2. 不误伤：短规则 0 条 untestable
add("开关集样短规则 0 条 untestable（判据不许过窄）",
    not [r for r in CON_S["rows"] if r["status"] == "untestable"])
add("实体规则（麦克风+总开关）不当不可测",
    all(r["status"] != "untestable" for r in CON_S["rows"] if r["rule"] == "R-SW-01"))
add("逐字文案被识别成 TXT",
    any("TXT" in (r.get("kind") or []) for r in CON_S["rows"] if r["rule"] == "R-SW-02"))
add("逐字文案规则不判不可测",
    all(r["status"] != "untestable" for r in CON_S["rows"] if r["rule"] == "R-SW-02"))

# C. lint
r_l_good = run("lint", GOOD)
add("lint 全绿退出码 0", r_l_good.returncode == 0)
add("lint 全绿输出「全部通过」", "全部通过" in r_l_good.stdout)
add("lint 默认 gate=warn", "gate=warn" in r_l_good.stdout)
r_l_r1 = run("lint", BAD_R1)
add("R1 measurable 缺 threshold → 阻断", r_l_r1.returncode == 1)
add("R1 报文点名 threshold", "threshold" in r_l_r1.stdout)
add("R2 自造 kind → 阻断", run("lint", BAD_R2).returncode == 1)
add("R2 报文列出 8 类", "NUM/TXT/ACT" in run("lint", BAD_R2).stdout)
add("R3 untestable 无 reason → 阻断", run("lint", BAD_R3).returncode == 1)
r_l_r4 = run("lint", WARN_R4)
add("R4 无来源锚点 → 告警且不阻断", r_l_r4.returncode == 0 and "R4" in r_l_r4.stdout)
r_l_r5 = run("lint", WARN_R5)
add("R5 多断言未拆 → 告警", r_l_r5.returncode == 0 and "R5" in r_l_r5.stdout)
add("R6 表格型只 1 行 → 阻断", run("lint", BAD_R6).returncode == 1)
add("R6 报文提示'表格必须一行一条'", "一行一条" in run("lint", BAD_R6).stdout)
add("重复契约 id → 阻断", run("lint", DUP_ID).returncode == 1)
add("非法 status → 阻断", run("lint", BAD_STATUS).returncode == 1)
r_l_un = run("lint", MANY_UN)
add("不可测占比 >40% → 告警", "R7" in r_l_un.stdout)
add("R7 在 warn 档不阻断", r_l_un.returncode == 0)
r_l_ref = run("lint", PHANTOM_RULE, "--requirements", REQS_PATH)
add("引用不存在的 R-ID → 告警", "R-NOT-EXIST" in r_l_ref.stdout)
JSON_OUT = os.path.join(TMP, "lint.json")
r_l_json = run("lint", BAD_R1, "--format", "json", "--gate", "block", "-o", JSON_OUT)
_js = json.load(open(JSON_OUT, encoding="utf-8")) if os.path.isfile(JSON_OUT) else {}
add("lint --format json 可解析", _js.get("pass") is False)
add("lint json 里有 block 明细", bool(_js.get("block")))
add("lint --gate block 时不可测滥用升级为阻断",
    run("lint", MANY_UN, "--gate", "block").returncode == 1)

# D. cover 三分母
r_c = run("cover", GOOD, CASES)
add("cover 两张都回指 → 覆盖率 100%", "100.0%" in r_c.stdout)
add("cover 全回指退出码 0", r_c.returncode == 0)
r_c0 = run("cover", GOOD, CASES_NONE)
add("cover 未回指 → 退出码 1", r_c0.returncode == 1)
add("cover 零覆盖显示 0.0%", "0.0%" in r_c0.stdout)
r_c_un = run("cover", MANY_UN, CASES)
add("cover 不可测行不进可测分母", "不可测" in r_c_un.stdout and "不可算" in r_c_un.stdout)
add("cover needs_info 单列待确认", "待确认，不计入覆盖率" in r_c_un.stdout)
r_c_ph = run("cover", GOOD, CASES_PHANTOM)
add("cover 剔除不存在的契约回指（假覆盖）", "RC-VOI-99" in r_c_ph.stdout)
add("cover 全 phantom 时覆盖率为 0 而非 100%", "0.0%" in r_c_ph.stdout)
r_c_empty = w("empty_cases.json", [])
add("cover 零用例时记「0.0%」而非报错",
    "0.0%" in run("cover", GOOD, r_c_empty).stdout)
UN_ONLY = w("un_only.json", rc([row(1, "untestable")]))
add("cover 零分母（无可测行）记「无样本」不记 0%",
    "无样本" in run("cover", UN_ONLY, CASES).stdout)

# E. render
r_rend = run("render", GOOD)
add("render 输出七列表头", "判定阈值·单位" in r_rend.stdout and "断言类型" in r_rend.stdout)
add("render 含可测分区", "## 可测" in r_rend.stdout)
r_rend_un = run("render", MANY_UN)
add("render 含不可测分区", "## 不可测" in r_rend_un.stdout)
add("render 含理由列", "理由" in r_rend_un.stdout)
add("render 含本次不测清单分区（有 excluded 时）", "本次不测清单" in r_rend.stdout or
    "本次不测清单" in run("render", os.path.join(TMP, "rc.json")).stdout)

# F. 退出码契约（一码一义）
add("缺契约文件 → exit 2", run("lint", os.path.join(TMP, "nope.json")).returncode == 2)
add("非法 JSON → exit 2", run("lint", BROKEN).returncode == 2)
add("契约结构不成立 → exit 2", run("lint", NOT_CONTRACT).returncode == 2)
add("缺需求文件 → split exit 2",
    run("split", os.path.join(TMP, "nope.json"), "-o", os.path.join(TMP, "x.json")).returncode == 2)
add("无子命令 → exit 2", run().returncode == 2)
add("--help → exit 0", run("--help").returncode == 0)
add("子命令带 --help → exit 0", run("cover", "--help").returncode == 0)

# G. 一致性：kind 只认 assertion_lexicon 的 8 类
sys.path.insert(0, os.path.join(SKILL, "scripts"))
try:
    import assertion_lexicon as LEX
    EIGHT = set(LEX.ASSERTION_CLASSES.keys())
except Exception:
    EIGHT = {"NUM", "TXT", "ACT", "UNIQ", "INV", "NEG", "BND", "PHEN"}
all_kinds = {k for r in CONTRACT["rows"] + CON_S["rows"] for k in (r.get("kind") or [])}
add("kind 取值全部落在 assertion_lexicon 的 8 类内", all_kinds and all_kinds <= EIGHT)
add("契约不新增第九类断言", len(EIGHT) == 8)

# ---------------------------------------------------------------------------
print("--- 断言 ---")
bad = 0
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
    if not v:
        bad += 1
print("\n%d/%d 通过" % (len(checks) - bad, len(checks)))
print("临时目录:", TMP)
sys.exit(1 if bad else 0)
