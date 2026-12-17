"""新增设计模式的正例与故障注入。"""
from pathlib import Path
import copy
import os
import sys
import json
import subprocess
import tempfile

scripts = Path(os.environ.get("TC_SKILL") or Path(__file__).resolve().parents[1]) / "scripts"
sys.path.insert(0,str(scripts))
from design_plan import load_plan, draft, audit, expand_range
from score_testcases import score_case, DEFAULT_DATA_RULES

def check(label, ok):
    assert ok, label
    print("PASS",label)

with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    def write(name,data):
        (root/name).write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    def run(script,*args):
        return subprocess.run([sys.executable,str(scripts/script),*args],cwd=root,encoding="utf-8",
                              env=dict(os.environ,PYTHONIOENCODING="utf-8"),capture_output=True)
    spec = dict(id="Q",rule="R-001",field="数量",min=1,max=10,step=1,
                when="提交数量{value}",accept="已保存数量为{value}",reject="拒绝保存，原数量保持为5")
    simple = dict(id="V",rule="ZL-02",method="场景法",given="已打开设置页",
                  when="点击关于",then="显示版本号2.1")
    write("rules.json",[dict(id="R-001"),dict(id="ZL-02")])
    write("plan.json",dict(ranges=[spec],points=[simple]))
    plan = load_plan(root/"plan.json")
    check("两端三值",list(plan)[1:]==["Q@0","Q@1","Q@2","Q@9","Q@10","Q@11"])
    check("小区间去重",len(list(expand_range(dict(spec,max=2))))==4)
    check("小数精度",[p["data"]["数量"] for p in expand_range(dict(spec,min="0.1",max="0.3",step="0.1"))]==["0.0","0.1","0.2","0.3","0.4"])
    check("生成草稿",run("design_plan.py","plan.json","--draft","c.json").returncode==0)
    check("不覆盖已有草稿",run("design_plan.py","plan.json","--draft","c.json").returncode==2)
    cases = json.loads((root/"c.json").read_text(encoding="utf-8"))
    def screen(rows,code,token):
        write("c.json",rows)
        r=run("prescreen.py","c.json","--requirement-rules","rules.json","--design-plan","plan.json","--range-mode","block")
        if r.returncode!=code or token not in r.stdout+r.stderr:
            raise AssertionError((code,token,r.stdout,r.stderr))
        print("PASS",token)
    screen(cases,1,"缺少文本字段")
    for row in cases:
        row.update(module="设置",priority="P1",test_type="模块功能测试",name=row["steps"])
        if row["point_id"]!="V":
            row.update(precondition="数量编辑页，已保存数量为5",test_type="边界测试")
    screen(cases,0,"测试点证据 7/7")
    check("无需数据及短步骤不扣分",run("score_testcases.py","c.json").returncode==0)
    excel_args = ["c.json","--with-rtm","rules.json","--design-plan","plan.json"]
    from openpyxl import load_workbook
    check("计划追溯导出",run("to_excel.py",*excel_args,"-o","out.xlsx").returncode==0)
    wb=load_workbook(root/"out.xlsx")
    check("只读场景按计划追溯", wb.worksheets[1]["E3"].value=="全覆盖" and "1/1" in wb.worksheets[1]["H3"].value)
    wb.close()
    screen(cases[:-1],1,"缺口 Q@11")
    check("缺点停止导出",run("to_excel.py",*excel_args,"-o","bad.xlsx").returncode!=0 and not (root/"bad.xlsx").exists())
    for field,value,why in [("expected","允许保存","未在同一步"),("expected","正常","空泛描述"),
                            ("steps","输入11\n点击提交","不对应"),("test_data",{"数量":110},"测试数据与计划"),
                            ("coverage_rule","R-001;R-100","精确回指"),("design_method",["场景法"],"主方法"),
                            ("priority","P9","优先级应为"),("point_id","X","未知 point_id")]:
        screen(cases[:-1]+[dict(cases[-1],**{field:value})],1,why)
    write("rules.json",[dict(id="R-001"),dict(id="ZL-02"),dict(id="R-003")])
    screen(cases,1,"R-003 未设计")
    bad = dict(cases[-1],test_data={"手机号":"123"},invalid_fields=["手机号"],expected="提示号码无效，拒绝保存")
    def grade(c):
        return score_case(c,DEFAULT_DATA_RULES)["breakdown"]["executability"]
    check("有意无效号码",grade(bad)==100)
    check("不放行无说明的错误号码",grade(dict(bad,invalid_fields=[]))<90)
    check("无拒绝判据不能豁免",grade(dict(bad,expected="已保存"))<90)
    for m,attr,expected,wrong in [("状态迁移法","state_path",["T1"],["T2"]),
                                  ("组合测试法","facets",{"端":"安卓","网络":"断网"},{"端":"安卓","网络":"在线"})]:
        p = dict(simple,method=m,given="安卓断网",**{attr:expected})
        row = dict(cases[0],precondition="安卓断网",design_method=[m],**{attr:expected})
        def hits(c):
            return audit([c],{"V":p},{"ZL-02"})[2]
        check(m+"路径或组合应精确匹配",hits(row)==1 and hits(dict(row,**{attr:wrong}))==0)
    write("plan.json",dict(points=[dict(simple,method="判定表法",conditions={"角色":"游客"})]))
    screen(cases,2,"至少需要两个明确条件")
from design_plan import writing_issues
base=dict(name="访客删除草稿",precondition="访客已打开草稿详情",steps="点击删除",expected="删除入口置灰，草稿仍在列表中")
for field,value in [
        ("name","验证草稿删除是否正常"),("name","功能测试"),
        ("precondition","同上一条用例"),("steps","点击按钮"),("steps","输入正确数据"),
        ("steps","观察结果"),("expected","保存成功"),("expected","结果符合预期"),
        ("expected","点击删除"),("expected","应跳转"),("expected","待填写")]:
    check("写作拦截 "+value, bool(writing_issues(dict(base,**{field:value}))[0]))
for row in [dict(base,steps="查看删除入口"),dict(base,steps="点击保存",expected="顶部显示「保存成功」"),
            dict(base,steps="1. 点击保存\n2. 刷新列表",expected="1. 弹窗关闭\n2. 列表保留原记录")]:
    check("允许短句、逐字文案和分步核对",not writing_issues(row)[0])
check("长步骤仅提示",writing_issues(dict(base,steps="输入"+"文"*68))[1])
