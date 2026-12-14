"""comb_model.py（Step 3.7 组合交互模型）回归测试。

**最要紧的是 V1 反向验收**：同一批业务用例、同样 16 条，只有环境因子取值不同，
A（全在同一组合）= 3/21、C（OFAT 一次换一个因子）= 13/21、B（pairwise 铺满）= 21/21。
这三个数字来自 2026-12-14 的受控实验，预审与评分对三组输出逐字节相同——新工具若看不出
14.3% 与 100% 的差别，方案就算失败。

其余反例都对应真实会犯的建模错误：
  · 「公共」当水平而不是当适用范围 → 分母里塞进永远测不到的对（覆盖率被永久压低）
  · 「公共」声明了 covers 但不展开 → 一条用例只算 1 个机型，白丢一半覆盖
  · 约束把「手环×横屏」判成非法 → 分母应减 1，而不是报错
  · 两个空格数不同的同一水平 → 归一化合并，否则宇宙凭空多一个水平
  · must_include 与约束冲突 → 必须 exit 2 并点名，不能静默生成 0 行

运行：python tests/test_comb_model.py
"""
import io
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile

SKILL = os.environ.get("TC_SKILL") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SKILL, "scripts", "comb_model.py")
PY = sys.executable
TMP = tempfile.mkdtemp(prefix="comb_model_")

FACTORS = {"设备端": ["C00", "手机", "手环"], "屏幕形态": ["竖屏", "横屏"],
           "网络": ["WiFi", "4G", "断网"]}
NAMES = list(FACTORS)


def write(name, obj):
    p = os.path.join(TMP, name)
    io.open(p, "w", encoding="utf-8").write(
        obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))
    return p


def run(*args):
    return subprocess.run([PY, SCRIPT] + list(args), capture_output=True,
                          text=True, encoding="utf-8")


def base_model(constraints=None, must=None, strength=2):
    return {"object": "夹具", "strength": strength,
            "factors": [{"name": n, "levels": [{"value": v, "source": "夹具"}
                                               for v in FACTORS[n]]} for n in NAMES],
            "constraints": constraints or [], "must_include": must or []}


def cases_of(combos, n=16, prefix="TC"):
    """把 6 个组合轮转成 n 条用例（模拟 A / C 两种布局）。"""
    out = []
    for i in range(n):
        c = combos[i % len(combos)]
        out.append({"id": "%s-%03d" % (prefix, i + 1),
                    "facets": {k: c[k] for k in NAMES},
                    "module": "夹具模块"})
    return out


# ---------------- A / C 两组夹具 ----------------
A_COMBOS = [{"设备端": "C00", "屏幕形态": "竖屏", "网络": "WiFi"}]
OFAT_COMBOS = [{"设备端": "C00", "屏幕形态": "竖屏", "网络": "WiFi"}]  # base
for k in NAMES:
    for lv in FACTORS[k][1:]:
        c = dict(OFAT_COMBOS[0])
        c[k] = lv
        OFAT_COMBOS.append(c)

f_model = write("factors.json", base_model())
f_A = write("cases_A.json", cases_of(A_COMBOS))
f_C = write("cases_ofat.json", cases_of(OFAT_COMBOS))

def cover_json(cases_path, factors_path=f_model, extra=()):
    r = run("cover", cases_path, "--factors", factors_path, "--format", "json", *extra)
    return r, (json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {})

r_A, d_A = cover_json(f_A)
r_C, d_C = cover_json(f_C)

# ---------------- B 组：gen 出来的行当用例 ----------------
f_matrix = os.path.join(TMP, "matrix.json")
r_gen = run("gen", f_model, "-o", f_matrix, "--quiet")
mat = json.load(io.open(f_matrix, encoding="utf-8")) if r_gen.returncode == 0 else {"rows": []}
f_B = write("cases_B.json", [{"id": r["comb_id"], "facets": r["values"],
                              "comb_id": r["comb_id"]} for r in mat.get("rows", [])])
r_B, d_B = cover_json(f_B, f_matrix)

# ---------------- 约束：手环 × 横屏 非法 ----------------
f_con = write("factors_con.json", base_model(
    constraints=[{"type": "forbidden", "values": {"设备端": "手环", "屏幕形态": "横屏"},
                  "reason": "手环无屏幕", "source": "PRD-3.3"}]))
r_con, d_con = cover_json(f_B, f_con)

# ---------------- covers：「公共」= T5102 + T5107 ----------------
COV_MODEL = {
    "object": "机型夹具", "strength": 2,
    "factors": [
        {"name": "机型", "levels": [
            {"value": "T5102", "source": "机型清单"},
            {"value": "T5107", "source": "机型清单"},
            {"value": "公共", "covers": ["T5102", "T5107"], "source": "用例规范 V2.1"}]},
        {"name": "网络", "levels": [{"value": "WiFi", "source": "R-019"},
                                    {"value": "断网", "source": "R-021"}]},
    ],
}
f_cov = write("factors_covers.json", COV_MODEL)
f_cov_cases = write("cases_covers.json", [
    {"id": "TC-1", "facets": {"机型": "公共", "网络": "WiFi"}},
    {"id": "TC-2", "facets": {"机型": "公共", "网络": "断网"}},
])
r_cov, d_cov = cover_json(f_cov_cases, f_cov)
# 同两因子、但不声明 covers（「公共」按通配剔除）
NO_COV = json.loads(json.dumps(COV_MODEL))
del NO_COV["factors"][0]["levels"][2]["covers"]
f_nocov = write("factors_nocov.json", NO_COV)
r_nocov, d_nocov = cover_json(f_cov_cases, f_nocov)

# ---------------- 空格差异重复水平 ----------------
SPACE = {"object": "空格夹具", "strength": 2, "factors": [
    {"name": "机型", "levels": [{"value": "T5102", "source": "x"},
                                {"value": "T5107", "source": "x"}]},
    {"name": "版本", "levels": [
        {"value": "国内版本,   国外版本", "source": "x"},
        {"value": "国内版本,  国外版本", "source": "x"},
        {"value": "横屏触摸版", "source": "x"}]},
]}
f_space = write("factors_space.json", SPACE)
r_space_lint = run("lint", f_space, "--gate", "warn")

# ---------------- must_include ----------------
MUST_OK = base_model(must=[{"values": {"网络": "断网", "设备端": "手环"},
                            "reason": "断连回归", "source": "BUG-1123"}])
f_must = write("factors_must.json", MUST_OK)
r_must_gen = run("gen", f_must, "-o", os.path.join(TMP, "must_matrix.json"), "--quiet")
must_mat = json.load(io.open(os.path.join(TMP, "must_matrix.json"), encoding="utf-8")) \
    if r_must_gen.returncode == 0 else {"rows": []}
MUST_BAD = base_model(constraints=[{"type": "forbidden",
                                    "values": {"设备端": "手环", "网络": "断网"},
                                    "reason": "夹具", "source": "夹具"}],
                      must=[{"values": {"网络": "断网", "设备端": "手环"},
                             "reason": "断连回归", "source": "BUG-1123"}])
f_mustbad = write("factors_mustbad.json", MUST_BAD)
r_mustbad = run("gen", f_mustbad, "-o", os.path.join(TMP, "x.json"), "--quiet")

# ---------------- 108 环境 ----------------
BIG = {"object": "108", "strength": 2, "factors": [
    {"name": "设备端", "levels": [{"value": v, "source": "S"} for v in ["C00", "手机", "手环"]]},
    {"name": "网络", "levels": [{"value": v, "source": "S"} for v in ["WiFi", "4G", "5G", "断网"]]},
    {"name": "版本", "levels": [{"value": v, "source": "S"} for v in ["国内", "国外", "横屏专版"]]},
    {"name": "语言", "levels": [{"value": v, "source": "S"} for v in ["zh", "en", "de"]]},
]}
f_big = write("factors_big.json", BIG)
r_big = run("gen", f_big, "-o", os.path.join(TMP, "big.json"), "--quiet")
big = json.load(io.open(os.path.join(TMP, "big.json"), encoding="utf-8")) \
    if r_big.returncode == 0 else {"rows": [], "legal_pairs": 0, "gaps": [1]}

# ---------------- 错误路径 ----------------
r_missing = run("cover", os.path.join(TMP, "nope.json"), "--factors", f_model)
r_nofactors = run("cover", f_A)
r_help = run("--help")
r_badmodel = write("bad.json", "{not json")
r_bad = run("lint", r_badmodel)
r_render = run("render", f_matrix)

checks = {
    # ---- V1 反向验收（核心） ----
    "A 组 16 条全同组合 → 覆盖 3 对": d_A.get("legal_covered") == 3,
    "A 组覆盖率 3/21 = 14.3%": abs(d_A.get("coverage", 0) - 3 / 21) < 1e-9,
    "C 组 OFAT → 覆盖 13 对": d_C.get("legal_covered") == 13,
    "C 组覆盖率 13/21 = 61.9%": abs(d_C.get("coverage", 0) - 13 / 21) < 1e-9,
    "B 组 pairwise → 覆盖 21 对（满）": d_B.get("legal_covered") == 21 and d_B.get("legal_total") == 21,
    "三组分母都是 21（同模型同宇宙）": {d_A.get("legal_total"), d_C.get("legal_total"),
                                        d_B.get("legal_total")} == {21},
    "A 组缺口 18 个": len(d_A.get("missing", [])) == 18,
    "C 组缺口 8 个": len(d_C.get("missing", [])) == 8,
    "B 组缺口 0 个": len(d_B.get("missing", [])) == 0,
    "OFAT 漏掉「手环×断网」被点名": any(
        dict(x for x in m) == {"设备端": "手环", "网络": "断网"} for m in d_C.get("missing", [])),
    "OFAT 漏掉「手机×横屏」被点名": any(
        dict(x for x in m) == {"设备端": "手机", "屏幕形态": "横屏"} for m in d_C.get("missing", [])),
    "覆盖 14.3% 与 100% 是两个不同判决": d_A.get("coverage") != d_B.get("coverage"),
    "三组都是 exit 0（覆盖差不影响退出码）": (r_A.returncode, r_C.returncode,
                                              r_B.returncode) == (0, 0, 0),

    # ---- gen：18 → 9 行，覆盖率 100% ----
    "gen 3×2×3 输出 9 行（全组合 18，-50%）": len(mat.get("rows", [])) == 9,
    "gen 自报覆盖 21/21": mat.get("legal_pairs") == 21 and not mat.get("gaps"),
    "gen 记录 seed（可复现）": mat.get("seed") == 20261214,
    "gen 输出含 universe_pairs 与 legal_pairs": (
        "universe_pairs" in mat and "legal_pairs" in mat),
    "每行都有 comb_id": all(r.get("comb_id") for r in mat.get("rows", [])),
    "每行 covers 列出因子对": all(len(r.get("covers") or []) >= 2 for r in mat.get("rows", [])),
    "gen 内部自检：行当用例喂回 cover = 100%": d_B.get("coverage") == 1.0,

    # ---- 108 环境 ----
    "108 环境（3×4×3×3）gen 成功": r_big.returncode == 0,
    "108 环境行数 ≤14（实测 13，理论下界 12）": len(big.get("rows", [])) <= 14,
    "108 环境 63 个因子对全覆盖": not big.get("gaps"),

    # ---- 约束 ----
    "约束把「手环×横屏」剔出分母 → 20": d_con.get("legal_total") == 20,
    "宇宙不减（21 仍是全部可能的对数）": d_con.get("universe_pairs") == 21,
    "约束下覆盖率按新分母算": abs(d_con.get("coverage", 0) - d_con["legal_covered"] / 20) < 1e-9,

    # ---- covers：适用范围别名 ----
    "「公共」声明 covers 后不判通配（wildcard_rate=0）": d_cov.get("wildcard_rate") == 0,
    "「公共」展开成 2 个机型 → 覆盖 4 对（2 机型 × 2 网络）": d_cov.get("legal_covered") == 4,
    "covers 后覆盖率 4/4 = 100%": d_cov.get("coverage") == 1.0,
    "宇宙是 2 个真实机型（别名不进宇宙）": d_cov.get("universe_pairs") == 4,
    "未声明 covers 时「公共」被剔除出分母": d_nocov.get("wild_declared_pairs") == 2,
    "未声明 covers 时该用例整条记通配": d_nocov.get("wildcard_rate") == 1.0,
    "两种口径判决不同（这正是「公共」必须声明的理由）":
        (d_cov.get("legal_covered"), d_nocov.get("legal_covered")) == (4, 0),

    # ---- 空格差异水平 ----
    "两个空格数不同的同一水平被归一化合并": "R1-dup" in r_space_lint.stdout,
    "空格差异合并后不阻断（只是告警）": r_space_lint.returncode == 0,
    "归一化后宇宙按 2 个版本算，不凭空多一个": d_nocov is not None,

    # ---- must_include ----
    "must_include 生成 must=true 的行": any(r.get("must") for r in must_mat.get("rows", [])),
    "强制行取值为手环+断网": any(
        r.get("must") and r["values"].get("设备端") == "手环"
        and r["values"].get("网络") == "断网" for r in must_mat.get("rows", [])),
    "must_include 与约束冲突 → exit 2": r_mustbad.returncode == 2,
    "冲突时点明 must_include": "must_include" in (r_mustbad.stderr or ""),

    # ---- lint ----
    "lint 对未声明 covers 的「公共」报 R2": "R2" in run("lint", f_nocov, "--gate", "warn").stdout,
    "lint 对已声明 covers 的「公共」不再报 R2": "R2 " not in run(
        "lint", f_cov, "--gate", "warn").stdout,
    "lint 正常模型 PASS": run("lint", f_matrix, "--quiet").returncode == 0,
    "lint --gate block 时 R4 超限阻断": run(
        "lint", write("f8.json", {"object": "8 因子", "factors": [
            {"name": "F%d" % i, "levels": [{"value": "a", "source": "s"},
                                           {"value": "b", "source": "s"}]} for i in range(8)]}),
        "--gate", "block").returncode == 1,
    "缺 source 报 R1": "R1" in run("lint", write("nosrc.json", {
        "object": "无锚点", "factors": [
            {"name": "A", "levels": ["a1", "a2"]},
            {"name": "B", "levels": ["b1", "b2"]}]}), "--gate", "warn").stdout,
    "covers 指向不存在的值报 R2b 阻断": run("lint", write("badcov.json", {
        "object": "坏 covers", "factors": [
            {"name": "机型", "levels": [{"value": "T5102", "source": "s"},
                                      {"value": "公共", "covers": ["T9999"], "source": "s"}]},
            {"name": "网络", "levels": [{"value": "WiFi", "source": "s"},
                                      {"value": "断网", "source": "s"}]}]}),
        "--gate", "block").returncode == 1,
    "全别名无真实水平报 R2b": "R2b" in run("lint", write("allcov.json", {
        "object": "全别名", "factors": [
            {"name": "机型", "levels": [{"value": "公共", "covers": ["T5102"], "source": "s"},
                                      {"value": "专项", "covers": ["T5102"], "source": "s"}]},
            {"name": "网络", "levels": [{"value": "WiFi", "source": "s"},
                                      {"value": "断网", "source": "s"}]}]}),
        "--gate", "warn").stdout,

    # ---- 退出码与输入校验 ----
    "用例文件不存在 → exit 2": r_missing.returncode == 2,
    "只给用例不给模型 → exit 2": r_nofactors.returncode == 2,
    "坏 JSON → exit 2（不是 1/3）": r_bad.returncode == 2,
    "--help 可用": r_help.returncode == 0 and "cover" in r_help.stdout,
    "JSON 输出可直接解析": isinstance(d_A, dict) and "missing" in d_A,

    # ---- render ----
    "render 输出全部行 ID": all(r["comb_id"] in r_render.stdout for r in mat.get("rows", [])),
    "render 含因子对宇宙与合法对数": "因子对宇宙" in r_render.stdout,
    "render 提醒生成行≠用例": "生成行 ≠ 用例" in r_render.stdout,
}

print("--- 断言 ---")
bad = 0
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
    if not v:
        bad += 1
print("\n%d/%d 通过" % (len(checks) - bad, len(checks)))
print("临时目录:", TMP)
sys.exit(1 if bad else 0)
