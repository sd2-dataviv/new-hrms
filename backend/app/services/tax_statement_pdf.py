"""Phase 14 E: the yearly tax statement as a PDF (the Form 16 Part B figures, for information:
the official Form 16 is downloaded from TRACES). English; amounts as "Rs." (the core font has no ₹)."""
from fpdf import FPDF


def _rs(x) -> str:
    return f"Rs. {float(x or 0):,.2f}"


def build(st: dict, company: str, address: str = "") -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, company[:80], align="C", new_x="LMARGIN", new_y="NEXT")
    if address:                                           # the legal entity's own address
        pdf.set_font("Helvetica", "", 8)
        text = " ".join(str(address).split())[:240].encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(0, 4, text, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, f"Annual salary and tax statement (for information), year {st['fy']}", align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "I", 8)
    form = "Form 130" if int(str(st["fy"])[:4]) >= 2026 else "Form 16"      # 26 C: Income-tax Act 2025
    pdf.cell(0, 5, f"Not the TDS certificate: {form} is issued from TRACES (see My Tax).", align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    e = st["employee"]

    def row(k, v, bold=False):
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        pdf.cell(110, 6.5, str(k)[:70], border="B")
        pdf.cell(0, 6.5, str(v), border="B", align="R", new_x="LMARGIN", new_y="NEXT")

    for k, v in (("Name", e["name"]), ("Employee code", e.get("employee_code") or "-"), ("PAN", e.get("pan") or "not on file"),
                 ("Designation", e.get("designation") or "-"), ("Tax regime", "New" if st["regime"] == "new" else "Old")):
        row(k, v)
    pdf.ln(4)
    row("Salary paid (gross, finalised payslips)", _rs(st["gross"]), True)
    if st["previous_employer_income"]:
        row("Salary from the previous employer", _rs(st["previous_employer_income"]))
    row("Standard deduction", "- " + _rs(st["standard_deduction"]))
    for line in st["deductions"]:
        row(f"{line['label']}" + (f" (limit {_rs(line['limit'])})" if line.get("limit") else ""), "- " + _rs(line["counted"]))
    row("Taxable income", _rs(st["taxable"]), True)
    row("Tax on it (with rebate, surcharge and cess)", _rs(st["tax"]), True)
    row("TDS deducted by us", _rs(st["tds"]))
    if st["previous_employer_tds"]:
        row("TDS by the previous employer", _rs(st["previous_employer_tds"]))
    bal = st["balance"]
    row("Still to pay" if bal > 0.5 else ("Paid in excess (claim it in your return)" if bal < -0.5 else "Balance"),
        _rs(abs(bal)), True)
    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Month by month", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for m in st["months"]:
        pdf.cell(60, 5.5, m["month"] + (" (previous payroll)" if m.get("previous_payroll") else ""), border="B")
        pdf.cell(60, 5.5, _rs(m["gross"]), border="B", align="R")
        pdf.cell(0, 5.5, "TDS " + _rs(m["tds"]), border="B", align="R", new_x="LMARGIN", new_y="NEXT")
    if not st["months"]:
        pdf.cell(0, 6, "No finalised payslips in this year yet.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
