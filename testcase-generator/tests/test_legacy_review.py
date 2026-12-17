"""存量库按范围、来源、修改事件和可执行性回归。全部输入为临时夹具。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

scripts = Path(os.environ.get("TC_SKILL") or Path(__file__).resolve().parents[1]) / "scripts"
sys.path.insert(0, str(scripts))
import legacy_review as lr
import normalize_legacy as nl
import score_testcases as sc
import step_lines as lines


def check(label, result):
    if not result:
        raise AssertionError(label)
    print("PASS", label)


def run(script, *args):
    return subprocess.run([sys.executable, str(scripts/script), *args], cwd=work,
                          capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))


def dump(name, data):
    (work/name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


base = dict(id="A", name="正确密码登录", module="账户", priority="P1", test_type="功能测试",
            precondition="登录页已打开", steps="点击登录按钮", expected="进入账户首页", coverage_rule="R-1")
check("标题条件和具名按钮", not any(v["count"] for v in nl.diagnose([base],"module").values()))
check("模块分布不定级", nl.diagnose([base])["优先级失衡"]["count"] == 1)
check("缺动作不能靠模板补足", not sc.step_evidence("1. 服务端版本较高，观察页面响应与结果")[0])
check("位置套话不能代替按钮名", sc.step_evidence("点击按钮（操作位置：当前页面内）")[1])
check("具名按钮不误判", not sc.step_evidence("点击 Continue 按钮（操作位置：当前页面内）")[1])
check("实体键", sc.step_evidence("按压速度加键")[0])
check("负向邮箱样本", not nl.is_placeholder_data({"邮箱":"abc"},dict(base,steps="输入非法邮箱",expected="格式错误")))
check("模块锚点不给满分", sc.score_case(dict(base,coverage_rule="账户"),{})["breakdown"]["coverage"] < 90)
check("模块锚点进入无效清单", lr.trace_status(dict(base,coverage_rule="账户"),None)=="invalid")
check("多重映射须逐个命中", lr.trace_status(dict(base,coverage_rule="R-1；ZZ-2"),{"R-1"})=="invalid")
check("自定义编号", lr.trace_status(dict(base,coverage_rule=["ZL-8","R-1"]),{"ZL-8","R-1"})=="matched")
check("仅空分隔符", lr.trace_status(dict(base,coverage_rule=" ;； "),None)=="missing")
check("识别多步骤", lines.split_inline_steps("1. 选择课程2. 开始播放")=="1. 选择课程\n2. 开始播放")
for value in ["1. 时间 05:00、剩余 15:00","1. 英制 4.0→4.2、点减号",
              "1. 查看设备（按钮1、按钮2、按钮3）","1. 显示「1. 红2. 蓝」",
              "1. 选择 2. Dezember 2026","1. 1,234.52. 价格","1. 版本 v1.2.3",
              "1. 例 UTC-52. 查验时区","1. 见步骤2. 的说明"]:
    check("保持原文 "+value, lines.split_inline_steps(value)==value)
for value in ["1. 00:00:", "1. 更新为 16:412. 记录", "1. UTC-52. 查验", "2. 切至8.03. 听播报"]:
    check("数字粘连需复核 "+value, bool(lines.review_reason(value)))

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    dump("cases.json",[base])
    dump("rules.json",{"rules":[{"id":"R-1"}]})
    (work/"edits.csv").write_text("模块,用例编号,字段,修改前\n账户,A,步骤,\"一\n二\"\n账户,A,步骤,三\n账户,A,标题,四\n",
                                  encoding="utf-8-sig")
    before = (work/"cases.json").read_bytes()
    result = run("normalize_legacy.py","cases.json","--scope","module","--changes","edits.csv",
                 "--audit-json","audit.json","-o","report.md")
    check("对账执行完成",result.returncode==0)
    report = json.loads((work/"audit.json").read_text(encoding="utf-8"))
    counts = report["changes"]
    check("多轮去重且支持 CSV 单元格换行", (counts["events"],counts["cases"],counts["fields"])==(3,1,2))
    check("未提供清单时映射待核",report["totals"]["unverified"]==1)
    check("模块没有全库失衡结论",report["diagnostics"]["优先级失衡"] is None)
    check("禁止覆盖输入",run("normalize_legacy.py","cases.json","-o","cases.json").returncode==2)
    check("原文保留",(work/"cases.json").read_bytes()==before)
    args = ["cases.json","--scope","module","--requirement-rules","rules.json"]
    result = run("prescreen.py", *args)
    check("无设计方法不能显示一致或全通过",result.returncode==0 and "设计方法一致：" not in result.stdout
          and "预审全部通过" not in result.stdout and "第 12 项" in result.stdout)
    dump("cases.json",[dict(base,priority="P9")])
    check("模块仍校验逐条优先级",run("prescreen.py",*args).returncode==1)
    dump("cases.json",[dict(base,coverage_rule="")])
    check("提供清单时缺映射阻断",run("prescreen.py",*args).returncode==1)
    result = run("score_testcases.py","cases.json")
    check("只有追溯缺口单列",result.returncode==1 and "仅缺规则映射 1 条" in result.stdout)
    dump("cases.json",[dict(base,steps="点击按钮（操作位置：当前页面内）")])
    result = run("prescreen.py",*args)
    check("预审识别填充式改写",result.returncode==1 and "移除套话" in result.stdout)
    dump("cases.json",[dict(base,coverage_rule="R-1;ZL-9")])
    check("额外未知自定义 ID 阻断",run("prescreen.py",*args).returncode==1)
    dump("cases.json",[dict(base,coverage_rule="R-1",steps="1. 点击登录按钮2. 查看账户")])
    check("预审依然阻断挤行",run("prescreen.py",*args).returncode==1)
    cases = [base,dict(base,id="B",coverage_rule=""),dict(base,id="C",coverage_rule="ZZ-1"),
             dict(base,id="D",coverage_rule="", exploratory=True)]
    totals = lr.review(cases,work/"rules.json")["totals"]
    check("四种追溯状态总数守恒",all(totals[k]==1 for k in ("matched","missing","invalid","exploratory")))

