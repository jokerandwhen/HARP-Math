# -*- coding: utf-8 -*-
"""产物4：台账扁平版 CSV + XLSX（单元格内无换行，原文以 jsonl 为准）"""
import json, os, csv, glob

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "台账_逐对")

RESCORE_KEYS = ["C", "K", "D", "D_actual", "R", "M", "S", "U"]


def flat(s):
    s = ("" if s is None else str(s)).replace("\r\n", "⏎").replace("\n", "⏎").replace("\r", "⏎")
    # XML 不接受的控制字符（如 \x0c，源于原文 LaTeX 反斜杠转义丢失）：表格版剔除，jsonl 保留原文
    return "".join(ch for ch in s if ch >= " " or ch == "\t").replace("\t", " ")


def cell(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "；".join(flat(x) for x in v)
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    return flat(v)


def load_rescore():
    res = {}
    for p in sorted(glob.glob(os.path.join(OUT, "_rescore_out", "rescore_s*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        for l in open(p, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                res[r["pair_id"]] = r
    return res


def build(bb, res):
    rows = [json.loads(l) for l in open(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb), encoding="utf-8") if l.strip()]
    out = []
    for r in rows:
        sc = r["rejected_score"]
        tg = r["targets"]
        rs = res.get(r["pair_id"]) or {}
        row = {
            "pair_id": r["pair_id"],
            "骨干": bb,
            "condition_id": r["condition_id"],
            "rejected_idx": r["rejected_idx"],
            "chosen_idx": "" ,
            "题型": tg.get("question_type"),
            "知识点K": tg.get("K"),
            "目标难度D": tg.get("D"),
            "素养R": tg.get("R"),
            "任务类别M": tg.get("M"),
            "原稿C": sc.get("C"), "原稿K": sc.get("K"), "原稿D": sc.get("D"),
            "原稿D_actual": sc.get("D_actual"), "原稿R": sc.get("R"), "原稿M": sc.get("M"),
            "原稿S": sc.get("S"), "原稿U": sc.get("U"), "原稿H": sc.get("H"),
            "原稿C_e": sc.get("C_e"), "原稿err": sc.get("err"), "原稿flags": sc.get("flags"),
            "修订稿C": rs.get("C"), "修订稿K": rs.get("K"), "修订稿D": rs.get("D"),
            "修订稿D_actual": rs.get("D_actual"), "修订稿R": rs.get("R"), "修订稿M": rs.get("M"),
            "修订稿S": rs.get("S"), "修订稿U": rs.get("U"),
            "修订稿C_e": rs.get("C_e"), "修订稿err": rs.get("err"), "修订稿flags": rs.get("flags"),
            "答案核验": rs.get("answer_ok"), "解析核验": rs.get("analysis_ok"),
            "修复判定": rs.get("fix_verified"), "修复依据": rs.get("fix_evidence"),
            "人工审核状态": r["human_review_status"],
            "审稿人": "", "人工意见": "", "人工改前": "", "人工改后": "",
            "决定": r["decision"],
            "pairs文件": os.path.basename(r["training_ref"]["pairs_path"]),
            "行号": r["training_ref"]["line_no"],
            "checkpoint": r["checkpoint"],
            "日期说明": r["date_note"],
            "原稿全文": r["rejected_text"],
            "修订稿全文": r["revision_text"],
        }
        out.append({k: cell(v) for k, v in row.items()})
    return out


def write_csv(rows, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def write_xlsx(rows, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "台账"
    cols = list(rows[0].keys())
    ws.append(cols)
    head_fill = PatternFill("solid", fgColor="1F3864")
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        ws.append([r[c] for c in cols])
    widths = {"pair_id": 12, "骨干": 9, "condition_id": 26, "原稿C_e": 40, "原稿err": 40,
              "修订稿C_e": 40, "修订稿err": 40, "修复依据": 40, "原稿全文": 60, "修订稿全文": 60,
              "知识点K": 26, "素养R": 22, "人工意见": 20}
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(c, 14)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.font = Font(size=9)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


if __name__ == "__main__":
    res = load_rescore()
    print("rescore rows loaded", len(res))
    for bb in ("qwen", "granite", "llama"):
        rows = build(bb, res)
        write_csv(rows, os.path.join(OUT, "台账_%s_1501.csv" % bb))
        write_xlsx(rows, os.path.join(OUT, "台账_%s_1501.xlsx" % bb))
        print(bb, len(rows), "cols", len(rows[0]))
