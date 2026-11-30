"""state_model.py（Step 3.6 状态模型）回归测试。

**最要紧的一组是 A/B/C 反向验收**：同样 6 条用例、同样优先级形状，只有 state_path 不同，
A'（无回滚路径）= 5/7、B'（补齐回滚与往返）= 7/7。这套数字来自本期调研的受控实验，
预审与评分对它们的输出逐字相同——新工具若看不出这 29 个百分点，方案就算失败。

其余反例都对应真实会犯的建模错误：
  · 状态标了初始却没人指向 → 不可达（分母虚高）
  · 非法边与合法边同「状态+事件」→ 同一输入既合法又非法
  · 迁移缺 action → 只能断言"成功/失败"，写不出"回滚成功但没发告警"
  · 用例引用了不存在的迁移 ID → 覆盖算术做不下去，必须 exit 2 而不是 1

运行：python tests/test_state_model.py
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

SKILL = os.environ.get("TC_SKILL") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SKILL, "scripts", "state_model.py")
PY = sys.executable
TMP = tempfile.mkdtemp(prefix="state_model_")

# ---------------- 基准模型：5 状态 / 7 合法迁移 / 9 迁移对 / 2 非法 ----------------
STATES = [
    {"id": "S1", "name": "待机", "initial": True},
    {"id": "S2", "name": "下载中"},
    {"id": "S3", "name": "安装中"},
    {"id": "S4", "name": "重启中"},
    {"id": "S5", "name": "回滚中"},
]
TRANS = [
    {"id": "T1", "from": "S1", "event": "开始升级", "to": "S2",
     "action": "进度从 0% 增长", "rule": "R-OTA-01"},
    {"id": "T2", "from": "S2", "event": "下载完成", "to": "S3",
     "action": "显示「正在安装，请勿断电」", "rule": "R-OTA-01"},
    {"id": "T3", "from": "S2", "event": "网络中断", "to": "S1",
     "action": "提示网络异常并归零", "rule": "R-OTA-02"},
    {"id": "T4", "from": "S3", "event": "校验通过", "to": "S4",
     "action": "设备自动重启", "rule": "R-OTA-01"},
    {"id": "T5", "from": "S3", "event": "校验失败", "to": "S5",
     "action": "提示校验失败", "rule": "R-OTA-03"},
    {"id": "T6", "from": "S5", "event": "回滚完成", "to": "S1",
     "action": "版本号仍为旧版本", "rule": "R-OTA-03"},
    {"id": "T7", "from": "S4", "event": "重启完成", "to": "S1",
     "action": "版本号变为新版本", "rule": "R-OTA-01"},
]
INVALID = [
    {"id": "X1", "from": "S5", "event": "点击取消",
     "expect": "无响应，回滚不可中断", "rule": "R-OTA-03"},
    {"id": "X2", "from": "S2", "event": "开始升级",
     "expect": "忽略重复请求，不新建下载任务", "rule": "R-OTA-01"},
]


def model(states=None, trans=None, invalid=None, module="设备端-OTA升级", **kw):
    m = {"module": module,
         "requirement_rules": ["R-OTA-01", "R-OTA-02", "R-OTA-03"],
         "states": copy.deepcopy(STATES if states is None else states),
         "transitions": copy.deepcopy(TRANS if trans is None else trans),
         "invalid": copy.deepcopy(INVALID if invalid is None else invalid)}
    m.update(kw)
    return m


def case(i, path=None, module="设备端-OTA升级"):
    c = {"id": "TC-OTA-%03d" % i, "name": "用例 %d" % i, "module": module,
         "priority": "P1", "steps": "1.甲", "expected": "1.乙"}
    if path is not None:
        c["state_path"] = path
    return c


A_PATHS = [["T1", "T2", "T4", "T7"], ["T1", "T3", "T1", "T2", "T4", "T7"],
           ["T1", "T2"], ["T1", "T2", "T4"], ["T1", "T2", "T4", "T7"], ["T1", "T2"]]
B_PATHS = [["T1", "T2", "T4", "T7"], ["T1", "T3", "T1", "T2", "T4", "T7"],
           ["T1", "T2", "T5", "X1", "T6"], ["T5", "T6", "T1", "T2"],
           ["T7", "T1", "T2", "T4"], ["T1", "T2"]]
C_PATHS = [["T1", "T2", "T4", "T7"]]

_n = [0]


def write(obj, suffix=".json"):
    _n[0] += 1
    p = os.path.join(TMP, "f%02d%s" % (_n[0], suffix))
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    return p


def run(*argv):
    return subprocess.run([PY, SCRIPT] + list(argv), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def jout(r):
    return json.loads(r.stdout)


# ---------------- 夹具 ----------------
P_GOOD = write(model())
P_A = write({"cases": [case(i + 1, p) for i, p in enumerate(A_PATHS)]})
P_B = write({"cases": [case(i + 1, p) for i, p in enumerate(B_PATHS)]})
P_C = write({"cases": [case(i + 1, p) for i, p in enumerate(C_PATHS)]})
RULES = write({"rules": [{"id": "R-OTA-01"}, {"id": "R-OTA-02"}, {"id": "R-OTA-03"}]})

# 1) 合规模型
r_lint = run("lint", P_GOOD)
r_lint_json = run("lint", P_GOOD, "--format", "json")
r_lint_strict = run("lint", P_GOOD, "--strict")
r_lint_rules = run("lint", P_GOOD, "--requirement-rules", RULES)
r_render = run("render", P_GOOD)

# 2) 缺 action：默认告警 / strict 阻断
no_action = copy.deepcopy(TRANS)
no_action[2]["action"] = ""
P_NOACT = write(model(trans=no_action))
r_noact = run("lint", P_NOACT)
r_noact_strict = run("lint", P_NOACT, "--strict")

# 3) 初始状态 0 个 / 2 个
st_no_ini = copy.deepcopy(STATES)
st_no_ini[0]["initial"] = False
r_no_ini = run("lint", write(model(states=st_no_ini)))
st_two_ini = copy.deepcopy(STATES)
st_two_ini[2]["initial"] = True
r_two_ini = run("lint", write(model(states=st_two_ini)))

# 4) 不可达状态（S5 存在但没有任何边指向它）
tr_no_rollback = [t for t in TRANS if t["id"] not in ("T5", "T6")]
r_unreach = run("lint", write(model(trans=tr_no_rollback, invalid=[])))

# 5) 死胡同：S4 无出边且未标 terminal → 告警；标了 terminal → 消失
st_dead = copy.deepcopy(STATES)
tr_dead = [t for t in TRANS if t["id"] != "T7"]
r_dead = run("lint", write(model(states=st_dead, trans=tr_dead, invalid=[])))
st_dead[3]["terminal"] = True
r_dead_term = run("lint", write(model(states=st_dead, trans=tr_dead, invalid=[])))

# 6) 非法边与合法边同「状态+事件」
iv_conflict = copy.deepcopy(INVALID)
iv_conflict[1]["from"] = "S1"          # 与 T1（S1·开始升级）撞车
r_conflict = run("lint", write(model(invalid=iv_conflict)))

# 7) 完全没声明非法边
r_no_invalid = run("lint", write(model(invalid=[])))

# 8) 非法边缺 expect
iv_noexp = copy.deepcopy(INVALID)
iv_noexp[0]["expect"] = ""
r_noexp = run("lint", write(model(invalid=iv_noexp)))
r_noexp_strict = run("lint", write(model(invalid=iv_noexp)), "--strict")

# 9) 结构错误：引用未声明状态 / 缺迁移 id / 迁移 id 重复 / 空迁移
tr_bad_ref = copy.deepcopy(TRANS)
tr_bad_ref[5]["to"] = "S9"
P_BADREF = write(model(trans=tr_bad_ref))
r_bad_ref = run("lint", P_BADREF)
r_bad_ref_cover = run("cover", P_BADREF, P_A)
tr_no_id = copy.deepcopy(TRANS)
tr_no_id[0]["id"] = ""
r_no_id = run("lint", write(model(trans=tr_no_id)))
tr_dup = copy.deepcopy(TRANS)
tr_dup[6]["id"] = "T1"
r_dup_id = run("lint", write(model(trans=tr_dup)))
P_EMPTY = write({"module": "空模型", "states": STATES, "transitions": []})
r_empty = run("lint", P_EMPTY)
r_empty_cover = run("cover", P_EMPTY, P_A)

# 10) 编造 R-ID
tr_fake = copy.deepcopy(TRANS)
tr_fake[0]["rule"] = "R-999"
r_fake_rule = run("lint", write(model(trans=tr_fake)), "--requirement-rules", RULES)
tr_norule = copy.deepcopy(TRANS)
tr_norule[1]["rule"] = ""
r_norule = run("lint", write(model(trans=tr_norule)))

# 11) 重复边
tr_dup_edge = TRANS + [dict(TRANS[0], id="T8")]
r_dup_edge = run("lint", write(model(trans=tr_dup_edge)))

# 12) 状态引用用名称而非 id（应能解析）
tr_by_name = copy.deepcopy(TRANS)
tr_by_name[0]["from"] = "待机"
tr_by_name[0]["to"] = "下载中"
r_by_name = run("lint", write(model(trans=tr_by_name)))

# ---------------- 覆盖算术：反向验收 ----------------
c_A = run("cover", P_GOOD, P_A, "--format", "json")
c_B = run("cover", P_GOOD, P_B, "--format", "json")
c_C = run("cover", P_GOOD, P_C, "--format", "json")
d_A, d_B, d_C = jout(c_A), jout(c_B), jout(c_C)

# 门禁三档
c_A_block = run("cover", P_GOOD, P_A, "--gate", "block")
c_A_warn = run("cover", P_GOOD, P_A, "--gate", "warn")
c_B_block = run("cover", P_GOOD, P_B, "--gate", "block")
c_B_invalid_strict = run("cover", P_GOOD, P_B, "--gate", "block", "--min-invalid", "0.9")
c_C_block = run("cover", P_GOOD, P_C, "--gate", "block")

# 未归因：本模块 2 条，其中 1 条没写 state_path
P_UNATTR = write({"cases": [case(1, ["T1", "T2"]), case(2, None)]})
d_unattr = jout(run("cover", P_GOOD, P_UNATTR, "--format", "json"))

# 引用不存在的迁移 ID
P_UNKNOWN = write({"cases": [case(1, ["T1", "T99"])]})
r_unknown = run("cover", P_GOOD, P_UNKNOWN)

# 字符串写法的 state_path
P_STR = write({"cases": [case(1, "T1→T2→T5→X1→T6")]})
d_str = jout(run("cover", P_GOOD, P_STR, "--format", "json"))

# 路径断裂：T1 到 S2，直接跳 T5（from S3）
P_BREAK = write({"cases": [case(1, ["T1", "T5"])]})
d_break = jout(run("cover", P_GOOD, P_BREAK, "--format", "json"))

# 模块名对不上 → 未归因不计算（用 --module-match 才对得上）
P_OTHERMOD = write({"cases": [case(1, None, module="设备端-系统升级")]})
d_othermod = jout(run("cover", P_GOOD, P_OTHERMOD, "--format", "json"))
d_othermod2 = jout(run("cover", P_GOOD, P_OTHERMOD, "--module-match", "系统升级",
                       "--format", "json"))

# 参数错误
r_badpath = run("cover", os.path.join(TMP, "nope.json"), P_A)
r_badcase = run("cover", P_GOOD, write({"x": 1}))
r_help = run("--help")

# ---------------- 断言 ----------------
checks = {
    # lint：基准
    "合规模型 lint 通过（exit=0）": r_lint.returncode == 0,
    "基准模型阻断 0 / 告警 0": "| 阻断项 / 告警项 | 0 / 0 |" in r_lint.stdout,
    "strict 档对合规模型仍通过": r_lint_strict.returncode == 0,
    "json 输出含 pass=true": jout(r_lint_json)["pass"] is True,
    "json 统计：5 状态 / 7 迁移 / 9 迁移对": (
        jout(r_lint_json)["stats"]["states"] == 5
        and jout(r_lint_json)["stats"]["transitions"] == 7
        and jout(r_lint_json)["stats"]["pairs"] == 9),
    "绑定的 R-ID 都在需求清单内 → 通过": r_lint_rules.returncode == 0,

    # lint：动作缺失
    "迁移缺 action 默认只告警（exit=0）": r_noact.returncode == 0 and "M6" in r_noact.stdout,
    "迁移缺 action 在 strict 档阻断（exit=1）": (
        r_noact_strict.returncode == 1 and "M6" in r_noact_strict.stdout),
    "缺 action 的提示点名具体边": "`T3`" in r_noact.stdout,

    # lint：初始状态
    "没有初始状态被阻断（M3）": r_no_ini.returncode == 1 and "M3" in r_no_ini.stdout,
    "两个初始状态被阻断（M3）": r_two_ini.returncode == 1 and "M3" in r_two_ini.stdout,
    "多入口被解释成混进两条业务流": "两条业务流" in r_two_ini.stdout,

    # lint：可达性
    "不可达状态被阻断（M4）": r_unreach.returncode == 1 and "M4" in r_unreach.stdout,
    "不可达提示指出是回滚中": "回滚中" in r_unreach.stdout,
    "不可达提示说明分母虚高": "分母虚高" in r_unreach.stdout,
    "死胡同状态告警（M5）": "M5" in r_dead.stdout and r_dead.returncode == 0,
    "标 terminal 后死胡同告警消失": "M5" not in r_dead_term.stdout,

    # lint：非法边
    "非法边与合法边撞车被阻断（M7a）": (
        r_conflict.returncode == 1 and "M7a" in r_conflict.stdout),
    "撞车提示指出冲突的合法边": "`T1`" in r_conflict.stdout,
    "非法边为空时告警（M7b）": "M7b" in r_no_invalid.stdout,
    "非法边缺 expect 默认告警": r_noexp.returncode == 0 and "M7c" in r_noexp.stdout,
    "非法边缺 expect 在 strict 档阻断": r_noexp_strict.returncode == 1,

    # lint：结构
    "引用未声明状态被阻断（M2）": r_bad_ref.returncode == 1 and "M2" in r_bad_ref.stdout,
    "缺迁移 id 被阻断": r_no_id.returncode == 1 and "缺 id" in r_no_id.stdout,
    "迁移 id 重复被阻断": r_dup_id.returncode == 1 and "重复" in r_dup_id.stdout,
    "空迁移 lint 判不达标（exit=1，M1）": r_empty.returncode == 1 and "M1" in r_empty.stdout,

    # lint：需求绑定与重复
    "编造 R-ID 被阻断（M8）": r_fake_rule.returncode == 1 and "R-999" in r_fake_rule.stdout,
    "迁移未绑 R-ID 告警（M8）": "M8" in r_norule.stdout and r_norule.returncode == 0,
    "完全重复的边被告警（M9）": "M9" in r_dup_edge.stdout,
    "from/to 可写状态名称": r_by_name.returncode == 0,

    # cover：反向验收（决定性）
    "A'（无回滚路径）0-switch = 5/7": (
        d_A["legal_covered"] == 5 and d_A["legal_total"] == 7),
    "A' 1-switch = 5/9": d_A["pairs_covered"] == 5 and d_A["pairs_total"] == 9,
    "A' 点名 T5/T6 两条未覆盖边": sorted(x["id"] for x in d_A["missing_legal"]) == ["T5", "T6"],
    "B'（补齐回滚与往返）0-switch = 7/7": (
        d_B["legal_covered"] == 7 and d_B["legal_total"] == 7),
    "B' 1-switch = 9/9": d_B["pairs_covered"] == 9 and d_B["pairs_total"] == 9,
    "B' 无未覆盖边": d_B["missing_legal"] == [],
    "C（只写主流程）0-switch = 4/7": (
        d_C["legal_covered"] == 4 and d_C["legal_total"] == 7),
    "C 1-switch = 3/9": d_C["pairs_covered"] == 3 and d_C["pairs_total"] == 9,
    "B' 状态覆盖 5/5": d_B["states_covered"] == 5 and d_B["states_total"] == 5,
    "B' 非法尝试 1/2（X1 走过）": (
        d_B["invalid_covered"] == 1 and d_B["invalid_total"] == 2),
    "A' 非法尝试 0/2": d_A["invalid_covered"] == 0,
    "B' 识别出 round-trip 闭环": len(d_B["round_trips"]) >= 1,
    "A' 与 B' 的用例条数相同（只差路径）": (
        d_A["cases_total"] == 6 and d_B["cases_total"] == 6),

    # cover：门禁
    "gate=off 时 71% 也 exit 0（只出数）": c_A.returncode == 0,
    "gate=block 时 A' 不达标 exit 1": c_A_block.returncode == 1,
    "gate=block 的结论写明未达标": "不达标" in c_A_block.stdout,
    "gate=warn 时 A' 只告警 exit 0": c_A_warn.returncode == 0,
    "gate=block 时 B' 达标 exit 0": c_B_block.returncode == 0,
    "非法尝试门槛收紧后 B' 被拦（--min-invalid .9）": (
        c_B_invalid_strict.returncode == 1),
    "C 只写 1 条主流程被拦（gate=block）": c_C_block.returncode == 1,
    "报告列出未消费迁移的 R-ID": "R-OTA-03" in c_A_block.stdout,

    # cover：归因口径
    "未归因用例不计入覆盖（分母仍是 7）": (
        d_unattr["unattributed"] == ["TC-OTA-002"]
        and d_unattr["legal_covered"] == 2 and d_unattr["legal_total"] == 7),
    "未归因在本模块用例数里可见（1/2）": d_unattr["module_cases"] == 2,
    "引用不存在的迁移 ID → exit 2": r_unknown.returncode == 2,
    "exit 2 时点名坏 ID": "T99" in r_unknown.stderr,
    "字符串 state_path「T1→T2→…」可解析": (
        d_str["legal_covered"] == 4 and d_str["invalid_covered"] == 1),
    "路径断裂被识别（T1 后接 T5）": len(d_break["broken"]) == 1,
    "断裂点名两侧状态": (
        d_break["broken"][0]["a_to"] == "下载中"
        and d_break["broken"][0]["b_from"] == "安装中"),
    "模块名对不上时不硬算未归因": d_othermod["module_cases"] == 0,
    "--module-match 可按正则选中模块": d_othermod2["module_cases"] == 1,

    # 退出码与参数
    "模型文件不存在 → exit 2": r_badpath.returncode == 2,
    "用例库结构错误 → exit 2": r_badcase.returncode == 2,
    "模型不成立时 cover 拒绝出数（exit 2）": r_bad_ref_cover.returncode == 2,
    "空模型 cover 也拒绝出数（exit 2）": r_empty_cover.returncode == 2,
    "--help 可用（exit 0，能看用法）": r_help.returncode == 0 and "cover" in r_help.stdout,

    # render
    "render 输出全部迁移 ID": all("`T%d`" % i in r_render.stdout for i in range(1, 8)),
    "render 标出缺失的动作": "（缺）" in run("render", P_NOACT).stdout,
    "render 含状态数与迁移对": "合法迁移对 9" in r_render.stdout,
}

print("--- 断言 ---")
bad = 0
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
    if not v:
        bad += 1
print(f"\n{len(checks) - bad}/{len(checks)} 通过")
print("临时目录:", TMP)
sys.exit(1 if bad else 0)
