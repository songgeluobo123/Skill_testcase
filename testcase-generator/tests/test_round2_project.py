import sys, pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import prescreen as p, coverage_audit as c, mutation_audit as m
aliases={'兼容性测试': '兼容测试', '安全测试': '安全性测试', '稳定性测试': '可靠性测试', '数据一致性测试': '数据测试', '业务测试': '功能测试', '网络测试': '可靠性测试', '并发测试': '性能测试', '国际化测试': '兼容测试', '埋点测试': '接口测试', '日志测试': '接口测试'}
assert "尽量" not in p.strip_display_literals('1. 展示「请尽量靠近路由器」提示')
assert "流畅" in p.strip_display_literals('1. 动画运行流畅')
assert "流畅" in p.strip_display_literals('1. 动画运行“流畅”')
assert len(p.INLINE_STEP_RE.findall(p.strip_display_literals('2. 显示 28. November 2026')))==1
assert len(p.INLINE_STEP_RE.findall(p.strip_display_literals('1. 输入账号 2. 点击登录')))==2
for a,b in aliases.items():
    assert p.norm_test_type(a)==b and b in p.VALID_TEST_TYPES
assert p.norm_test_type("虚构类型") not in p.VALID_TEST_TYPES
r=[dict(id="ZL-SB-测试",module="目标",text="独立内容")]
assert c.audit([dict(id="C",module="",coverage_rule="ZL-SB-测试")],r,threshold=1)["covered_rules"]==1
assert c.audit([dict(id="C",module="",coverage_rule="ZL-未知")],r,threshold=1)["covered_rules"]==0
rules=[dict(id="R-1",text="原文",module="目标")]
contract={"rows":[dict(id="RC-1",rule="R-1",priority="P0",status="measurable",trigger="开始",observe="显示倒计时",threshold="3秒",kind=["NUM"])]}
a,s,i=m.apply_contract(rules,contract)
assert a[0]["priority"]=="P0" and "显示倒计时" in s["R-1"][0]["text"]
assert "priority" not in rules[0]
print("PASS round2 aliases anchors contract single-row priority")
