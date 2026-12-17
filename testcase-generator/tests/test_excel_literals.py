"""导出后以执行工具常用的 data_only 模式复读，测试输入须逐字保留。"""
from io import BytesIO
from pathlib import Path
import sys
import os

from openpyxl import load_workbook

sys.path.insert(0, str(Path(os.environ.get("TC_SKILL") or Path(__file__).resolve().parents[1]) / "scripts"))
from to_excel import build_workbook
from coverage_audit import append_rtm_sheet

for legacy in (False, True):
    wb = build_workbook([{"name": "=1+1", "expected": "#N/A"}], legacy=legacy)
    append_rtm_sheet(wb, {
        "rules": [dict(id="R1", module="M", text="=2+3", priority="P1",
                       status="全覆盖", case_count=1, cases=["TC-001"], gap="")],
        "orphans": [dict(id="TC-002", module="M", title="=3+4")],
        "weak_only": [dict(id="TC-003", module="M", title="=4+5", hint=["R1"])],
    })
    buf = BytesIO()
    wb.save(buf)
    for data_only in (True, False):
        buf.seek(0)
        main, trace = load_workbook(buf, data_only=data_only).worksheets
        assert main.max_column == (10 if legacy else 15)
        assert main["C2" if legacy else "E2"].value == "=1+1"
        assert main["H2" if legacy else "L2"].data_type == "s"
        assert main["H2" if legacy else "L2"].value == "#N/A"
        assert trace["F2"].value == 1 and trace["F2"].data_type == "n"
        assert {"=2+3", "=3+4", "=4+5"} <= {c.value for c in trace["C"] if c.data_type == "s"}
        print("PASS literal export", legacy, data_only)
