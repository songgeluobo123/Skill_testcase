"""预审、存量体检与 Excel 共用的编号判定。按原文位置切分。"""
import re

MARK = re.compile(r"(?<![\d.,:：．])(\d{1,2})\s*([.、．])(?!\d)")
QUOTED = re.compile(r'「[^」]*」|“[^”]*”|"[^"]*"|《[^》]*》')
BRACKETS = re.compile(r"（[^（）]*）|\([^()]*\)")
DATE = re.compile(r"\b\d{1,2}\.\s+(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\s+\d{4}\b")
AMBIGUOUS = re.compile(r"(?:\d{1,2}:\d\d|UTC[+-]\d{1,2}|\d+\.\d+|步骤\s*\d+)(\d)[.．]\s*(?=[^\d\s])")
TRUNCATED = re.compile(r"\d{1,2}[:：]\s*$")


def mask(line):
    """隐藏括号、引文和日期，保留后续编号在原字符串中的偏移。"""
    def spaces(match):
        return " " * len(match[0])

    line = QUOTED.sub(spaces, DATE.sub(spaces, line))
    while True:
        masked = BRACKETS.sub(spaces, line)
        if masked == line:
            return line
        line = masked


def inline_offsets(line):
    """仅拆行首编号明确、后续连续递增的步骤。数字粘连需人工核对。"""
    visible = mask(line)
    matches = list(MARK.finditer(visible))
    if len(matches) < 2 or line[:matches[0].start()].strip():
        return []
    if any(ch in visible for ch in "()（）"):
        return []
    for prev, cur in zip(matches, matches[1:]):
        if int(cur[1]) != int(prev[1]) + 1:
            return []
        before = line[prev.end():cur.start()].rstrip()
        if not before or before.endswith(("步骤", "UTC-", "UTC+")):
            return []
        if cur[2] == "、" and before.endswith(("按钮", "选项", "编号", "档位")):
            return []
    return [m.start() for m in matches[1:]]


def review_reason(line):
    """粘连数字不自动回填，报告给出证据位置。"""
    if TRUNCATED.search(line):
        return "行尾疑似截断时间"
    if re.search(r"\d{1,2}[:：]\d{3,}\s*[.．](?!\d)", line):
        return "时间与编号可能粘连"
    first = MARK.match(line.lstrip())
    if first and any(int(m[1]) == int(first[1])+1 for m in AMBIGUOUS.finditer(line)):
        return "数值与编号可能粘连"
    return ""


def split_inline_steps(value):
    if not value:
        return value
    if isinstance(value, (list, tuple)):
        value = "\n".join(map(str, value))
    output = []
    for line in str(value).split("\n"):
        offsets = inline_offsets(line)
        if not offsets:
            output.append(line)
            continue
        start = 0
        for offset in offsets + [len(line)]:
            output.append(line[start:offset].strip())
            start = offset
    return "\n".join(output)
