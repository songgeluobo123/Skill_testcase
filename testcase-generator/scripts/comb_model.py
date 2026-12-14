#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""comb_model.py — 组合交互模型（Step 3.7 中间产物）的 gen / cover / lint / render

为什么需要它
------------
技能里六种黑盒设计方法，五种已经有中间产物或机械判据：
  等价类/边界值/场景 → Step 3.5 矩阵（一行一项，lint 卡列数）
  状态迁移           → Step 3.6 状态模型（state_model.py，0-switch / 1-switch）
  判定表             → Step 1.5 规则契约（rule_contract.py，可测/待补/不可测）
  正交/组合          → **只有 120 字散文**（test_methods.md 方法 6），无表、无工具、无判据

后果不是"做得不够好"，是"闸门看不见"。受控实验（2026-12-14，三组夹具内容逐字相同）：
  A 组全在同一组合          覆盖因子对  3/21 = 14.3%
  C 组 OFAT（一次换一个因子）覆盖因子对 13/21 = 61.9%
  B 组 pairwise 铺满        覆盖因子对 21/21 = 100.0%
三组喂给 prescreen，**都是 exit 0，输出逐字节相同**；喂给 score_testcases，
**都是 16/16 条 100 分**。也就是说"14.3% 覆盖"与"100% 覆盖"在现有七道闸门上同分。

更值得注意的反向事实：贪心 pairwise 只要 9 行就能覆盖 21 个因子对（18 → 9，-50%）。
所以「16 条只覆盖 14.3%」在"每需求 ≥2 条"的条数口径下，比「9 条覆盖 100%」更"健康"。
本脚本把这件事变成算术。

四个子命令
----------
  gen     factors.json → comb_matrix.json（约束下的贪心 pairwise，默认 strength=2）
  cover   用例库 vs 模型 → 四态（covered / missing / wildcard / illegal）+ 缺口清单
  lint    查模型自身 R1–R6（水平无锚点 / 通配水平 / 约束不可判定 / 因子爆炸 / 孤儿行 / 强制行）
  render  渲染 Markdown，供检查点⓪ 人审

四态口径（沿用 rule_contract 的三态用词，不新造词）
--------------------------------------------------
  covered   该因子对被至少 1 条用例的 `facets` 显式覆盖       → 进分子/分母
  missing   合法因子对无任何用例覆盖                          → 缺口清单，进评审
  wildcard  用例没给 facets，或某因子取值是通配词（公共/通用）→ **单列比例，不进分子也不进分母**
  illegal   被约束排除的组合                                  → 不进分母（但用例若命中，单独告警）

覆盖率唯一口径：
  factor_pair_coverage = covered / (universe - illegal)
  wildcard_rate        = 无 facets 或通配取值的用例数 / 总用例数     # 单列，绝不折算

为什么 wildcard 只能单列：本库 1705 条里 89.8% 的设备型号写「公共」。把它折算成"已覆盖"
→ 覆盖率一夜变 90%；折算成"未覆盖" → 存量库一进门全红。两种折算都会让人不再信这个数。
（同 11-23 断言谱的教训：判不出来的就单列，别塞进分母。）

输入：factors.json（人写，一次；每个水平必须带 source 锚点）
------------------------------------------------------------
  {
    "object": "AI魔镜跑步机 T5102 · 语音播报",
    "factors": [
      {"name": "设备端", "levels": [{"value":"C00","source":"设备清单-2026Q4 §1"},
                                   {"value":"手环","source":"设备清单-2026Q4 §3"}]},
      {"name": "网络", "levels": [{"value":"WiFi","source":"R-019"},
                                 {"value":"断网","source":"R-021"}]}
    ],
    "constraints": [{"type":"forbidden",
                     "values": {"设备端":"手环","屏幕形态":"横屏"},
                     "reason":"手环无屏幕", "source":"PRD-3.3 注 2"}],
    "strength": 2,
    "must_include": [{"values":{"网络":"断网"},"reason":"断连回归","source":"BUG-1123"}]
  }

用例侧只加一个可选字段（不破坏任何既有格式）：
  {"id":"TC-006", "facets": {"设备端":"手环","网络":"断网"}, "comb_id":"CMB-01"}

退出码：0 通过（可带告警）｜1 不达标｜2 输入/参数错误｜3 脚本崩溃
"""
import argparse
import io
import itertools
import json
import random
import re
import sys

# 通配词：出现就说明"这个水平没定义清楚"，覆盖率算不了。
# 「公共」是本库第一大来源（89.8%）——它不是水平，是"没想清楚"的代名词。
WILDCARD_WORDS = {
    "公共", "通用", "其他", "其它", "全部", "全部适用", "全端", "全平台",
    "未指定", "待定", "等", "若干", "all", "any", "na", "n/a", "none", "-", "—", "/",
}

# 因子数上限：超过 7 个，一张表的覆盖矩阵人已经读不动了（PICT 同样建议拆子模型）
MAX_FACTORS = 7
MIN_FACTORS = 2

# 产物 JSON 的**格式版本**，不是技能版本：`dump_model()` 写进模型文件供下游判别结构。
# 字段结构不变就不要跟着 CHANGELOG 往上改（1.15.1–1.15.4 都是脚本/文档变更，格式未变）。
VERSION = "1.15.0"


class Unusable(Exception):
    """模型/输入结构不成立，算术做不下去。"""


def ss(v):
    return "" if v is None else str(v).strip()


def norm(v):
    """归一化：去首尾空白 + 连续空白压成一个。

    真实事故：某库的「国内版本,   国外版本」（3 空格）与「国内版本,  国外版本」（2 空格）
    被当成两个水平，凭空给因子对宇宙加了一个水平。自由文本因子列本质不可靠，
    所以比较一律走归一化，原始写法保留用于展示。
    """
    return re.sub(r"\s+", " ", ss(v)).strip()


def ratio(a, b):
    return (float(a) / b) if b else 0.0


def is_wildcard_value(v):
    n = norm(v)
    return n == "" or n.lower() in WILDCARD_WORDS or n in WILDCARD_WORDS


# ---------------------------------------------------------------- 模型

class Model(object):
    """factors / comb_matrix 的统一解析器。

    解析宽松、判定严格：结构问题攒进 self.errors，不中途抛——否则模型里有两个笔误时，
    人只看得到第一个，改完再跑又看到第二个，一轮一轮挤牙膏。
    """

    def __init__(self, raw, what="组合模型"):
        if not isinstance(raw, dict):
            raise Unusable("%s顶层必须是 JSON 对象" % what)
        self.errors = []          # [(code, msg)]
        self.warnings = []        # [(code, msg)]
        self.object = ss(raw.get("object") or raw.get("model"))
        self.strength = int(raw.get("strength") or 2)
        self.seed = raw.get("seed")
        self.version = ss(raw.get("version")) or VERSION
        self.names = []           # 因子名（保持声明顺序，顺序影响行表可读性）
        self.levels = {}          # name -> [原始值, ...]（已按归一化去重）
        self.level_source = {}    # (name, 归一化值) -> source
        self.level_covers = {}    # (name, 别名) -> [真实水平, ...]（适用范围展开）
        self.wild_factors = set() # 显式声明 wildcard:true 的因子
        self.forbidden = []       # [{"values": {name: 归一化值}, "reason":..., "source":...}]
        self.must_include = []    # [{"values": {name: 归一化值}, "reason":..., "source":...}]
        self.rows = []
        self.gaps = []
        self._parse(raw)

    # -- 解析 --
    def _parse(self, raw):
        facs = raw.get("factors")
        if not isinstance(facs, list) or not facs:
            self.errors.append(("E1", "缺 `factors`（数组，至少 %d 个因子）" % MIN_FACTORS))
        seen_seen = set()
        for i, f in enumerate(facs or []):
            if not isinstance(f, dict):
                self.errors.append(("E2", "factors[%d] 不是对象" % i))
                continue
            name = norm(f.get("name"))
            if not name:
                self.errors.append(("E2", "factors[%d] 缺 name" % i))
                continue
            if name in seen_seen:
                self.errors.append(("E2b", "因子名重复：%s" % name))
                continue
            seen_seen.add(name)
            lv = f.get("levels")
            if not isinstance(lv, list) or not lv:
                self.errors.append(("E3", "因子「%s」缺 levels" % name))
                continue
            vals, by_norm = [], {}
            for j, l in enumerate(lv):
                cov = None
                if isinstance(l, dict):
                    v, src = l.get("value"), ss(l.get("source") or l.get("rule") or l.get("ref"))
                    cov = l.get("covers") or l.get("applies_to")
                else:                                  # 允许写成纯字符串，但 lint 会报缺锚点
                    v, src = l, ""
                nv = norm(v)
                if not nv:
                    self.errors.append(("E3", "因子「%s」levels[%d] 取值空" % (name, j)))
                    continue
                if nv in by_norm:
                    # 归一化后重复：只在空白/写法上有差异，按同一水平处理并留痕
                    self.warnings.append(
                        ("R1-dup", "因子「%s」的「%s」与「%s」归一化后相同（疑似空白差异）"
                         % (name, by_norm[nv], ss(v))))
                    continue
                by_norm[nv] = ss(v)
                vals.append(nv)
                if src:
                    self.level_source[(name, nv)] = src
                if isinstance(cov, (list, tuple)) and cov:
                    tg = [norm(x) for x in cov if norm(x)]
                    if tg:
                        self.level_covers[(name, nv)] = tg
            if len(vals) < 2:
                self.errors.append(("E3b", "因子「%s」有效水平不足 2 个" % name))
            self.names.append(name)
            self.levels[name] = vals
            if f.get("wildcard") is True:
                self.wild_factors.add(name)

        for key, bucket, code in (("constraints", self.forbidden, "E4"),
                                  ("must_include", self.must_include, "E5")):
            for i, c in enumerate(raw.get(key) or []):
                if not isinstance(c, dict):
                    self.errors.append((code, "%s[%d] 不是对象" % (key, i)))
                    continue
                vals = c.get("values")
                if not isinstance(vals, dict) or not vals:
                    self.errors.append((code, "%s[%d] 缺 values" % (key, i)))
                    continue
                nv = {}
                for k, v in vals.items():
                    nk = norm(k)
                    if nk not in self.levels:
                        self.errors.append((code, "%s[%d] 引用了未声明的因子「%s」" % (key, i, k)))
                        continue
                    nvv = norm(v)
                    if nvv not in self.levels[nk]:
                        self.errors.append(
                            (code, "%s[%d] 因子「%s」无此水平「%s」" % (key, i, nk, v)))
                        continue
                    nv[nk] = nvv
                if nv:
                    bucket.append({"values": nv,
                                   "reason": ss(c.get("reason")),
                                   "source": ss(c.get("source") or c.get("rule")),
                                   "type": ss(c.get("type")) or "forbidden"})

        for i, r in enumerate(raw.get("rows") or []):
            if not isinstance(r, dict):
                continue
            vals = {}
            for k, v in (r.get("values") or {}).items():
                vals[norm(k)] = norm(v)
            if len(vals) >= 2:
                self.rows.append({"comb_id": ss(r.get("comb_id")) or ("CMB-%02d" % (i + 1)),
                                  "values": vals,
                                  "must": bool(r.get("must")),
                                  "case_refs": [ss(x) for x in (r.get("case_refs") or []) if ss(x)]})
        self.gaps = raw.get("gaps") or []

    # -- 真实水平与展开 --
    def real_levels(self, name):
        """能直接拿去组合的水平 = 声明值里**不是别名**的那些。

        「公共（= T5102 + T5107）」是适用范围声明，不是一个可测水平；
        把它当水平会让宇宙凭空多出一批永远测不到的东西。
        """
        return [v for v in self.levels[name] if (name, v) not in self.level_covers]

    def expand(self, name, value):
        """别名 → 真实水平列表；非别名原样返回。"""
        return self.level_covers.get((name, value)) or [value]

    # -- 组合空间 --
    def all_combos(self):
        keys = list(self.names)
        return [dict(zip(keys, v))
                for v in itertools.product(*[self.real_levels(k) for k in keys])]

    def hit_forbidden(self, values):
        """values 是部分赋值：约束里声明的每个因子都匹配上了，就算命中。"""
        for c in self.forbidden:
            if all(values.get(k) == v for k, v in c["values"].items()):
                return c
        return None

    def legal_combos(self, drop_wild=False):
        out = [c for c in self.all_combos() if not self.hit_forbidden(c)]
        if drop_wild:
            out = [c for c in out
                   if not any(k in self.wild_factors or is_wildcard_value(v)
                              for k, v in c.items())]
        return out

    def _tups(self, values, strength):
        """生成因子对，键序**一律按模型声明顺序**，与调用方 dict 的书写顺序无关。

        不能写成 `[k for k in values]`：用例 facets 的键序由 JSON 书写顺序决定，
        模型侧由 factors 顺序决定，两边不一致时同一对永远匹配不上，覆盖率会静默掉档
        （实测同一批 1705 条：键序不同 47.2% / 一致 75.0%，且不报任何错）。
        """
        present = [k for k in self.names if k in values]
        out = set()
        for combo in itertools.combinations(present, strength):
            out.add(tuple((k, values[k]) for k in combo))
        return out

    def wild_pairs(self, strength=None):
        """含通配取值的因子对：**必须从分母剔除**，否则永远算不出来。

        真实库实测：1705 条里 1531 条设备型号写「公共」。若「公共」仍算一个水平，
        分母里就有 5 个以「公共」为值的因子对——用例侧永远归因不到，覆盖率被永久压低，
        而这 5 对本来就不是"该测没测"，是"水平没定义"。所以按方案口径：
            coverage = covered / (universe - illegal - wildcard_declared)
        显式声明 `wildcard: true` 的因子，其全部取值都算通配。
        """
        st = strength or self.strength
        out = set()
        for t in self.tuples(strength=st, legal=False):
            for k, v in t:
                if k in self.wild_factors or is_wildcard_value(v):
                    out.add(t)
                    break
        return out

    def tuples(self, strength=None, legal=True, drop_wild=False):
        st = strength or self.strength
        if legal:
            src = self.legal_combos(drop_wild=drop_wild)
        else:
            src = self.all_combos()
        out = set()
        for c in src:
            out |= self._tups(c, st)
        return out


def fmt_tup(t):
    return " × ".join("%s=%s" % (k, v) for k, v in t)


# ---------------------------------------------------------------- gen

def greedy_rows(m, seed=None):
    """约束下的贪心 pairwise。

    为什么不是全排列：3×2×3 全组合 18 行，两两只覆盖 21 对；贪心 9 行就够。
    为什么不是正交表：混合水平（3×4×3×3）没有现成标准表，硬套 L9 只能覆盖同水平子集。
    """
    legal = m.legal_combos(drop_wild=True)
    if not legal:
        raise Unusable("约束/通配剔除后没有可生成的组合，模型无解")
    target = m.tuples(legal=True, drop_wild=True)
    rng = random.Random(m.seed if m.seed is not None else seed)
    rng.shuffle(legal)                       # seed 固定 → 结果可复现（评审要对得上）

    rows, covered, used = [], set(), set()

    def key_of(c):
        return tuple((k, c[k]) for k in m.names)

    # 强制行先放：它们代表"必须验的交互"（BUG 回归、支付/丢数据高危）
    for mu in m.must_include:
        cand = [c for c in legal if all(c.get(k) == v for k, v in mu["values"].items())]
        if not cand:
            raise Unusable("must_include 的取值组合与约束冲突，无合法行：%s"
                           % fmt_tup(sorted(mu["values"].items())))
        pick = max(cand, key=lambda c: len(m._tups(c, m.strength) & target))
        if key_of(pick) in used:
            continue
        rows.append({"values": pick, "must": True})
        covered |= m._tups(pick, m.strength)
        used.add(key_of(pick))

    while True:
        best, best_gain = None, 0
        for c in legal:
            if key_of(c) in used:
                continue
            gain = len(m._tups(c, m.strength) & (target - covered))
            if gain > best_gain:
                best, best_gain = c, gain
        if best is None:
            break
        rows.append({"values": best, "must": False})
        covered |= m._tups(best, m.strength)
        used.add(key_of(best))

    missing = sorted(target - covered)
    out = []
    for i, r in enumerate(rows):
        out.append({
            "comb_id": "CMB-%02d" % (i + 1),
            "values": r["values"],
            "covers": [list(t) for t in sorted(m._tups(r["values"], m.strength))],
            "must": r["must"],
            "case_refs": [],
        })
    return out, missing, target


def dump_model(m, rows, missing, target):
    return {
        "object": m.object,
        "version": VERSION,
        "strength": m.strength,
        "seed": m.seed,
        "factor_names": list(m.names),
        "universe_pairs": len(m.tuples(legal=False)),
        "legal_pairs": len(target),
        "constraints": [{"values": c["values"], "reason": c["reason"], "source": c["source"]}
                        for c in m.forbidden],
        "must_include": [{"values": c["values"], "reason": c["reason"], "source": c["source"]}
                         for c in m.must_include],
        "factors": [{"name": n,
                     "wildcard": n in m.wild_factors,
                     "levels": [{"value": v, "source": m.level_source.get((n, v), "")}
                                for v in m.levels[n]]} for n in m.names],
        "rows": rows,
        "gaps": [{"pair": list(t)} for t in missing],
    }


# ---------------------------------------------------------------- lint

def lint_model(m, cases=None, gate="warn"):
    """R1–R6。block 级 = 模型不可用；warn 级 = 能用但会误导。"""
    issues = []       # [(level, code, msg)]

    # R4 因子数（先查，后面几条都依赖 names 有内容）
    n = len(m.names)
    if n < MIN_FACTORS:
        issues.append(("block", "R4", "因子数 %d < %d：组合测试至少两个因子才有意义"
                       % (n, MIN_FACTORS)))
    if n > MAX_FACTORS:
        issues.append(("block", "R4", "因子数 %d > %d：拆成子模型（如 设备侧/网络侧/账号侧）"
                       % (n, MAX_FACTORS)))

    # R1 水平锚点 + 重复水平
    for name in m.names:
        for v in m.levels[name]:
            if not m.level_source.get((name, v)):
                issues.append(("warn", "R1", "因子「%s」水平「%s」无 source 锚点（这个水平凭什么存在？）"
                               % (name, v)))
    for code, msg in m.warnings:
        if code == "R1-dup":
            issues.append(("warn", "R1-dup", msg))

    # R2 通配水平；R2b 适用范围别名的合法性
    for name in m.names:
        if name in m.wild_factors:
            continue
        for v in m.levels[name]:
            if not is_wildcard_value(v):
                continue
            cov = m.level_covers.get((name, v))
            if cov is None:
                issues.append(("warn", "R2",
                               "因子「%s」的水平「%s」是通配词，且未声明 covers："
                               "要么定义清楚，要么写 \"covers\": [真实水平...]（如「公共」→ "
                               "[\"T5102\",\"T5107\"]）；都没有才按通配剔除分母"
                               % (name, v)))
                continue
            bad = [x for x in cov if x not in m.levels[name]]
            if bad:
                issues.append(("block", "R2b",
                               "因子「%s」的水平「%s」covers 了未声明的值：%s"
                               % (name, v, "、".join(bad))))
            elif len(cov) < 2:
                issues.append(("warn", "R2b",
                               "因子「%s」的水平「%s」covers 只展开 1 个值（%s），"
                               "等于没展开，直接写该值即可" % (name, v, cov[0])))
    for name in m.names:
        if not m.real_levels(name):
            issues.append(("block", "R2b",
                           "因子「%s」的全部水平都是别名（covers），没有真实水平可组合"
                           % name))

    # R3 约束可判定
    for c in m.forbidden:
        if not c["reason"]:
            issues.append(("block", "R3", "约束缺 reason：%s —— 写不出理由的约束往往会掩盖真风险"
                           % fmt_tup(sorted(c["values"].items()))))
        if not c["source"]:
            issues.append(("warn", "R3", "约束缺 source：%s" % fmt_tup(sorted(c["values"].items()))))
        if c["type"] not in ("forbidden", "非法", "exclude"):
            issues.append(("warn", "R3", "约束 type「%s」不认识，按 forbidden 处理" % c["type"]))
    for mu in m.must_include:
        if not mu["reason"]:
            issues.append(("warn", "R3", "must_include 缺 reason：%s"
                           % fmt_tup(sorted(mu["values"].items()))))

    # R5 孤儿行：有组合、没用例
    if cases is not None:
        refs = set()
        for c in cases:
            for k in ("comb_id", "comb_ids"):
                v = c.get(k)
                if isinstance(v, list):
                    refs |= {ss(x) for x in v}
                elif ss(v):
                    refs.add(ss(v))
        for r in m.rows:
            if r["comb_id"] and r["comb_id"] not in refs:
                issues.append(("warn", "R5", "行 %s 无任何用例引用（孤儿行，生成 ≠ 用例）"
                               % r["comb_id"]))
    else:
        for r in m.rows:
            if not r["case_refs"]:
                issues.append(("warn", "R5", "行 %s 的 case_refs 为空（未给 --cases，无法核对用例侧）"
                               % r["comb_id"]))

    # R6 强制行
    if m.rows and m.must_include:
        musts = [r for r in m.rows if r["must"]]
        if len(musts) < len(m.must_include):
            issues.append(("block", "R6", "must_include 声明 %d 条，矩阵里只有 %d 条强制行"
                           % (len(m.must_include), len(musts))))

    blocks = [i for i in issues if i[0] == "block"]
    return issues, {"factors": n, "levels": sum(len(m.real_levels(x)) for x in m.names),
                    "rows": len(m.rows), "block": len(blocks),
                    "warn": len(issues) - len(blocks)}


def render_lint(issues, stats, gate):
    L = ["# 组合模型体检（Step 3.7 · lint）", ""]
    L.append("- 因子 %d 个 / 水平 %d 个 / 生成行 %d 行"
             % (stats["factors"], stats["levels"], stats["rows"]))
    L.append("- 阻断 %d / 告警 %d（gate=%s）" % (stats["block"], stats["warn"], gate))
    L.append("")
    if not issues:
        L.append("无问题。")
        return "\n".join(L)
    for lv in ("block", "warn"):
        sel = [i for i in issues if i[0] == lv]
        if not sel:
            continue
        L.append("## %s（%d）" % ("阻断" if lv == "block" else "告警", len(sel)))
        L.append("")
        for _, code, msg in sel:
            L.append("- `%s` %s" % (code, msg))
        L.append("")
    if any(c == "R2" for _, c, _ in issues):
        L += ["", "> 通配水平一旦进分母，覆盖率会虚高。要么定义清楚，要么把该因子声明 "
                  "`wildcard: true`，让它单列。"]
    return "\n".join(L)


# ---------------------------------------------------------------- cover

def facet_dims(m, facets):
    """facets → (dims, wild, unmapped)。**单一口径，cover 与 prescreen 共用。**

    为什么必须抽出来：prescreen 第 12 项要判"声称正交分析法，到底有没有组合标注"，
    如果它在自己那边重写一遍归一化/别名展开规则，两处迟早对同一条用例给出不同答案
    （规则契约就踩过：阈值口径写两遍，一边判 94 一边判 102）。所以判据只留这一处。

    dims      [(因子名, 展开后的真实水平列表)]
    wild      出现通配取值 / 取值不在模型水平内 → 归因不了，不能算覆盖
    unmapped  facets 里的因子名不在模型里（模型与用例不同源，换模型了没改用例）
    """
    dims, wild, unmapped = [], False, 0
    if not isinstance(facets, dict):
        return dims, True, 0
    for k, v in facets.items():
        nk = norm(k)
        if nk not in m.levels:
            unmapped += 1                      # 模型没声明的因子，不算覆盖也不报错（lint 会提示）
            continue
        nv = norm(v)
        declared = (nk, nv) in m.level_covers
        if nk in m.wild_factors or (is_wildcard_value(nv) and not declared):
            wild = True
            continue
        if nv not in m.levels[nk]:
            wild = True                        # 取值不在模型里：无法归因，按通配处理
            continue
        targets = [x for x in m.expand(nk, nv) if x in m.levels[nk]]
        if not targets:
            wild = True
            continue
        dims.append((nk, targets))
    return dims, wild, unmapped


def case_state(m, c):
    """单条用例 vs 组合模型 → (state, detail)。供 prescreen 第 12 项 opt-in 复用。

      covered    有 facets 且落在合法组合内 —— 组合标注有落地证据
      no_facets  声称组合方法却没写 facets  —— 无法核验（这是"虚标"的典型形态）
      wildcard   有 facets 但取值通配/模型外 —— 无法归因，不算覆盖也**不判死**
      illegal    展开后命中 constraints.forbidden —— 用例在测一个声明为"不存在"的组合
      unmapped   facets 的因子名全不在模型里 —— 模型与用例不同源

    与 analyze 的关系：analyze 算总量，本函数只回答"这一条算不算有组合标注"。
    两者共用 facet_dims，不会出现"总表说覆盖 0%、逐条说标注齐全"的自相矛盾。
    """
    facets = c.get("facets")
    if not isinstance(facets, dict) or not facets:
        return "no_facets", "无 facets（没标在哪个因子组合上）"
    dims, wild, unmapped = facet_dims(m, facets)
    if not dims:
        if unmapped and not wild:
            return "unmapped", "facets 的因子名全不在模型里（%d 个）" % unmapped
        return "wildcard", "取值为通配词或不在模型水平内，无法归因"
    combos = [{}]
    for nk, tg in dims:
        combos = [dict(d, **{nk: one}) for d in combos for one in tg]
    for vals in combos:
        hit = m.hit_forbidden(vals)
        if hit:
            return "illegal", "命中禁止组合 %s（%s）" % (
                "、".join("%s=%s" % (k, v) for k, v in vals.items()), hit["reason"])
    if wild:
        return "wildcard", "部分因子取值无法归因"
    return "covered", "、".join("%s=%s" % (k, v) for k, v in combos[0].items())


def analyze(m, cases, module_re=None):
    total = 0
    wildcard_cases = []      # 整条没有 facets
    wild_facet_cases = []    # 有 facets，但某因子取值是通配词
    illegal_hits = []
    covered = set()
    legal = m.tuples(legal=True, drop_wild=True)
    wild_declared = len(m.wild_pairs())
    module_cases = 0

    for c in cases:
        if module_re:
            blob = "%s %s" % (ss(c.get("top_module")), ss(c.get("module")))
            if not module_re.search(blob):
                continue
        module_cases += 1
        total += 1
        cid = ss(c.get("id")) or ss(c.get("case_id")) or "?"
        facets = c.get("facets")
        if not isinstance(facets, dict) or not facets:
            wildcard_cases.append(cid)
            continue
        dims, wild, _unmapped = facet_dims(m, facets)
        if wild:
            wild_facet_cases.append(cid)
        if not dims:
            continue
        # 「公共」这类适用范围声明按 fan-out 展开：一条用例覆盖多个真实水平
        combos = [{}]
        for nk, tg in dims:
            combos = [dict(d, **{nk: one}) for d in combos for one in tg]
        for vals in combos:
            hit = m.hit_forbidden(vals)
            if hit:
                illegal_hits.append({"case": cid, "values": vals,
                                     "reason": hit["reason"], "source": hit["source"]})
                continue                       # 非法组合不进分子（它本身就是要修的缺陷）
            covered |= (m._tups(vals, m.strength) & legal)

    missing = sorted(legal - covered)
    return {
        "object": m.object,
        "strength": m.strength,
        "cases": total,
        "module_cases": module_cases,
        "universe_pairs": len(m.tuples(legal=False)),
        "legal_total": len(legal),
        "wild_declared_pairs": wild_declared,
        "legal_covered": len(covered),
        "coverage": ratio(len(covered), len(legal)),
        "missing": [list(t) for t in missing],
        "wildcard_cases": wildcard_cases,
        "wild_facet_cases": wild_facet_cases,
        "wildcard_rate": ratio(len(wildcard_cases) + len(wild_facet_cases), total),
        "illegal_hits": illegal_hits,
        "factor_names": list(m.names),
    }


def evaluate_gate(res, args):
    """返回 (failed, evaluated)。没有分母的层级不参与判定。"""
    if args.gate == "off" or not res["legal_total"]:
        return [], []
    thr = args.min_coverage
    if thr is None:
        thr = 0.8
    ev = [("因子对覆盖", res["legal_covered"], res["legal_total"], thr)]
    failed = [e for e in ev if ratio(e[1], e[2]) < e[3]]
    return failed, ev


def render_cover(res, failed, evaluated, args):
    L = ["# 组合覆盖（Step 3.7 · cover）", ""]
    L.append("- 对象：%s" % (res["object"] or "(未命名)"))
    L.append("- 强度：%d-way / 因子 %d 个" % (res["strength"], len(res["factor_names"])))
    L.append("- 用例：%d 条" % res["cases"])
    L.append("")
    L.append("| 项 | 数 |")
    L.append("|---|---|")
    L.append("| 因子对宇宙（全部组合） | %d |" % res["universe_pairs"])
    L.append("| 其中含通配取值（剔除，不进分母） | %d |" % res.get("wild_declared_pairs", 0))
    L.append("| 合法因子对（扣约束与通配，**分母**） | %d |" % res["legal_total"])
    L.append("| 已覆盖（**分子**） | %d |" % res["legal_covered"])
    L.append("| **覆盖率** | **%.1f%%** |" % (res["coverage"] * 100))
    L.append("| 缺口 | %d |" % len(res["missing"]))
    L.append("| 通配用例（无 facets / 通配取值） | %d（%.1f%%） |"
             % (len(res["wildcard_cases"]) + len(res["wild_facet_cases"]),
                res["wildcard_rate"] * 100))
    L.append("| 命中非法组合的用例 | %d |" % len(res["illegal_hits"]))
    L.append("")
    L.append("> 通配用例**不进分子也不进分母**。它回答不了「覆盖了哪个组合」，"
             "把它折算进来只会让覆盖率虚高或全红。")
    if res["wildcard_rate"] > 0.3:
        L += ["", "> **[告警] 通配率 %.1f%% > 30%%**：这个模型的因子水平还没定义清楚，"
                  "覆盖率暂时没有解释力。先修 R2，再看数。"
              % (res["wildcard_rate"] * 100)]
    if res["illegal_hits"]:
        L += ["", "## 命中非法组合的用例（%d）" % len(res["illegal_hits"])]
        L.append("")
        L.append("这些用例在测模型声明为「不可能」的组合——要么用例写错，要么约束写错。")
        L.append("")
        for h in res["illegal_hits"]:
            L.append("- `%s` %s —— 约束理由：%s（%s）"
                     % (h["case"], fmt_tup(sorted(h["values"].items())),
                        h["reason"] or "（缺）", h["source"] or "缺来源"))
    if res["missing"]:
        L += ["", "## 缺口清单（%d）" % len(res["missing"])]
        L.append("")
        for t in res["missing"]:
            L.append("- %s" % fmt_tup([tuple(x) for x in t]))
        L += ["", "> 缺口可以直接派活：每个因子对至少补 1 条用例，或用 `gen` 重算行表。"]
    else:
        L += ["", "无缺口：全部合法因子对都有用例覆盖。"]
    if evaluated and args.gate != "off":
        L += ["", "## 阈值（gate=%s）" % args.gate]
        L.append("")
        for name, a, b, thr in evaluated:
            L.append("- %s：%d/%d = %.1f%%（阈值 %.0f%%）%s"
                     % (name, a, b, ratio(a, b) * 100, thr * 100,
                        " → **不达标**" if failed and failed[0][0] == name else ""))
    return "\n".join(L)


# ---------------------------------------------------------------- render

def render_model(m):
    L = ["# 组合交互模型：%s" % (m.object or "(未命名)"), ""]
    L.append("- 强度：**%d-way**（默认 2；支付/权限/丢数据等 3-way 高危请用 `--strength 3`）"
             % m.strength)
    L.append("- 全组合：%d；合法组合：%d" % (len(m.all_combos()), len(m.legal_combos())))
    L.append("- 因子对宇宙：%d；合法因子对：%d"
             % (len(m.tuples(legal=False)), len(m.tuples(legal=True))))
    L.append("- seed：%s（同 seed 同结果，评审可复现）" % m.seed)
    L.append("")
    L.append("## 因子与水平")
    L.append("")
    L.append("| 因子 | 水平（来源锚点） |")
    L.append("|---|---|")
    for n in m.names:
        cells = []
        for v in m.levels[n]:
            cov = m.level_covers.get((n, v))
            tag = (" → %s" % "、".join(cov)) if cov else ""
            cells.append("%s%s（%s）" % (v, tag, m.level_source.get((n, v), "**缺**")))
        L.append("| %s%s | %s |"
                 % (n, "（通配）" if n in m.wild_factors else "",
                    "<br>".join(cells)))
    L.append("")
    if m.forbidden:
        L.append("## 约束（%d）" % len(m.forbidden))
        L.append("")
        L.append("| 排除的组合 | 理由 | 来源 |")
        L.append("|---|---|---|")
        for c in m.forbidden:
            L.append("| %s | %s | %s |"
                     % (fmt_tup(sorted(c["values"].items())), c["reason"] or "**缺**",
                        c["source"] or "缺"))
        L.append("")
        L += ["", "> 约束写错比不写更危险：有人把「手环×横屏」判成非法，真实缺陷就被"
                  "「合法删除」了。约束必须带 source，进检查点⓪ 让产品签字。"]
    if m.must_include:
        L.append("")
        L.append("## 强制包含（%d）" % len(m.must_include))
        L.append("")
        for c in m.must_include:
            L.append("- %s —— %s（%s）"
                     % (fmt_tup(sorted(c["values"].items())), c["reason"] or "缺理由",
                        c["source"] or "缺来源"))
    if m.rows:
        L += ["", "## 生成行（%d）" % len(m.rows)]
        L.append("")
        L.append("| # | " + " | ".join(m.names) + " | 强制 | 用例 |")
        L.append("|---|" + "---|" * len(m.names) + "---|---|")
        for r in m.rows:
            L.append("| %s | %s | %s | %s |"
                     % (r["comb_id"],
                        " | ".join(r["values"].get(n, "") for n in m.names),
                        "✔" if r["must"] else "",
                        "、".join(r["case_refs"]) or "**无**"))
        L += ["", "> 生成行 ≠ 用例：每行必须有断言才算覆盖（否则就是「有组合、没断言」）。"]
    if m.gaps:
        L += ["", "## 生成后仍缺的因子对（%d）" % len(m.gaps)]
        L.append("")
        for g in m.gaps:
            L.append("- %s" % fmt_tup([tuple(x) for x in g.get("pair", [])]))
    return "\n".join(L)


# ---------------------------------------------------------------- CLI

def load_json(path, what):
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except Exception as e:
        raise Unusable("读取%s失败：%s" % (what, e))


def load_cases(path):
    raw = load_json(path, "用例库")
    if isinstance(raw, dict) and "cases" in raw:
        raw = raw["cases"]
    if not isinstance(raw, list):
        raise Unusable("用例库需为数组，或含 'cases' 键的对象")
    return raw


def emit(out, args):
    if args.output:
        io.open(args.output, "w", encoding="utf-8").write(out)
        if not args.quiet:
            print("[已写出] %s" % args.output)
    elif not args.quiet:
        print(out)


def build_parser():
    ap = argparse.ArgumentParser(
        description="组合交互模型 gen / cover / lint / render（Step 3.7 正交与组合设计的中间产物）",
        epilog="退出码：0 通过（可带告警）｜1 不达标｜2 输入/参数错误｜3 脚本崩溃")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("-o", "--output")
        p.add_argument("--format", choices=("text", "json"), default="text")
        p.add_argument("--quiet", action="store_true")

    g = sub.add_parser("gen", help="factors.json → comb_matrix.json（约束下贪心 pairwise）")
    g.add_argument("factors")
    g.add_argument("--strength", type=int, choices=(2, 3), default=0,
                   help="覆盖强度，默认取 factors.json 的 strength，否则 2")
    g.add_argument("--seed", type=int, default=20261214, help="随机种子（同 seed 同结果）")
    common(g)

    c = sub.add_parser("cover", help="用例库 vs 模型 → 四态 + 覆盖率 + 缺口")
    c.add_argument("cases")
    c.add_argument("--model", help="comb_matrix.json（含内嵌 factors，单文件自足）")
    c.add_argument("--factors", help="也可直接给 factors.json（未生成行表时）")
    c.add_argument("--gate", choices=("off", "warn", "block"), default="off")
    c.add_argument("--min-coverage", type=float, default=None,
                   help="覆盖率阈值（gate≠off 时生效，默认 0.8）")
    c.add_argument("--module-match", help="只统计模块名匹配该正则的用例")
    common(c)

    l = sub.add_parser("lint", help="模型体检 R1–R6")
    l.add_argument("model")
    l.add_argument("--cases", help="给用例库则核对孤儿行（R5）")
    l.add_argument("--gate", choices=("warn", "block"), default="warn")
    common(l)

    r = sub.add_parser("render", help="渲染 Markdown 供人审")
    r.add_argument("model")
    common(r)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2

    # ---------- gen ----------
    if args.cmd == "gen":
        try:
            m = Model(load_json(args.factors, "因子模型"), "因子模型")
        except Unusable as e:
            print("[错误] %s" % e, file=sys.stderr)
            return 2
        if args.strength:
            m.strength = args.strength
        if m.seed is None:
            m.seed = args.seed
        if m.errors:
            print("[错误] 因子模型不成立（exit 2），先修：", file=sys.stderr)
            for code, msg in m.errors[:10]:
                print("  - `%s` %s" % (code, msg), file=sys.stderr)
            return 2
        try:
            rows, missing, target = greedy_rows(m, args.seed)
        except Unusable as e:
            print("[错误] %s" % e, file=sys.stderr)
            return 2
        doc = dump_model(m, rows, missing, target)
        out = json.dumps(doc, ensure_ascii=False, indent=2)
        emit(out, args)
        if args.quiet:
            print("%d 行覆盖 %d/%d 因子对（全组合 %d）"
                  % (len(rows), len(target) - len(missing), len(target), len(m.all_combos())))
        return 0

    # ---------- 其余三个都要求模型成立 ----------
    # cover 可以只给 --factors（还没生成行表时先算覆盖率），也可以只给 --model（内嵌 factors）。
    src = args.model
    if args.cmd == "cover":
        src = args.model or args.factors
        if not src:
            print("[错误] cover 需要 --model 或 --factors（exit 2）", file=sys.stderr)
            return 2
    try:
        raw = load_json(src, "组合模型")
    except Unusable as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 2
    m = Model(raw, "组合模型")

    # 模型里没内嵌 factors（例如只给了行表）→ 用 --factors 补齐因子/约束定义
    if args.cmd == "cover" and not m.names and args.factors and args.model:
        try:
            fm = Model(load_json(args.factors, "因子模型"), "因子模型")
        except Unusable as e:
            print("[错误] %s" % e, file=sys.stderr)
            return 2
        m.names, m.levels, m.level_source = fm.names, fm.levels, fm.level_source
        m.wild_factors, m.forbidden, m.must_include = (
            fm.wild_factors, fm.forbidden, fm.must_include)
        m.errors += fm.errors
        if fm.strength != m.strength:
            m.strength = fm.strength

    if args.cmd == "cover" and not m.names:
        print("[错误] 模型里没有 factors，且未给 --factors（exit 2）", file=sys.stderr)
        return 2

    if m.errors and args.cmd != "lint":
        print("[错误] 模型结构不成立，无法出数（exit 2）：", file=sys.stderr)
        for code, msg in m.errors[:10]:
            print("  - `%s` %s" % (code, msg), file=sys.stderr)
        return 2

    # ---------- lint ----------
    if args.cmd == "lint":
        cases = None
        if args.cases:
            try:
                cases = load_cases(args.cases)
            except Unusable as e:
                print("[错误] %s" % e, file=sys.stderr)
                return 2
        issues, stats = lint_model(m, cases, args.gate)
        blocks = [i for i in issues if i[0] == "block"]
        if args.format == "json":
            out = json.dumps({
                "model": args.model, "object": m.object, "stats": stats,
                "block": [{"code": c, "msg": x} for _, c, x in blocks],
                "warn": [{"code": c, "msg": x} for lv, c, x in issues if lv == "warn"],
                "pass": not (blocks and args.gate == "block")},
                ensure_ascii=False, indent=2)
        else:
            out = render_lint(issues, stats, args.gate)
        emit(out, args)
        if args.quiet:
            print("%s 因子 %d / 行 %d / 阻断 %d"
                  % ("PASS" if not (blocks and args.gate == "block") else "FAIL",
                     stats["factors"], stats["rows"], len(blocks)))
        return 1 if (blocks and args.gate == "block") else 0

    # ---------- render ----------
    if args.cmd == "render":
        emit(render_model(m), args)
        return 0

    # ---------- cover ----------
    try:
        cases = load_cases(args.cases)
    except Unusable as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 2
    module_re = re.compile(args.module_match) if args.module_match else None
    res = analyze(m, cases, module_re)
    if res["cases"] == 0:
        print("[错误] 没有可统计的用例（--module-match 过严或库为空，exit 2）", file=sys.stderr)
        return 2
    failed, evaluated = evaluate_gate(res, args)
    if args.format == "json":
        doc = dict(res)
        doc["model"] = args.model
        doc["gate"] = args.gate
        doc["failed"] = [{"name": n, "rate": ratio(a, b)} for n, a, b, _ in failed]
        if args.output:
            emit(json.dumps(doc, ensure_ascii=False, indent=2), args)
        else:
            print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        emit(render_cover(res, failed, evaluated, args), args)
    if args.quiet:
        print("%s 覆盖 %d/%d = %.1f%% 缺口 %d 通配 %.1f%%"
              % ("PASS" if not failed else "FAIL", res["legal_covered"], res["legal_total"],
                 res["coverage"] * 100, len(res["missing"]), res["wildcard_rate"] * 100))
    return 1 if (failed and args.gate == "block") else 0


if __name__ == "__main__":
    # 3 必须与 1/2 分开：未捕获异常统一表现为 exit 1 时，会被读成"用例不达标"，
    # 于是有人去补用例，而真正要修的是脚本。
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n[内部错误] comb_model.py 自身崩溃（exit 3），不是数据不达标。",
              file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)
