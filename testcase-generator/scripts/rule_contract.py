#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rule_contract.py — 规则契约（Step 1.5 中间产物）的 split / lint / cover / render

为什么需要它
------------
七道闸门全部装在**用例侧**。技能全文里「可测性 / 可测试性 / 可验证性 / 验收条件 /
验收标准」出现 **0 次**，而「不可测」出现 14 次——全是下游在描述后果。
需求侧唯一的检查是 `input_readiness.py`，它判的是**文件存在性**（有没有数据字典 / 原型 /
API 文档），回答"资料够不够"，不回答"这条规则能不能被验证"。

实测代价（2026-11-02 真实需求集）：
  · 语音集 35 条规则，**7 条（20%）抽不出任何变异体**——它们永远判不了通过/失败；
  · 但这 7 条照样按"每条需求 ≥6 条用例"的下限产出用例。取 R-001（一条范围声明）写
    10 条结构合格的用例：`prescreen` 14 项全绿 exit 0、`score_testcases` 10/10 条
    100.0 分、`mutation_audit` 只在 warn 下留一句"**需求侧问题**：补需求结构化后重跑"。
  · 同一个人写的开关集 14 条短规则（平均 38 字）**可测率 100%**。
  → 差别不在用例，在"规则有没有被写成一条可判定的断言"。

本脚本把这件事变成算术：先把规则拆成"一行一条可判定断言"，再数哪些行真的可测。

四个子命令
----------
  split   自由文本规则 → 契约骨架（只拆行 + 抽槽位，不编内容；抽不到的留空标 needs_info）
  lint    查契约自身（R1–R6；默认 warn，`--gate block` 才阻断）
  cover   查用例回指（三分母：可测 / 需补充 / 不可测；不可测只报数，不折算成覆盖率）
  render  渲染 Markdown，供检查点⓪ 人审

契约格式（rule_contract.json，**唯一事实来源**）
------------------------------------------------
  {
    "version": "V1.0.1",
    "requirement_set": "训练语音播报",
    "rows": [
      {"id": "RC-VOI-01", "rule": "R-009", "module": "设备端-语音", "priority": "P0",
       "trigger": "AI/云生成超时", "observe": "播报文案来源标记",
       "threshold": "800ms 时降级为本地文案", "kind": ["NUM"],
       "status": "measurable", "source": {"section": "2.3", "line": 41}},
      {"id": "RC-VOI-05", "rule": "R-001", "module": "需求目标", "priority": "P3",
       "trigger": null, "observe": null, "threshold": null, "kind": [],
       "status": "untestable", "reason": "范围声明：只声明'不属于本期交付'",
       "source": {"section": "1", "line": 13}}
    ],
    "excluded": [{"rule": "R-001", "note": "本次不测：范围声明"}]
  }

  · Markdown 由 `render` 生成，**不手写**——两份事实来源必然漂移（state_model 的教训）
  · `kind` 只认 `assertion_lexicon.ASSERTION_CLASSES` 的 8 类，不造第九类、不造同义词表

三态判定（机械可判，不做语义推断）
----------------------------------
  measurable  四槽位全非空 且 kind 命中 8 类之一           → 进 Step 2 功能点分解
  needs_info  有 trigger + observe，但 threshold 空或模糊   → 进待澄清；超时未确认按不可测处理
  untestable  判据 U1–U5（见 classify_segment）            → 进《本次不测清单》，**禁止挂用例**

为什么必须"一行一条"而不是"一条规则一行"
------------------------------------------
  R-011 单条 1527 字 / 102 段，`mutation_audit` 只抽出 6 个变异体（≈254 字/变异体）。
  它内部有几十行独立行为，任何用例都不可能"覆盖"它，但报告会给一个 100% 或 0% 的
  百分比——**这个数没有解释力，只是把"不知道"印成了一个数**。拆成一行一条后每行才有分母。

退出码（与全技能一致，一码一义）
--------------------------------
  0 通过（可带告警）｜1 不达标（lint 有 block / cover 存在未回指的可测行）
  2 输入或参数错误（文件不存在、JSON 非法、契约结构不成立）
  3 脚本自身崩溃｜4 环境缺依赖

本脚本**不改变任何既有判据**：不加 `--contract` 时 `prescreen` / `score_testcases` /
`mutation_audit` 的输出逐字节不变；预审仍是 14 项，导出仍默认 15 列。
"""
import argparse
import io
import json
import os
import re
import sys
import traceback

# ---------------------------------------------------------------------------
# 断言类型：唯一定义在 assertion_lexicon，本脚本只 import，不自带词表
# ---------------------------------------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import assertion_lexicon as LEX
    KIND_SET = set(LEX.ASSERTION_CLASSES.keys())
except Exception:                                       # pragma: no cover
    LEX = None
    KIND_SET = {"NUM", "TXT", "ACT", "UNIQ", "INV", "NEG", "BND", "PHEN"}

KIND_ORDER = ["NUM", "TXT", "ACT", "UNIQ", "INV", "NEG", "BND", "PHEN"]

STATUS_MEASURABLE = "measurable"
STATUS_NEEDS = "needs_info"
STATUS_UNTESTABLE = "untestable"
STATUS_OK = {STATUS_MEASURABLE, STATUS_NEEDS, STATUS_UNTESTABLE}
STATUS_CN = {STATUS_MEASURABLE: "可测", STATUS_NEEDS: "需补充", STATUS_UNTESTABLE: "不可测"}

# ---------------------------------------------------------------------------
# 槽位识别用的词表（这是"读得懂中文的拆行器"，不是判据词表）
#   · 只用于 split 阶段抽槽位与初判三态；
#   · lint 的 R2 只判"kind 在不在 8 类内"，不做语义判断——词表窄口的教训见 1.12.1。
# ---------------------------------------------------------------------------
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|次|秒|毫秒|ms|分钟|小时|天|个|条|人|台|步|元|字符|个字|km/h|km|kg|cm|mm)?")

# 逐字文案：中英文引号都算。逐字文案本身就是判定阈值（改一个字就是缺陷）
QUOTE_RE = re.compile(r"[“\"'‘「『]([^”\"'’」』]{1,80})[”\"'’」』]")

# 可观察落点：能被"看到/听到/数到"的东西。没有落点的规则，写不出预期结果
OBSERVE_NOUNS = (
    "文案", "提示", "播报", "显示", "界面", "弹窗", "图标", "按钮", "输入框", "状态球",
    "预览", "进度", "记录", "日志", "上报", "返回", "通知", "声音", "语音", "画面",
    "列表", "条数", "页面", "标签", "颜色", "位置", "文案来源", "队列", "标记", "提示语",
    "屏幕", "卡片", "标题", "说明", "动画", "视频", "音频", "数据", "字段", "报表",
    # 动作结果词：它们是"看得见的动作"，不是抽象能力。
    # 缺了这组，"P0 打断后低优先级内容不自动重播"会被判成"无判别要素"（R-008 实测踩到）。
    "重播", "播放", "暂停", "停止", "恢复", "取消", "打断", "抢占", "静默", "降级",
    "弹出", "消失", "关闭", "打开", "跳转", "置灰", "禁用", "录音",
)

# 实体名词：具体对象。用于区分"在讲一个具体东西"和"在讲一个抽象能力"
ENTITY_NOUNS = (
    "麦克风", "摄像头", "开关", "设备", "手机", "手环", "用户", "账号", "会话", "课程",
    "训练", "心率", "速度", "配速", "电量", "阶段", "队列", "事件", "文件", "订单",
    "后台", "云端", "本地", "AI", "版本", "配置", "参数", "型号", "机型", "端",
)

# 触发条件提示词：出现即认为"有一个可构造的前置/事件"
TRIGGER_CUES = (
    "当", "如果", "若", "时", "后", "前", "进入", "点击", "切换", "开启", "关闭", "触发",
    "超过", "低于", "≥", "≤", ">", "<", "登录", "退出", "启动", "开始", "结束", "完成",
    "超时", "离线", "在线", "连接", "断开", "上报", "同步", "选择", "输入", "上传",
)

# U1 范围声明：不是行为，是"本期做不做"
SCOPE_RE = re.compile(
    r"不属于本期|不在本期|本期不涉及|本期不做|暂不实现|后续再|后续版本|"
    r"交付范围|范围内|范围外|仅需要?明确|留待|下一期"
)

# U3 原则 / 机制：在讲"怎么设计"，不是"观察到什么"
PRINCIPLE_RE = re.compile(
    r"原则|机制|策略|架构|分工|驱动|负责|限频|密度|时效|保证|确保|统一调度|"
    r"能力|定位|职责|思路|方向|理念"
)

# U5 符号占位：阈值是个符号而不是数值/文案，等于"还没定义"
SYMBOL_RE = re.compile(r"阈值|Δ|TBD|待定|待补充|变量|参数值|时间窗口|上限值|下限值|\{速度\}|\{阶段名\}")

# 模糊词：出现即"需补充"（不是不可测——是还没写清楚）
VAGUE_RE = re.compile(r"应该|可以|尽量|适当|友好|合理|良好|较快|快速|稳定|优化|完善|视情况|若干|适当")

# 表格型识别
TABLE_HEAD_RE = re.compile(r"表【([^】]*)】")
SEG_SPLIT_RE = re.compile(r"[；;]")


def ss(v):
    return "" if v is None else str(v).strip()


def num_units(text):
    """抽出"带单位的数量"或"裸数字"。返回 [(数字, 单位)]。

    先抹掉 P0–P4：优先级标签里的 0–4 不是量，混进来会让"P1 关键参数要播报"
    这种原则行凭空长出一个 threshold，进而被判成可测。
    """
    t = re.sub(r"P[0-4]", " ", text or "")
    out = []
    for m in NUM_RE.finditer(t):
        raw = m.group(0).strip()
        mm = re.match(r"(\d+(?:\.\d+)?)\s*(.*)$", raw)
        if mm:
            out.append((mm.group(1), mm.group(2).strip()))
    return out


def has_value(text):
    """有没有"可判定的量"：带值数字 / 逐字文案 / P0>P1 这类序。"""
    t = text or ""
    if QUOTE_RE.search(t):
        return True
    for n, u in num_units(t):
        # 裸数字也算（"1 条"、"3 次"），但纯年份/编号不算——这里不做细节区分，
        # 由 lint R1 的人工复核兜底；split 阶段宁可宽一点，避免把可测规则误判不可测。
        return True
    if re.search(r"P[0-4]\s*[>＞]\s*P[0-4]", t):
        return True
    return False


def kinds_of(text, threshold=""):
    """把槽位内容映射到 8 类断言（只做"有没有这类证据"的粗映射，不做语义推断）。"""
    t = "%s %s" % (text or "", threshold or "")
    ks = []
    if num_units(t):
        ks.append("NUM")
    if QUOTE_RE.search(t):
        ks.append("TXT")
    if re.search(r"P[0-4]\s*[>＞]\s*P[0-4]", t):
        ks.append("PRI" if "PRI" in KIND_SET else "NUM")
    act = ("停止", "归零", "跳转", "弹出", "消失", "置灰", "禁用", "不可用", "清空",
           "关闭", "打开", "开始", "结束", "切换", "刷新", "更新", "进入", "退出",
           "显示", "隐藏", "录音", "播放")
    if any(w in t for w in act):
        ks.append("ACT")
    uniq = ("仅一个", "仅有一条", "仅一条", "仅有", "只允许", "只能", "唯一", "同一", "单个",
            "只播一次", "只发一次", "不重复")
    if any(w in t for w in uniq):
        ks.append("UNIQ")
    inv = ("不受影响", "仍为", "仍保持", "不影响", "其余不变", "其他不变", "未被修改")
    if any(w in t for w in inv):
        ks.append("INV")
    bnd = ("超过", "超出", "未达", "不足", "不低于", "不超过", "至少", "最多", "以上", "以下",
           "≤", "≥")
    if any(w in t for w in bnd):
        ks.append("BND")
    neg = ("不", "无", "未", "没有", "禁止", "不允许", "不应", "不能", "无法")
    if any(w in t for w in neg):
        ks.append("NEG")
    # 去重保序，只留 8 类内的
    out = []
    for k in ks:
        if k in KIND_SET and k not in out:
            out.append(k)
    return out


def clean_text(t):
    """去开头的编号前缀、压空白。

    必须去编号：需求原文常写成 "3. AI 动态生成不属于本期交付范围…"，那个 "3." 会被
    NUM_RE 当成一个数值，于是"范围声明"被判成"有值 → 可测"。R-001 实测就栽在这里。
    """
    t = ss(t)
    t = re.sub(r"^\s*(?:[（(]\d+[)）]|\d+[.、)）])\s*", "", t)   # "3. xxx" / "（3）xxx"
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def is_table_rule(text):
    """表格型：含 '表【' 表头，或竖线 ≥3，或分号 ≥5。"""
    t = text or ""
    if TABLE_HEAD_RE.search(t):
        return True
    if t.count("|") >= 3:
        return True
    if t.count("；") + t.count(";") >= 5:
        return True
    return False


def table_header(text):
    m = TABLE_HEAD_RE.search(text or "")
    if not m:
        return []
    return [c.strip() for c in m.group(1).split("|") if c.strip()]


def _slot_by_header(header):
    """按表头关键词决定这一列喂给哪个槽位。表头认不出就按内容猜。

    词表在 2026-12-08 补过一轮：原先只认「内容/文案/模板/播报/预期/结果」，
    真实需求里的「处理原则」「是否播」「处理」「模板规则」「冲突处理规则」
    全落到 other，于是"明明写清了播/不播"的记录被算成缺 observe。
    """
    h = header or ""
    if re.search(r"优先级|级别|优先", h):
        return "priority"
    # 编号/序号列是**元数据**：R-025 的「P0-HR1」里的 1 曾被当成阈值，
    # 让"心率异常"这种没有阈值的行凭空长出 threshold。
    if re.search(r"编号|序号|编码|ID|\bid\b", h):
        return "meta"
    if re.search(r"触发|条件|场景|节点|时机|前置|事件|对象|类型|分类|变化|参数|取值|指标", h):
        return "trigger"
    # 「处理原则 / 处理 / 冲突处理规则 / 模板规则」写的是**决策结果**（立即播报、
    # 可延迟可取消、合并、静默），是可观察落点，不是阈值。
    # 注意：**不能把"规则"单独放进 observe** ——「业务规则（产品负责）」是规则主体，
    # 不是文案；放进来会让 R-035 整表把研发列当触发、产品列当断言，槽位整体错位。
    if re.search(r"内容|文案|模板|播报|预期|结果|表现|现象|处理|原则|冲突|结论", h):
        return "observe"
    # 「是否必须播 / 是否播 / 必播」→ 先记必要属性；值若是"提前3s播"这类
    # 具体动作，调用方会把它改判成 observe（见 _cell_slot）。
    if re.search(r"是否|必须|需要|必播|必要", h):
        return "necessary"
    if re.search(r"阈值|值|单位|限制|时长|频率|数值", h):
        return "threshold"
    return "other"


# 「必要属性」列的取值只有这些词时，才真的是属性；否则它是动作断言
BARE_DECISION_RE = re.compile(r"^(是|否|无|有|必须|可选|视[^，,。；;]{0,10})$")


def _cell_slot(header, cell):
    """列头 + 单元格取值一起判槽位（比只看列头准）。"""
    key = _slot_by_header(header)
    if key == "necessary" and not BARE_DECISION_RE.match(ss(cell)):
        # 「是否播 = 提前3s播 / 不播 / 合并成一次」是结果，不是属性
        return "observe"
    return key


def _table_records(body, n):
    """按**列号**切表格记录，而不是单纯按分号切。

    坑（2026-12-08 实测）：单元格内部本身就含「；」——R-011 的触发条件列写的是
    "Δ速度取max(1.0 km/h, 8%×当前值)；变化后维持≥5s才播；提前3s播"，
    单纯按「；」切会把一条 6 列记录切成 1–5 格碎片，R-011 的 15 条记录被算成 22 行。

    做法：先分号切段、再竖线切 token，然后**按列号归位**——
      · rel='|'  → 换列
      · rel='；' 且当前列 == 最后一列 → 记录结束
      · rel='；' 且当前列 < 最后一列 → 该格内的续文，拼回本列
    末尾不足列数的残余（如 R-031 的「模板B：…」）拼回上一条的最后一格。
    """
    if not n or n <= 0:
        return [[ss(x)] for x in SEG_SPLIT_RE.split(body) if ss(x)]

    body = re.sub(r"^[\s：:]+", "", body)      # 表头「】：」后面的冒号不进正文
    toks = []          # [(文本, 与前一个 token 的分隔符)]
    for seg in SEG_SPLIT_RE.split(body):
        if not ss(seg):
            continue
        parts = seg.split("|")
        for k, p in enumerate(parts):
            p = ss(p)
            if not p:
                continue
            sep = None if not toks else ("；" if k == 0 else "|")
            toks.append((p, sep))

    recs, cur, col = [], [], -1
    for text, sep in toks:
        if not cur:
            cur, col = [text], 0
            continue
        if sep == "|":
            if col + 1 < n:
                col += 1
                cur.append(text)
            else:
                # 实际列数比表头多：并进最后一格，宁可多留原文也不丢字
                cur[-1] = cur[-1] + " | " + text
        elif col >= n - 1:
            recs.append(cur)
            cur, col = [text], 0
        else:
            cur[col] = cur[col] + "；" + text
    if cur:
        recs.append(cur)

    if len(recs) > 1 and len(recs[-1]) < n:
        tail = recs.pop()
        recs[-1][-1] = recs[-1][-1] + "；" + " | ".join(tail)
    return recs


def split_segments(text):
    """一条规则 → 若干原子段。

    表格型：一条**记录**一行（不按竖线逐格切——切碎成"热身开始"这种片段，
            既不是断言也读不懂；记录本身才是"一行一条"）。
    普通型：先按分号拆，过长的再按句号拆。
    """
    raw = clean_text(text)
    if not raw:
        return []

    if is_table_rule(raw):
        headers = table_header(raw)
        m = TABLE_HEAD_RE.search(raw)
        body = raw[m.end():] if m else raw
        recs = _table_records(body, len(headers))
        rows = []
        for cells in recs:
            slots = {}
            eval_cells = []
            for i, cell in enumerate(cells):
                if not ss(cell):
                    continue
                key = _cell_slot(headers[i], cell) if i < len(headers) else "other"
                if key == "other":
                    # 表头认不出：按内容兜底——有值有落点的当 observe，其余按位置
                    if has_value(cell) and any(n in cell for n in OBSERVE_NOUNS):
                        key = "observe"
                    elif has_value(cell):
                        key = "threshold"
                    elif not slots.get("trigger"):
                        key = "trigger"
                # 优先级列（P0 / P1）只进 priority 槽位，**不进判定文本**：
                # 否则 "P0" 里的 0 会被 NUM_RE 当成一个数值，把"处理原则"行误判成可测。
                if key == "priority":
                    slots["priority"] = (ss(slots.get("priority")) + " " + cell).strip()
                    continue
                if key == "meta":
                    # 编号/序号：既不进槽位也不进判定文本
                    continue
                # 「是否必须播 = 是/否」是属性不是断言，同样不进判定文本
                if key == "necessary":
                    slots["necessary"] = cell
                    continue
                eval_cells.append(cell)
                if key in ("trigger", "observe", "threshold"):
                    prev = slots.get(key)
                    slots[key] = (prev + " " + cell).strip() if prev else cell
            seg = " ".join(c for c in cells if ss(c))
            rows.append({"segment": seg, "eval_text": " ".join(eval_cells), "cells": cells,
                         "slots": slots, "shape": "table"})
        return rows

    parts = [ss(x) for x in SEG_SPLIT_RE.split(raw) if ss(x)]
    if not parts:
        parts = [raw]
    out = []
    for p in parts:
        if len(p) > 90:
            subs = [ss(x) for x in re.split(r"[。！？]", p) if len(ss(x)) >= 4]
            if len(subs) > 1:
                for s in subs:
                    out.append({"segment": s, "cells": [s], "slots": {}, "shape": "text"})
                continue
        out.append({"segment": p, "cells": [p], "slots": {}, "shape": "text"})
    return out


def extract_slots(seg, slots=None):
    """从原子段里抽四槽位。抽不到就留空——**绝不替人编内容**。"""
    s = dict(slots or {})
    seg_text = seg

    if not s.get("trigger"):
        # 触发条件 = 第一个分句，且必须带触发提示词
        first = re.split(r"[，,]", seg_text)[0]
        if any(c in seg_text for c in TRIGGER_CUES):
            s["trigger"] = first.strip()
        elif "→" in seg_text or "->" in seg_text:
            # 决策树：「条件 → 结论」的**条件侧**就是触发条件，
            # 哪怕它写成了陈述句（"冷却/冲突检查（20s…）→ 冲突则取消"）。
            head = ss(re.split(r"→|->", seg_text)[0]).strip("　 ，,。；;")
            if head:
                s["trigger"] = head
        elif "？" in seg_text or "?" in seg_text:
            # 疑问句式条件："20s 内是否已有同类播报？" —— 问号前就是条件
            head = ss(re.split(r"[？?]", seg_text)[0]).strip("　 ，,。；;")
            if head:
                s["trigger"] = head

    if not s.get("observe"):
        # 决策树句式「条件 → 结论」：箭头**后面**的结论才是可观察结果。
        # R-016–R-023 六条都栽在这里——"否 → 不播"里的"不播"是断言，前半句只是条件。
        tail = ""
        if "→" in seg_text or "->" in seg_text:
            tail = ss(re.split(r"→|->", seg_text)[-1]).strip("　 ，,。；;")
        if tail and len(tail) <= 30:
            s["observe"] = tail
        else:
            hits = [n for n in OBSERVE_NOUNS if n in seg_text]
            if hits:
                s["observe"] = "、".join(hits[:3])

    if not s.get("threshold"):
        q = QUOTE_RE.search(seg_text)
        if q:
            s["threshold"] = "「%s」" % q.group(1)
        else:
            nums = num_units(seg_text)
            if nums:
                s["threshold"] = " ".join("%s %s" % (n, u) for n, u in nums[:3]).strip()

    return s


def classify_segment(seg_text, slots, shape="text", whole_text=None):
    """三态判定。返回 (status, reason, missing)。

    U1–U5 是"确定判不了"的五种形状；除此之外一律 needs_info（等人工确认，
    超时未确认再按不可测处理——防止待补变成长期挂账）。
    """
    t = ss(seg_text)
    whole = whole_text if whole_text is not None else t
    trigger = ss(slots.get("trigger"))
    observe = ss(slots.get("observe"))
    threshold = ss(slots.get("threshold"))
    kind = kinds_of(t, threshold)
    missing = [k for k, v in (("trigger", trigger), ("observe", observe),
                             ("threshold", threshold)) if not v]
    if not kind:
        missing.append("kind")

    # U1 范围声明
    if SCOPE_RE.search(t) and not has_value(t):
        return STATUS_UNTESTABLE, "U1 范围声明：只声明'本期做不做/边界在哪'，无可构造的触发条件与可判定结果", missing

    # U2 纯公式 / 中间变量定义（必须一个量都没有——R-012 的"1 km/h = 0.2778 m/s"
    #    是带单位的换算表，能被判定，不能跟"算 Δ = |新速度 − 当前速度|"混为一谈）
    if ("=" in t or "＝" in t) and not QUOTE_RE.search(t) and not num_units(t) \
            and not any(n in t for n in OBSERVE_NOUNS):
        return STATUS_UNTESTABLE, "U2 算法中间式：在定义'怎么算'，不是'观察到什么'，无法单独判定通过/失败", missing

    # U3 原则 / 机制 / 架构分工
    if PRINCIPLE_RE.search(t) and not has_value(t) and not QUOTE_RE.search(t):
        return STATUS_UNTESTABLE, "U3 原则/机制陈述：描述设计取向而非可观察行为，没有判定阈值", missing

    # U4 无判别要素：既无值、无逐字文案，也无落点、无实体
    if (not has_value(t)) and (not any(n in t for n in OBSERVE_NOUNS)) \
            and (not any(n in t for n in ENTITY_NOUNS)):
        return STATUS_UNTESTABLE, "U4 无判别要素：没有任何可观察落点、具体值或具体对象", missing

    # U5 符号占位：阈值是符号不是值
    if SYMBOL_RE.search(t) and not has_value(t):
        return STATUS_UNTESTABLE, "U5 符号占位：阈值/参数只有符号（阈值、Δ、待定），未给出数或文案例文", missing

    # 四槽位齐全 → 可测
    if trigger and observe and threshold and kind:
        return STATUS_MEASURABLE, "", []

    # 有落点但阈值是模糊词 → 需补充（不是不可测）
    if VAGUE_RE.search(t) and not has_value(t):
        return STATUS_NEEDS, "阈值写成模糊词（应该/合理/尽快…），需向产品要一个可判定的值", missing

    return STATUS_NEEDS, "槽位不全（%s），split 只出骨架不编内容，需人工补齐" % "、".join(missing), missing


# ---------------------------------------------------------------------------
# 契约读写
# ---------------------------------------------------------------------------
class ContractUnusable(Exception):
    def __init__(self, msgs):
        self.msgs = msgs if isinstance(msgs, list) else [str(msgs)]
        super(ContractUnusable, self).__init__("；".join(self.msgs))


def load_json(path, what):
    if not os.path.isfile(path):
        raise ContractUnusable("找不到%s：%s" % (what, path))
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        raise ContractUnusable("%s 不是合法 JSON（%s）：%s" % (what, e, path))


def load_requirements(path):
    data = load_json(path, "需求文件")
    if isinstance(data, dict):
        for k in ("rules", "requirements", "requirement_rules"):
            if k in data:
                data = data[k]
                break
    if not isinstance(data, list):
        raise ContractUnusable("需求文件需为数组，或含 'rules'/'requirements' 键的对象")
    out = []
    for r in data:
        if not isinstance(r, dict):
            continue
        if r.get("included") is False or r.get("type") == "excluded":
            continue
        rid = ss(r.get("id"))
        text = ss(r.get("text") or r.get("rule") or r.get("requirement"))
        if not rid or not text:
            continue
        rr = dict(r)
        rr["text"] = text
        out.append(rr)
    if not out:
        raise ContractUnusable("需求文件里没有可用规则（需要 id + text）")
    return out


def load_cases(path):
    if path.lower().endswith((".xlsx", ".xlsm", ".xls")):
        mod = None
        try:
            import coverage_audit as mod            # 同目录
        except Exception:
            mod = None
        if mod is None:
            raise ContractUnusable("读取 Excel 需要同目录的 coverage_audit.py")
        return mod.load_cases(path)
    data = load_json(path, "用例文件")
    if isinstance(data, dict) and "cases" in data:
        return data["cases"]
    if isinstance(data, list):
        return data
    raise ContractUnusable("用例文件需为数组，或含 'cases' 键的对象")


def load_contract(path):
    data = load_json(path, "规则契约")
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise ContractUnusable("规则契约需为对象且含 'rows' 数组：%s" % path)
    rows = []
    for i, r in enumerate(data["rows"], 1):
        if not isinstance(r, dict):
            raise ContractUnusable("rows 第 %d 项不是对象" % i)
        rows.append(r)
    data["rows"] = rows
    return data


def save_contract(data, path):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2))
        f.write("\n")


def emit(text, args):
    out = getattr(args, "out", None)
    if out:
        d = os.path.dirname(os.path.abspath(out))
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.write("\n")
        print("[已写出] %s" % out)
    else:
        try:
            print(text)
        except UnicodeEncodeError:                  # pragma: no cover
            sys.stdout.write(text.encode("utf-8", "replace").decode("utf-8"))


# ---------------------------------------------------------------------------
# split：自由文本 → 契约骨架
# ---------------------------------------------------------------------------
def rc_prefix(rules, module=""):
    """契约 ID 前缀：优先用规则 id 里的字母段（R-VOI-01 → VOI），否则用模块名。"""
    for r in rules:
        m = re.match(r"R-([A-Za-z]+)-", ss(r.get("id")))
        if m:
            return m.group(1).upper()
    mod = ss(module) or "RC"
    mod = re.sub(r"[^A-Za-z]", "", mod).upper()
    return mod[:6] or "RC"


def cmd_split(args):
    rules = load_requirements(args.requirements)
    prefix = ss(getattr(args, "prefix", "")) or rc_prefix(rules, args.module)
    rows = []
    seq = 0
    for r in rules:
        rid = ss(r.get("id"))
        text = ss(r.get("text"))
        segs = split_segments(text)
        if not segs:
            segs = [{"segment": text, "eval_text": text, "cells": [text], "slots": {}, "shape": "text"}]
        parent_table = is_table_rule(text) and len(segs) > 1
        for seg in segs:
            seq += 1
            eval_text = ss(seg.get("eval_text")) or ss(seg["segment"])
            slots = extract_slots(eval_text, seg.get("slots"))
            status, reason, missing = classify_segment(
                eval_text, slots, seg.get("shape", "text"), whole_text=text)
            row = {
                "id": "RC-%s-%02d" % (prefix, seq),
                "rule": rid,
                "module": ss(r.get("module")) or ss(args.module),
                "priority": ss(r.get("priority")) or ss(slots.get("priority")),
                "trigger": ss(slots.get("trigger")) or None,
                "observe": ss(slots.get("observe")) or None,
                "threshold": ss(slots.get("threshold")) or None,
                "kind": kinds_of(eval_text, ss(slots.get("threshold"))),
                "status": status,
                "text": seg["segment"],
                "shape": seg.get("shape", "text"),
                "source": {"section": ss(r.get("section")), "line": r.get("source_line")},
            }
            if parent_table:
                row["parent_table"] = True
                row["row_of"] = rid
            if reason:
                row["reason"] = reason
            if missing:
                row["missing"] = missing
            rows.append(row)

    data = {
        "version": ss(args.version) or "",
        "requirement_set": ss(args.set_name) or ss(args.module) or "",
        "rows": rows,
        "excluded": [],
    }
    for r in rules:
        mine = [x for x in rows if x["rule"] == ss(r.get("id"))]
        if mine and all(x["status"] == STATUS_UNTESTABLE for x in mine):
            data["excluded"].append({"rule": ss(r.get("id")),
                                     "note": "本次不测：%s" % mine[0].get("reason", "")[:60]})

    save_contract(data, args.out)
    stat = counter(rows)
    print("[split] %d 条规则 → %d 行契约（可测 %d / 需补充 %d / 不可测 %d）"
          % (len(rules), len(rows), stat["measurable"], stat["needs_info"], stat["untestable"]))
    print("[已写出] %s" % args.out)
    return 0


def counter(rows):
    c = {STATUS_MEASURABLE: 0, STATUS_NEEDS: 0, STATUS_UNTESTABLE: 0}
    for r in rows:
        c[ss(r.get("status"))] = c.get(ss(r.get("status")), 0) + 1
    return {"measurable": c[STATUS_MEASURABLE], "needs_info": c[STATUS_NEEDS],
            "untestable": c[STATUS_UNTESTABLE], "total": len(rows)}


# ---------------------------------------------------------------------------
# lint：R1–R6
# ---------------------------------------------------------------------------
REASON_WHITELIST = ("U1", "U2", "U3", "U4", "U5")
MULTI_ASSERT_CUES = ("并且", "同时", "分别", "以及", "还是", "另外")


def lint_contract(data, gate="warn", rules_by_id=None):
    """返回 (issues, stats)；issue = (level, code, msg)。"""
    issues = []
    rows = data["rows"]
    seen_ids = {}

    for i, r in enumerate(rows, 1):
        rid = ss(r.get("id"))
        status = ss(r.get("status"))
        kind = r.get("kind") or []
        trigger = ss(r.get("trigger"))
        observe = ss(r.get("observe"))
        threshold = ss(r.get("threshold"))

        # 结构：id / rule / status 必需
        if not rid:
            issues.append(("block", "R0", "第 %d 行缺 id" % i))
        else:
            seen_ids[rid] = seen_ids.get(rid, 0) + 1
        if status not in STATUS_OK:
            issues.append(("block", "R0", "`%s` 的 status 非法：%r（只认 measurable/needs_info/untestable）"
                           % (rid or i, status)))
        if not ss(r.get("rule")):
            issues.append(("warn", "R0", "`%s` 未回指源规则 id" % (rid or i)))
        if rules_by_id is not None:
            mo = re.match(r"(R-[0-9A-Za-z_.\-]+)", ss(r.get("rule")))
            if mo and mo.group(1) not in rules_by_id:
                issues.append(("warn", "R4", "`%s` 引用了不存在的规则 `%s`（编造 R-ID 的典型症状）"
                               % (rid or i, mo.group(1))))

        # R1 四槽位齐全性（只对 measurable 行硬要求）
        if status == STATUS_MEASURABLE:
            lack = []
            if not trigger:
                lack.append("trigger")
            if not observe:
                lack.append("observe")
            if not threshold:
                lack.append("threshold")
            if not kind:
                lack.append("kind")
            if lack:
                issues.append(("block", "R1", "`%s` 标可测但缺 %s（标了可测就必须四槽位齐全）"
                               % (rid or i, "、".join(lack))))

        # R2 kind 必须在 8 类内
        bad = [k for k in kind if k not in KIND_SET]
        if bad:
            issues.append(("block", "R2", "`%s` 的 kind 含未定义类型 %s（只认 %s）"
                           % (rid or i, "、".join(bad), "/".join(KIND_ORDER))))

        # R3 untestable 必须有理由，且落在 U1–U5
        if status == STATUS_UNTESTABLE:
            reason = ss(r.get("reason"))
            if not reason:
                issues.append(("block", "R3", "`%s` 判不可测但没写 reason（没有理由的'不可测'= 偷懒）"
                               % (rid or i)))
            elif not any(reason.startswith(c) or c in reason for c in REASON_WHITELIST):
                issues.append(("warn", "R3", "`%s` 的 reason 未落在 U1–U5 白名单内，请核对：%s"
                               % (rid or i, reason[:40])))

        # R4 来源锚点
        src = r.get("source") or {}
        if not ss(src.get("section")) and not src.get("line"):
            issues.append(("warn", "R4", "`%s` 无来源锚点（section / line 均空），不可追溯"
                           % (rid or i)))

        # R5 一行一断言：槽位里出现多个并列连接词 → 多半是没拆干净
        joined = "%s %s" % (trigger, threshold)
        hits = [c for c in MULTI_ASSERT_CUES if c in joined]
        if len(hits) >= 2:
            issues.append(("warn", "R5", "`%s` 疑似多断言未拆（trigger/threshold 里出现 %s）"
                           % (rid or i, "、".join(hits))))

    # R6 表格型强制拆行：源规则是表格，而契约只给了 1 行
    by_rule = {}
    for r in rows:
        by_rule.setdefault(ss(r.get("rule")), []).append(r)
    if rules_by_id is not None:
        pass
    for rule_id, mine in by_rule.items():
        if not rule_id:
            continue
        any_table = any(bool(r.get("parent_table")) or ss(r.get("shape")) == "table"
                        or bool(r.get("row_of")) for r in mine)
        if any_table and len(mine) == 1:
            issues.append(("block", "R6", "规则 `%s` 是表格型，契约却只有 1 行——表格必须一行一条"
                           % rule_id))

    # 重复 id
    for rid, n in seen_ids.items():
        if n > 1:
            issues.append(("block", "R0", "契约 id 重复：`%s` 出现 %d 次" % (rid, n)))

    # 不可测占比过高 → 疑似滥用"不可测"省事
    stat = counter(rows)
    if stat["total"] and stat["untestable"] / float(stat["total"]) > 0.40:
        lv = "block" if gate == "block" else "warn"
        issues.append((lv, "R7", "不可测行占 %d/%d = %.0f%%（>40%%），疑似把'难写'当'不可测'——请逐条核对 reason"
                       % (stat["untestable"], stat["total"],
                          100.0 * stat["untestable"] / stat["total"])))

    return issues, stat


def render_lint(issues, stat, gate):
    lines = []
    lines.append("# 规则契约 lint")
    lines.append("")
    lines.append("| 项 | 数 |")
    lines.append("|---|---|")
    lines.append("| 契约行 | %d |" % stat["total"])
    lines.append("| 可测 | %d |" % stat["measurable"])
    lines.append("| 需补充 | %d |" % stat["needs_info"])
    lines.append("| 不可测 | %d |" % stat["untestable"])
    lines.append("")
    blocks = [x for x in issues if x[0] == "block"]
    warns = [x for x in issues if x[0] == "warn"]
    if not issues:
        lines.append("**全部通过**（R1–R6 无命中；gate=%s）" % gate)
        return "\n".join(lines)
    lines.append("| 档位 | 编号 | 说明 |")
    lines.append("|---|---|---|")
    for lv, code, msg in blocks + warns:
        lines.append("| %s | %s | %s |" % ("🚧 阻断" if lv == "block" else "⚠ 告警", code,
                                            msg.replace("|", "\\|")))
    lines.append("")
    lines.append("阻断 %d 条 / 告警 %d 条（gate=%s）" % (len(blocks), len(warns), gate))
    return "\n".join(lines)


def cmd_lint(args):
    data = load_contract(args.contract)
    rules_by_id = None
    if args.requirements:
        try:
            rules_by_id = {ss(r.get("id")) for r in load_requirements(args.requirements)}
        except ContractUnusable as e:
            print("[错误] %s" % e, file=sys.stderr)
            return 2
    issues, stat = lint_contract(data, args.gate, rules_by_id)
    blocks = [x for x in issues if x[0] == "block"]
    if args.format == "json":
        out = json.dumps({
            "contract": args.contract, "gate": args.gate, "stats": stat,
            "block": [{"code": c, "msg": m} for _, c, m in blocks],
            "warn": [{"code": c, "msg": m} for _, c, m in issues if _ == "warn"],
            "pass": not blocks}, ensure_ascii=False, indent=2)
    else:
        out = render_lint(issues, stat, args.gate)
    emit(out, args)
    print("%s 契约 %d 行 / 可测 %d / 需补充 %d / 不可测 %d / 阻断 %d"
          % ("PASS" if not blocks else "FAIL", stat["total"], stat["measurable"],
             stat["needs_info"], stat["untestable"], len(blocks)))
    return 0 if not blocks else 1


# ---------------------------------------------------------------------------
# cover：三分母
# ---------------------------------------------------------------------------
def case_contract_ids(c):
    """用例侧回指字段：contract_id / rule_contract（单个或数组）。"""
    out = []
    for k in ("contract_id", "rule_contract", "contract"):
        v = c.get(k)
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            out.extend(ss(x) for x in v if ss(x))
        else:
            out.extend(ss(x) for x in re.split(r"[,，;；\s]+", ss(v)) if ss(x))
    return out


def cmd_cover(args):
    data = load_contract(args.contract)
    cases = load_cases(args.cases)
    rows = data["rows"]

    consumed = {}
    for c in cases:
        for cid in case_contract_ids(c):
            consumed.setdefault(cid, []).append(ss(c.get("id")) or "?")

    groups = {STATUS_MEASURABLE: [], STATUS_NEEDS: [], STATUS_UNTESTABLE: []}
    for r in rows:
        st = ss(r.get("status"))
        groups.setdefault(st, []).append(r)

    meas = groups[STATUS_MEASURABLE]
    cov_rows = [r for r in meas if ss(r.get("id")) in consumed]
    # 只统计命中本契约的行（防止用例引用了不存在的契约 id 造成假覆盖）
    phantom = sorted({cid for cid in consumed if cid not in {ss(r.get("id")) for r in rows}})

    lines = []
    lines.append("# 契约覆盖报告")
    lines.append("")
    lines.append("> 三分母口径：**可测行算覆盖率 / 需补充行单列待确认 / 不可测行只报数不折算**。")
    lines.append("> 不把不可测折进覆盖率——按'已覆盖'算会虚高，按'未覆盖'算则永远补不上。")
    lines.append("")
    lines.append("| 分母 | 行数 | 被用例回指 | 覆盖率 |")
    lines.append("|---|---|---|---|")
    lines.append("| 可测 measurable | %d | %d | %s |"
                 % (len(meas), len(cov_rows),
                    "%.1f%%" % (100.0 * len(cov_rows) / len(meas)) if meas else "无样本"))
    lines.append("| 需补充 needs_info | %d | %d | 待确认，不计入覆盖率 |"
                 % (len(groups[STATUS_NEEDS]),
                    len([r for r in groups[STATUS_NEEDS] if ss(r.get("id")) in consumed])))
    lines.append("| 不可测 untestable | %d | %d | 不可算（不折算成覆盖率） |"
                 % (len(groups[STATUS_UNTESTABLE]),
                    len([r for r in groups[STATUS_UNTESTABLE] if ss(r.get("id")) in consumed])))
    lines.append("| 合计 | %d | — | — |" % len(rows))
    lines.append("")
    if phantom:
        lines.append("⚠ 用例引用了契约里不存在的 id：%s（编造编号填矩阵的典型症状，已剔除）"
                     % "、".join(phantom[:10]))
        lines.append("")

    un = [r for r in meas if ss(r.get("id")) not in consumed]
    if un:
        lines.append("## 未被回指的可测行（%d）" % len(un))
        lines.append("")
        lines.append("| 契约 ID | 源规则 | 触发条件 | 可观察结果 | 阈值·单位 |")
        lines.append("|---|---|---|---|---|")
        for r in un[:60]:
            lines.append("| %s | %s | %s | %s | %s |"
                         % (r.get("id"), r.get("rule"), ss(r.get("trigger"))[:30] or "—",
                            ss(r.get("observe"))[:30] or "—", ss(r.get("threshold"))[:30] or "—"))
        if len(un) > 60:
            lines.append("")
            lines.append("（仅列前 60 行，共 %d 行）" % len(un))
        lines.append("")

    if groups[STATUS_UNTESTABLE]:
        lines.append("## 不可测清单（进《本次不测清单》，禁止挂用例）")
        lines.append("")
        lines.append("| 契约 ID | 源规则 | 理由 |")
        lines.append("|---|---|---|")
        for r in groups[STATUS_UNTESTABLE][:40]:
            lines.append("| %s | %s | %s |" % (r.get("id"), r.get("rule"),
                                                ss(r.get("reason"))[:70] or "—"))
        lines.append("")

    emit("\n".join(lines), args)
    pct = "%.1f%%" % (100.0 * len(cov_rows) / len(meas)) if meas else "无样本"
    print("可测覆盖 %d/%d = %s｜需补充 %d｜不可测 %d（不可算）"
          % (len(cov_rows), len(meas), pct, len(groups[STATUS_NEEDS]),
             len(groups[STATUS_UNTESTABLE])))
    return 1 if un else 0


# ---------------------------------------------------------------------------
# render：人审表
# ---------------------------------------------------------------------------
def render_contract(data):
    rows = data["rows"]
    stat = counter(rows)
    head = data.get("requirement_set") or ""
    lines = []
    lines.append("# 规则契约%s" % ("：%s" % head if head else ""))
    lines.append("")
    lines.append("> 一行一条可判定断言。**可测**进 Step 2 分解功能点；**需补充**回问产品；"
                 "**不可测**进本次不测清单，禁止挂用例。")
    lines.append("")
    lines.append("可测 %d / 需补充 %d / 不可测 %d（共 %d 行）"
                 % (stat["measurable"], stat["needs_info"], stat["untestable"], stat["total"]))
    lines.append("")

    for st in (STATUS_MEASURABLE, STATUS_NEEDS, STATUS_UNTESTABLE):
        mine = [r for r in rows if ss(r.get("status")) == st]
        if not mine:
            continue
        lines.append("## %s（%d）" % (STATUS_CN[st], len(mine)))
        lines.append("")
        if st == STATUS_UNTESTABLE:
            lines.append("| 契约 ID | 源规则 | 原文（截断） | 理由 |")
            lines.append("|---|---|---|---|")
            for r in mine:
                lines.append("| %s | %s | %s | %s |"
                             % (r.get("id"), r.get("rule"),
                                ss(r.get("text"))[:50].replace("|", "\\|"),
                                ss(r.get("reason"))[:60]))
        else:
            lines.append("| 契约 ID | 源规则 | 触发条件 | 可观察结果 | 判定阈值·单位 | 断言类型 | 状态 |")
            lines.append("|---|---|---|---|---|---|---|")
            for r in mine:
                lines.append("| %s | %s | %s | %s | %s | %s | %s |"
                             % (r.get("id"), r.get("rule"),
                                ss(r.get("trigger"))[:28].replace("|", "\\|") or "—",
                                ss(r.get("observe"))[:24].replace("|", "\\|") or "—",
                                ss(r.get("threshold"))[:28].replace("|", "\\|") or "—",
                                "/".join(r.get("kind") or []) or "—", STATUS_CN[st]))
        lines.append("")

    if data.get("excluded"):
        lines.append("## 本次不测清单")
        lines.append("")
        lines.append("| 源规则 | 说明 |")
        lines.append("|---|---|")
        for e in data["excluded"]:
            lines.append("| %s | %s |" % (e.get("rule"), ss(e.get("note"))))
        lines.append("")
    return "\n".join(lines)


def cmd_render(args):
    data = load_contract(args.contract)
    emit(render_contract(data), args)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser():
    ap = argparse.ArgumentParser(
        prog="rule_contract.py",
        description="规则契约（Step 1.5）：自由文本规则 → 一行一条可判定断言（split/lint/cover/render）")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("split", help="需求文件 → 契约骨架（只拆行抽槽位，不编内容）")
    p.add_argument("requirements", help="requirements.json")
    p.add_argument("-o", "--out", required=True, help="输出 rule_contract.json")
    p.add_argument("--module", default="", help="模块名（用于契约 ID 前缀）")
    p.add_argument("--prefix", default="",
                   help="契约 ID 前缀（如 VOI）；不给则从规则 id 的字母段推，推不出用 RC")
    p.add_argument("--set-name", default="", help="需求集名称")
    p.add_argument("--version", default="", help="产品版本号")
    p.set_defaults(func=cmd_split)

    p = sub.add_parser("lint", help="查契约自身（R1–R6）")
    p.add_argument("contract", help="rule_contract.json")
    p.add_argument("--requirements", default="", help="需求文件（用于校验 R-ID 是否存在）")
    p.add_argument("--gate", choices=["warn", "block"], default="warn",
                   help="默认 warn（建契约阶段本来就是粗的）；检查点⓪ 人审用 block")
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("-o", "--out", default="", help="报告输出路径")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("cover", help="查用例回指（三分母）")
    p.add_argument("contract", help="rule_contract.json")
    p.add_argument("cases", help="test_cases.json / xlsx")
    p.add_argument("-o", "--out", default="", help="报告输出路径")
    p.set_defaults(func=cmd_cover)

    p = sub.add_parser("render", help="渲染 Markdown 人审表")
    p.add_argument("contract", help="rule_contract.json")
    p.add_argument("-o", "--out", default="", help="输出 .md")
    p.set_defaults(func=cmd_render)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "cmd", None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except ContractUnusable as e:
        print("[错误] %s" % e, file=sys.stderr)
        return 2
    except SystemExit:
        raise
    except Exception:
        print("[崩溃] 脚本自身异常（exit 3），请带上下面的栈反馈：", file=sys.stderr)
        traceback.print_exc()
        return 3


if __name__ == "__main__":
    sys.exit(main())
