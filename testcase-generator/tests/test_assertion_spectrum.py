"""assertion_spectrum.py / assertion_lexicon.py 回归（P0）

治的病：技能六道闸门都在问"写了没有 / 杀不杀得死"，没有一道问"该断哪几个维度"。
本测试守三件事，任何一条破了都说明谱会开始骗人：

1. **INV 判据不能放宽**——"功能不受影响""其他设备应同步"必须判为"非不变量"，
   否则报告会满屏告警，用户第一件事就是把闸门关掉（真实库 69 条命中只 3 条为真的教训）。
2. **INV 覆盖率的分母是场景，不是模块总条数**——否则一条用例写了"其他列表不变"，
   整个 396 条的模块就全绿，那是 coverage_audit 踩过的假覆盖。
3. **谱只读**——退出码恒 0、不改用例文件、不新增 Excel 列。它是报告，不是闸门。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.environ.get("TC_SKILL") or os.path.dirname(HERE)
SCRIPTS = os.path.join(SKILL, "scripts")
PY = sys.executable

sys.path.insert(0, SCRIPTS)
import assertion_lexicon as L          # noqa: E402
import assertion_spectrum as S         # noqa: E402

PASS = FAIL = 0
FAILS = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}")
    else:
        FAIL += 1
        FAILS.append(name)
        print(f"FAIL {name}  {detail}")


def run(args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([PY, os.path.join(SCRIPTS, "assertion_spectrum.py")] + args,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)


# ---------------------------------------------------------------- 夹具

TMP = tempfile.mkdtemp(prefix="spectrum_")

CASES = {"cases": [
    # OTA 模块：3 条多对象场景，全部只断言"目标变了"
    {"id": "TC-OTA-001", "module": "OTA", "name": "OTA 仅目标设备升级", "priority": "P0",
     "steps": "对设备 A 下发升级，其余设备保持待机",
     "expected": "1. 设备 A 升级完成，版本号为 v1.2.3", "coverage_rule": "R-OTA-1"},
    {"id": "TC-OTA-002", "module": "OTA", "name": "OTA 批量下发", "priority": "P0",
     "steps": "批量下发升级到所有设备",
     "expected": "1. 全部设备升级完成，进度 100%", "coverage_rule": "R-OTA-1"},
    {"id": "TC-OTA-003", "module": "OTA", "name": "OTA 多台同时升级", "priority": "P1",
     "steps": "多台设备同时升级",
     "expected": "1. 每台设备升级完成，不超时", "coverage_rule": "R-OTA-1"},

    # 体重模块：写了 INV（但 steps 无多对象词 → 不算场景用例）
    {"id": "TC-WT-001", "module": "体重", "name": "修改当前用户体重并保存", "priority": "P1",
     "steps": "进入个人信息，修改体重为 58.0 kg 并保存",
     "expected": "1. 体重保存为 58.0 kg2. 其他用户体重应仍为 70.0 kg", "coverage_rule": "R-WT-1"},

    # UI 模块：写了 INV 的弱写法
    {"id": "TC-UI-001", "module": "UI", "name": "解绑蓝牙外设后其他设备影响", "priority": "P2",
     "steps": "解绑蓝牙外设，查看其他设备列表",
     "expected": "1. 其他设备不受影响", "coverage_rule": "R-UI-1"},
]}

RULES = {"rules": [
    {"id": "R-OTA-1", "module": "OTA", "priority": "P0",
     "text": "仅目标设备进入升级状态，其余设备保持待机"},
    {"id": "R-WT-1", "module": "体重", "priority": "P1",
     "text": "修改当前用户体重并保存"},
    {"id": "R-UI-1", "module": "UI", "priority": "P2",
     "text": "解绑蓝牙外设后其他设备不受影响"},
]}

CASES_P = os.path.join(TMP, "cases.json")
RULES_P = os.path.join(TMP, "rules.json")
with open(CASES_P, "w", encoding="utf-8") as f:
    json.dump(CASES, f, ensure_ascii=False, indent=2)
with open(RULES_P, "w", encoding="utf-8") as f:
    json.dump(RULES, f, ensure_ascii=False, indent=2)

# ---------------------------------------------------------------- 1. 8 类定义

check("8 类断言齐全（NUM/TXT/ACT/UNIQ/INV/NEG/BND/PHEN）",
      set(L.ASSERTION_CLASSES) == set(L.CLASS_ORDER) and len(L.CLASS_ORDER) == 8,
      str(sorted(L.ASSERTION_CLASSES)))
check("INV 属强断言（单独命中即可判红）", "INV" in L.STRONG_CLASSES)
check("NEG/BND 属弱断言（单独命中不算数）",
      {"NEG", "BND"} == L.WEAK_CLASSES, str(L.WEAK_CLASSES))
check("PHEN 标为需求侧（用例侧无法覆盖）", L.ASSERTION_CLASSES["PHEN"]["strength"] == "n/a")

# ---------------------------------------------------------------- 2. INV 判据（不许放宽）

NOT_INV = [
    "功能不受影响",                                  # 无对象范围的纯弱词
    "不出现其它语种月名（如 août）",                   # 是否定，不是影响面
    "内容位置保持不变",                               # 同对象不变
    "其他设备应同步",                                 # 只有对象没有保持内容
    "加载图标位置与动画不受影响",                       # 同页面邻接 UI，不是业务对象
    "启动流程完整：品牌页→版本检查→登录界面，无中断、无回退",   # “无中断”是夸流程，不是失败回退
    "RPE 已记录2. 锚点不变3. 能力阶段调整不变",         # 列表序号 “记录2” 不能当对象
]
IS_INV = [
    "其它两列保持不变",
    "单列滑动仅改变该列数值，其它两列保持不变",
    "其他用户体重应仍为 58.0 kg，变更条数应为 1",
    "中断后系数回退至上一次有效值",
    "校准失败后系数应回滚到上一次有效值，不留脏数据",
    "登录失败，停留登录页，未进入首页，本地不写入登录态/token",
    "其余 3 台保持待机、无升级进度",
]
miss_n = [(t, L.detect_inv(t)) for t in NOT_INV if L.detect_inv(t)["hit"]]
check(f"非 INV 的 {len(NOT_INV)} 条反例全部不命中", not miss_n, str(miss_n))
miss_p = [t for t in IS_INV if not L.detect_inv(t)["hit"]]
check(f"INV 的 {len(IS_INV)} 条正例全部命中", not miss_p, str(miss_p))
check("弱写法单独识别（对象有、保持内容不可判定）",
      L.detect_inv_weak("其他设备不受影响") == "不受影响"
      and not L.detect_inv("其他设备不受影响")["hit"])
check("无对象的“不受影响”不算弱写法", L.detect_inv_weak("功能不受影响") == "")

# ---------------------------------------------------------------- 3. 用例侧判类

check("列表序号 “1.” 不算具体数值",
      "NUM" not in L.classify_expected("1. 设备开机自动进入2. 跳转登录界面"))
check("带单位数值算具体数值", "NUM" in L.classify_expected("升级进度 100%"))
check("引号内原文算逐字文案", "TXT" in L.classify_expected("提示「二维码已失效」"))
check("多类可同时命中", {"NUM", "INV"} <= L.classify_expected(
    "其他用户体重应仍为 58.0 kg，变更条数应为 1"))

# ---------------------------------------------------------------- 4. 需求侧判类

need = L.classify_requirement("仅目标设备（1 台）进入升级状态，其余 3 台保持待机")
check("含“仅…其余”的规则要求 INV", "INV" in need, str(need))
check("含具体数值的规则要求 NUM", "NUM" in need, str(need))
need2 = L.classify_requirement("修改当前用户体重并保存")
check("含“当前+对象”的规则要求 INV（弱依据）", "INV" in need2, str(need2))
need3 = L.classify_requirement("点击保存按钮")
check("无对象无数值的规则不要求 INV", "INV" not in need3, str(need3))

# ---------------------------------------------------------------- 5. 谱：模块聚合

cases = S.load_cases(CASES_P)
res_mod = S.build_spectrum(cases, None, min_classes=3)
check("模块聚合：3 个模块 → 3 个单元", res_mod["unit_total"] == 3, str(res_mod["unit_total"]))
by = {r["key"]: r for r in res_mod["rows"]}

ota = by["OTA"]
check("OTA：识别出 3 条多对象场景", ota["inv_scene_total"] == 3, str(ota["inv_scene_total"]))
check("OTA：0 条有 INV → 判缺口", ota["inv_status"] == "gap" and "INV" in ota["gap"],
      f"{ota['inv_status']} {ota['gap']}")
check("已确认的缺口不被“需求侧信息不足”掩盖", ota["verdict"] == "缺口", ota["verdict"])
check("OTA：INV 覆盖率 0%", ota["inv_ratio"] == 0.0)

wt = by["体重"]
check("体重：无多对象场景 → 不判 INV 缺口", wt["inv_status"] == "cue_only",
      wt["inv_status"])
check("体重：待确认不算缺口（不拉低达标率）", "INV" not in wt["gap"], str(wt["gap"]))

ui = by["UI"]
check("UI：弱写法单独计数 1 条", ui["inv_weak"] == 1, str(ui["inv_weak"]))
check("UI：弱写法仍判缺口（方向对但判不了红）", "INV" in ui["gap"], str(ui["gap"]))
check("UI：建议文案提示补具体值",
      any("不受影响" in a for a in ui["advice"]), str(ui["advice"]))

check("全库逐类覆盖率含 7 类（不含 PHEN）",
      len(res_mod["class_coverage"]) == 7, str(res_mod["class_coverage"]))
check("INV 在全库的用例覆盖率被统计", any(c == "INV" and n == 1
                                          for c, n, _ in res_mod["class_coverage"]),
      str(res_mod["class_coverage"]))

# ---------------------------------------------------------------- 6. 谱：逐需求

rules = S.load_rules(RULES_P)
res_rule = S.build_spectrum(cases, rules, min_classes=3)
check("逐需求：3 条规则 → 3 个单元", res_rule["unit_total"] == 3, str(res_rule["unit_total"]))
check("逐需求：模式标注为 coverage_rule",
      "coverage_rule" in res_rule["mode"], res_rule["mode"])
rb = {r["key"]: r for r in res_rule["rows"]}
check("逐需求：R-OTA-1 挂到 3 条用例", rb["R-OTA-1"]["case_count"] == 3,
      str(rb["R-OTA-1"]["case_count"]))
check("逐需求：R-OTA-1 判 INV 缺口", "INV" in rb["R-OTA-1"]["gap"])

# 需求侧信息不足：把门槛抬高到 6 类
res_strict = S.build_spectrum(cases, rules, min_classes=6)
check("--min-classes-per-rule 过高 → 标“需求侧信息不足”",
      any(r["verdict"] == "需求侧信息不足" for r in res_strict["rows"]),
      str([(r["key"], r["verdict"]) for r in res_strict["rows"]]))

# --only 过滤
res_only = S.build_spectrum(cases, None, min_classes=3, only=["INV"])
check("--only INV 只留 INV 缺口",
      all(set(r["gap"]) <= {"INV"} for r in res_only["rows"]),
      str([(r["key"], r["gap"]) for r in res_only["rows"]]))
check("--only INV 后 OTA 仍判缺口", {r["key"]: r for r in res_only["rows"]}["OTA"]["verdict"] == "缺口")

# ---------------------------------------------------------------- 7. CLI 契约

before = open(CASES_P, "rb").read()

r = run([CASES_P])
check("默认退出码 0（只读）", r.returncode == 0, f"exit={r.returncode} {r.stderr[-200:]}")
check("默认输出含谱表与 8 类口径", "断言谱" in r.stdout and "影响面" in r.stdout)

r = run([CASES_P, "--gate", "warn", "--gap-warn", "0.0"])
check("--gate warn 仍退出 0（只读承诺）", r.returncode == 0, f"exit={r.returncode}")
check("--gate warn 超线时打警告", "警告" in r.stderr, r.stderr[-200:])

out_md = os.path.join(TMP, "spectrum.md")
r = run([CASES_P, RULES_P, "-o", out_md])
check("-o 写文件成功", r.returncode == 0 and os.path.exists(out_md), f"exit={r.returncode}")
check("报告含“多对象场景清单”节", "多对象场景清单" in open(out_md, encoding="utf-8").read())

r = run([CASES_P, "--format", "json"])
j = None
try:
    j = json.loads(r.stdout)
except Exception as e:
    j = None
    check("json 输出可解析", False, str(e))
if j is not None:
    check("json 输出可解析", True)
    check("json 不含原始用例体（不打爆输出）",
          all("cases" not in row and "scenes" not in row for row in j["rows"]))
    check("json 带 inv_ratio 与 class_coverage",
          "inv_ratio" in j and "class_coverage" in j)

r = run([CASES_P, "--only", "FOO"])
check("未知断言类 → exit 2（参数错）", r.returncode == 2, f"exit={r.returncode}")
check("未知类有报错提示", "未知断言类" in r.stderr, r.stderr[:200])

r = run([os.path.join(TMP, "no_such.json")])
check("用例文件不存在 → exit 2", r.returncode == 2, f"exit={r.returncode}")

empty = os.path.join(TMP, "empty.json")
with open(empty, "w", encoding="utf-8") as f:
    json.dump({"cases": []}, f)
r = run([empty])
check("空用例库 → exit 2（不是崩溃 3）", r.returncode == 2, f"exit={r.returncode}")

# ---------------------------------------------------------------- 8. 只读性

check("跑完用例文件字节不变", open(CASES_P, "rb").read() == before)

# lexicon CLI
env = dict(os.environ, PYTHONIOENCODING="utf-8")
lc = subprocess.run([PY, os.path.join(SCRIPTS, "assertion_lexicon.py"),
                     "--text", "其他用户体重应仍为 58.0 kg", "--require", "--format", "json"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
j2 = json.loads(lc.stdout) if lc.returncode == 0 else {}
check("lexicon CLI 输出 covered/required/inv",
      j2.get("covered") and "inv" in j2, lc.stdout[:200])

print("\n" + "=" * 30)
print(f"通过 {PASS}/{PASS + FAIL}")
if FAILS:
    print("失败:", FAILS)
print("临时目录:", TMP)
sys.exit(1 if FAIL else 0)
