"""
Stage 3 documents: realistic-looking but fictional files (PDF invoices, tickets, receipts photos, ID specimens,
tax proofs, screenshots, a feed banner). Every business named here is made up; every ID card says SPECIMEN.
"""
from __future__ import annotations

import math
import random
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

R = random.Random(3003)
FONTS = Path(r"C:\Windows\Fonts")
TEST_NOTE = "Demo / test data for the HRMS test stack. Fictional business: not a real document."


def _font(name: str, size: int):
    for f in (name, "arial.ttf"):
        try:
            return ImageFont.truetype(str(FONTS / f), size)
        except OSError:
            continue
    return ImageFont.load_default()


def inr(x: float, cur: str = "INR") -> str:
    return (f"Rs. {x:,.2f}" if cur == "INR" else f"{cur} {x:,.2f}")


def words(n: float) -> str:
    ones = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen " \
           "Seventeen Eighteen Nineteen".split()
    tens = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()

    def two(x):
        return ones[x] if x < 20 else tens[x // 10] + ("" if x % 10 == 0 else " " + ones[x % 10])

    def three(x):
        return (ones[x // 100] + " Hundred" + (" " + two(x % 100) if x % 100 else "")) if x >= 100 else two(x)
    x = int(round(n))
    if x == 0:
        return "Zero"
    parts = []
    for div, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        if x >= div:
            parts.append(f"{three(x // div) if div != 10_000_000 else two(x // div)} {name}")
            x %= div
    if x:
        parts.append(three(x))
    return " ".join(parts)


# ─────────────────────────────────────────────────────────────── PDFs

def _header(c, title: str, seller: dict, y0: float, accent=colors.HexColor("#1f4e79")):
    w, h = A4
    c.setFillColor(accent)
    c.rect(0, h - 28 * mm, w, 28 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(15 * mm, h - 13 * mm, seller["name"])
    c.setFont("Helvetica", 8.5)
    c.drawString(15 * mm, h - 19 * mm, seller.get("address", ""))
    line = "  |  ".join(x for x in (seller.get("gstin") and f"GSTIN {seller['gstin']}", seller.get("pan") and
                                    f"PAN {seller['pan']}", seller.get("phone"), seller.get("email")) if x)
    c.drawString(15 * mm, h - 24 * mm, line)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(w - 15 * mm, h - 38 * mm, title)
    return h - 44 * mm


def _footer(c, extra: str = ""):
    w, _ = A4
    c.setFont("Helvetica-Oblique", 7)
    c.setFillColor(colors.grey)
    c.drawString(15 * mm, 10 * mm, TEST_NOTE + (" " + extra if extra else ""))
    c.setFillColor(colors.black)


def _table(c, x, y, cols, widths, rows, bold_last=False, size=8.5):
    c.setFont("Helvetica-Bold", size)
    c.setFillColor(colors.HexColor("#e8eef5"))
    c.rect(x, y - 5 * mm, sum(widths), 6.5 * mm, stroke=0, fill=1)
    c.setFillColor(colors.black)
    cx = x
    for col, wd in zip(cols, widths):
        c.drawString(cx + 1.5 * mm, y - 3 * mm, col)
        cx += wd
    y -= 6.5 * mm
    for i, r in enumerate(rows):
        c.setFont("Helvetica-Bold" if bold_last and i == len(rows) - 1 else "Helvetica", size)
        cx = x
        for j, (val, wd) in enumerate(zip(r, widths)):
            s = str(val)
            if j and isinstance(val, str) and (val[:1].isdigit() or val.startswith(("Rs", "AED"))) and j >= len(r) - 3:
                c.drawRightString(cx + wd - 1.5 * mm, y - 3.5 * mm, s)
            else:
                c.drawString(cx + 1.5 * mm, y - 3.5 * mm, s[:int(wd / mm / 1.6)])
            cx += wd
        c.setStrokeColor(colors.HexColor("#cccccc"))
        c.line(x, y - 5.5 * mm, x + sum(widths), y - 5.5 * mm)
        y -= 6 * mm
    return y


def tax_invoice(path: Path, seller: dict, buyer: dict, number: str, day: date, lines: list[tuple], gst_rate: float,
                inter_state: bool = False, period: str = "", note: str = "") -> dict:
    """lines: (description, sac/hsn, qty, rate). Returns {taxable, gst, total}."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"Tax invoice {number}")
    c.setAuthor(seller["name"])
    w, h = A4
    y = _header(c, "TAX INVOICE", seller, 0)
    c.setFont("Helvetica", 9)
    c.drawString(15 * mm, y, f"Invoice no.: {number}")
    c.drawString(15 * mm, y - 5 * mm, f"Invoice date: {day:%d %b %Y}")
    if period:
        c.drawString(15 * mm, y - 10 * mm, f"Service period: {period}")
    c.drawString(15 * mm, y - 15 * mm, f"Place of supply: {buyer.get('state', 'Maharashtra (27)')}")
    c.setFont("Helvetica-Bold", 9)
    c.drawString(110 * mm, y, "Bill to")
    c.setFont("Helvetica", 9)
    for i, t in enumerate([buyer["name"], *buyer["address"].split("\n"), f"GSTIN {buyer['gstin']}"]):
        c.drawString(110 * mm, y - (5 + 4.5 * i) * mm, t)
    y -= 32 * mm
    rows, taxable = [], 0.0
    for i, (desc, sac, qty, rate) in enumerate(lines, 1):
        amt = round(qty * rate, 2)
        taxable += amt
        rows.append((i, desc, sac, f"{qty:g}", f"{rate:,.2f}", f"{amt:,.2f}"))
    y = _table(c, 15 * mm, y, ["#", "Description", "SAC/HSN", "Qty", "Rate", "Amount"],
               [8 * mm, 88 * mm, 20 * mm, 14 * mm, 22 * mm, 28 * mm], rows)
    gst = round(taxable * gst_rate / 100, 2)
    total = round(taxable + gst, 2)
    tax_rows = [("Taxable value", f"{taxable:,.2f}")]
    if inter_state:
        tax_rows.append((f"IGST @ {gst_rate:g} %", f"{gst:,.2f}"))
    else:
        tax_rows += [(f"CGST @ {gst_rate / 2:g} %", f"{gst / 2:,.2f}"), (f"SGST @ {gst_rate / 2:g} %", f"{gst - round(gst / 2, 2):,.2f}")]
    tax_rows.append(("Invoice total", f"{total:,.2f}"))
    y -= 4 * mm
    for i, (k, v) in enumerate(tax_rows):
        c.setFont("Helvetica-Bold" if i == len(tax_rows) - 1 else "Helvetica", 9.5)
        c.drawString(120 * mm, y, k)
        c.drawRightString(w - 15 * mm, y, v)
        y -= 5.5 * mm
    c.setFont("Helvetica-Oblique", 8.5)
    c.drawString(15 * mm, y - 2 * mm, f"Amount in words: Rupees {words(total)} only")
    y -= 12 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(15 * mm, y, "Bank details for payment")
    c.setFont("Helvetica", 9)
    c.drawString(15 * mm, y - 5 * mm, f"{seller.get('bank_name', '')}  A/c {seller.get('bank_account', '')}  IFSC {seller.get('bank_ifsc', '')}")
    c.drawString(15 * mm, y - 10 * mm, "TDS, if any, to be deducted as per the Income-tax Act; please share Form 16A every quarter.")
    if note:
        c.drawString(15 * mm, y - 15 * mm, note)
    c.drawRightString(w - 15 * mm, y - 25 * mm, f"For {seller['name']}")
    c.setFont("Helvetica-Oblique", 9)
    c.drawRightString(w - 15 * mm, y - 38 * mm, "Authorised signatory")
    _footer(c)
    c.showPage()
    c.save()
    return {"taxable": round(taxable, 2), "gst": gst, "total": total}


def e_ticket(path: Path, kind: str, passenger: str, frm: str, to: str, day: date, dep: str, arr: str, ref: str,
             fare: float, carrier: str, number: str, klass: str, extra: list[str] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"E-ticket {ref}")
    w, h = A4
    y = _header(c, "ELECTRONIC RESERVATION SLIP" if kind == "train" else "E-TICKET / ITINERARY",
                {"name": carrier, "address": "Booking made online. Carry a photo ID while travelling.",
                 "phone": "Helpline 1800-000-0000 (demo)"}, 0, colors.HexColor("#7a1f1f" if kind == "train" else "#0b5394"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, f"{'PNR' if kind == 'train' else 'Booking ref'}: {ref}")
    c.drawRightString(w - 15 * mm, y, f"{'Train' if kind == 'train' else 'Flight'} {number}")
    y -= 10 * mm
    c.setFont("Helvetica-Bold", 20)
    c.drawString(15 * mm, y, frm)
    c.drawCentredString(w / 2, y, "→")
    c.drawRightString(w - 15 * mm, y, to)
    c.setFont("Helvetica", 9.5)
    c.drawString(15 * mm, y - 6 * mm, f"Departs {day:%a %d %b %Y} {dep}")
    c.drawRightString(w - 15 * mm, y - 6 * mm, f"Arrives {arr}")
    y -= 18 * mm
    y = _table(c, 15 * mm, y, ["Passenger", "Age", "Class", "Status", "Seat"], [70 * mm, 15 * mm, 35 * mm, 30 * mm, 30 * mm],
               [(passenger, R.randint(26, 52), klass, "CNF", f"{R.choice('ABCDEF') if kind != 'train' else 'B'}{R.randint(1, 30)}")])
    y -= 6 * mm
    base = round(fare / 1.05, 2)
    rows = [("Base fare", f"{base:,.2f}"), ("Taxes and fees", f"{fare - base:,.2f}"), ("Total paid", f"{fare:,.2f}")]
    for i, (k, v) in enumerate(rows):
        c.setFont("Helvetica-Bold" if i == 2 else "Helvetica", 10)
        c.drawString(120 * mm, y, k)
        c.drawRightString(w - 15 * mm, y, "Rs. " + v)
        y -= 6 * mm
    c.setFont("Helvetica", 8.5)
    for i, t in enumerate(["Paid by UPI. This is a computer-generated ticket.", *extra]):
        c.drawString(15 * mm, y - 6 * mm - i * 4.5 * mm, t)
    _footer(c)
    c.showPage()
    c.save()


def hotel_bill(path: Path, hotel: dict, guest: str, company: str, checkin: date, nights: int, rate: float,
               extras: list[tuple], number: str) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"Hotel bill {number}")
    w, _ = A4
    y = _header(c, "GUEST FOLIO / TAX INVOICE", hotel, 0, colors.HexColor("#38761d"))
    c.setFont("Helvetica", 9)
    for i, t in enumerate([f"Folio no.: {number}", f"Guest: {guest}", f"Company: {company}",
                           f"Check-in: {checkin:%d %b %Y} 14:10   Check-out: {checkin.toordinal() and date.fromordinal(checkin.toordinal() + nights):%d %b %Y} 10:45",
                           f"Room: {R.randint(201, 518)} (Executive)"]):
        c.drawString(15 * mm, y - i * 5 * mm, t)
    y -= 30 * mm
    rows, total = [], 0.0
    for n in range(nights):
        d = date.fromordinal(checkin.toordinal() + n)
        rows.append((f"{d:%d %b}", "Room tariff", "996311", f"{rate:,.2f}"))
        total += rate
    for d, desc, amt in extras:
        rows.append((f"{d:%d %b}", desc, "996331", f"{amt:,.2f}"))
        total += amt
    gst = round(total * 0.12, 2)
    rows += [("", "CGST 6 %", "", f"{gst / 2:,.2f}"), ("", "SGST 6 %", "", f"{gst / 2:,.2f}"),
             ("", "Total", "", f"{total + gst:,.2f}")]
    _table(c, 15 * mm, y, ["Date", "Particulars", "SAC", "Amount (Rs.)"], [25 * mm, 95 * mm, 25 * mm, 35 * mm], rows,
           bold_last=True)
    _footer(c)
    c.showPage()
    c.save()
    return round(total + gst, 2)


def simple_letter_pdf(path: Path, title: str, org: dict, body: list[str], table: tuple | None = None,
                      sign: str = "") -> None:
    """Rent receipts, insurance premium receipts, statements."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(title)
    w, _ = A4
    y = _header(c, title, org, 0, colors.HexColor("#5b3a8a"))
    c.setFont("Helvetica", 9.5)
    for t in body:
        c.drawString(15 * mm, y, t)
        y -= 5.5 * mm
    if table:
        y = _table(c, 15 * mm, y - 3 * mm, table[0], table[1], table[2], bold_last=True)
    if sign:
        c.setFont("Helvetica-Oblique", 9.5)
        c.drawRightString(w - 15 * mm, y - 15 * mm, sign)
        c.setStrokeColor(colors.HexColor("#999999"))
        c.rect(w - 45 * mm, y - 12 * mm, 22 * mm, 18 * mm)
        c.setFont("Helvetica", 6.5)
        c.drawCentredString(w - 34 * mm, y - 2 * mm, "REVENUE")
        c.drawCentredString(w - 34 * mm, y - 6 * mm, "STAMP Re 1")
    _footer(c)
    c.showPage()
    c.save()


# ─────────────────────────────────────────────────────────────── photos and images

def _photo(img: Image.Image, angle: float | None = None, bg=(92, 84, 74)) -> Image.Image:
    """Make a clean render look photographed: on a table, slightly turned, a little blur, noise and shade."""
    angle = R.uniform(-4, 4) if angle is None else angle
    pad = 70
    canvas_ = Image.new("RGB", (img.width + pad * 2, img.height + pad * 2), bg)
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 120))
    canvas_.paste((40, 36, 32), (pad + 8, pad + 10, pad + 8 + img.width, pad + 10 + img.height))
    canvas_ = canvas_.filter(ImageFilter.GaussianBlur(6))
    canvas_.paste(img, (pad, pad))
    del shadow
    canvas_ = canvas_.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=bg)
    px = canvas_.load()
    w, h = canvas_.size
    for _ in range(w * h // 25):
        x, y = R.randrange(w), R.randrange(h)
        r, g, b = px[x, y]
        n = R.randint(-14, 14)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    shade = Image.new("L", canvas_.size, 0)
    sd = ImageDraw.Draw(shade)
    for i in range(0, w, 4):
        sd.line([(i, 0), (i, h)], fill=int(40 * (i / w)))
    canvas_ = Image.composite(Image.new("RGB", canvas_.size, (0, 0, 0)), canvas_, shade.point(lambda v: v // 2))
    return canvas_.filter(ImageFilter.GaussianBlur(0.6))


def receipt_photo(path: Path, shop: str, address: list[str], lines: list[tuple], currency: str, day: date,
                  time_: str, bill_no: str, footer: list[str] = (), tax_label: str = "", tax_rate: float = 0.0,
                  paid_by: str = "CARD") -> float:
    """A thermal-printer receipt photographed on a table. lines: (item, qty, rate). Returns the total."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = _font("consola.ttf", 19)
    fb = _font("consolab.ttf", 22)
    width, lh = 420, 26
    sub = round(sum(q * r for _, q, r in lines), 2)
    tax = round(sub * tax_rate / 100, 2)
    total = round(sub + tax, 2)
    text = [(fb, shop.upper(), "c")] + [(f, a, "c") for a in address] + [(f, "-" * 34, "l")]
    text += [(f, f"Bill: {bill_no}", "l"), (f, f"Date: {day:%d/%m/%Y}  {time_}", "l"), (f, "-" * 34, "l")]
    for item, q, r in lines:
        text.append((f, item[:34], "l"))
        text.append((f, f"  {q:g} x {r:,.2f}".ljust(20) + f"{q * r:>12,.2f}", "l"))
    text.append((f, "-" * 34, "l"))
    if tax_rate:
        text.append((f, "Subtotal".ljust(20) + f"{sub:>12,.2f}", "l"))
        text.append((f, f"{tax_label} {tax_rate:g}%".ljust(20) + f"{tax:>12,.2f}", "l"))
    text.append((fb, f"TOTAL {currency}".ljust(16) + f"{total:>12,.2f}", "l"))
    text.append((f, f"Paid by {paid_by}", "l"))
    text += [(f, "-" * 34, "l")] + [(f, t, "c") for t in footer] + [(f, "** TEST DATA - DEMO **", "c")]
    h = 40 + lh * len(text) + 30
    img = Image.new("RGB", (width, h), (250, 249, 244))
    d = ImageDraw.Draw(img)
    y = 25
    for font, t, align in text:
        tw = d.textlength(t, font=font)
        x = (width - tw) / 2 if align == "c" else 18
        d.text((x, y), t, font=font, fill=(R.randint(30, 60),) * 3)
        y += lh
    for x in range(0, width, 14):                         # the torn edge
        d.polygon([(x, h), (x + 7, h - 8), (x + 14, h)], fill=(92, 84, 74))
    out = _photo(img)
    out.save(path, quality=86) if path.suffix.lower() in (".jpg", ".jpeg") else out.save(path)
    return total


def id_specimen(path: Path, kind: str, name: str, number: str, dob: str, gender: str = "", extra: list[str] = (),
                issued: str = "", expiry: str = "", country: str = "INDIA") -> None:
    """A scanned-looking identity card with clearly fake data and a SPECIMEN stamp (no emblems, no real layout)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 856, 540
    tint = {"aadhaar": (255, 247, 230), "pan": (225, 238, 250), "passport": (232, 236, 246), "emirates": (232, 246, 240),
            "visa": (246, 238, 228), "licence": (240, 240, 232)}.get(kind, (240, 240, 240))
    title = {"aadhaar": "UNIQUE ID CARD (Aadhaar-style)  -  SPECIMEN", "pan": "PERMANENT ACCOUNT NUMBER CARD (PAN-style)",
             "passport": f"PASSPORT  -  {country}", "emirates": "RESIDENT IDENTITY CARD (Emirates ID-style)",
             "visa": "RESIDENCE VISA / ENTRY PERMIT (style)", "licence": "LICENCE / CERTIFICATE"}.get(kind, "IDENTITY CARD")
    img = Image.new("RGB", (W, H), tint)
    d = ImageDraw.Draw(img)
    for i in range(0, W, 6):                               # guilloche-ish background lines
        d.line([(i, 0), (i + 120 * math.sin(i / 40), H)], fill=tuple(max(0, c - 14) for c in tint), width=1)
    d.rectangle([0, 0, W, 70], fill=(40, 70, 120))
    d.text((24, 20), title, font=_font("arialbd.ttf", 26), fill="white")
    d.rectangle([30, 100, 230, 340], fill=(205, 210, 215), outline=(120, 120, 120), width=2)
    d.ellipse([85, 135, 175, 225], fill=(160, 165, 172))       # the photo silhouette
    d.pieslice([60, 225, 200, 365], 180, 360, fill=(160, 165, 172))
    d.text((70, 345), "PHOTO", font=_font("arial.ttf", 16), fill=(90, 90, 90))
    fl, fv = _font("arial.ttf", 18), _font("arialbd.ttf", 24)
    rows = [("Name", name), ("Date of birth", dob)] + ([("Gender", gender)] if gender else []) + \
        [(k, v) for k, v in (x.split(": ", 1) for x in extra)]
    if issued:
        rows.append(("Issued", issued))
    if expiry:
        rows.append(("Valid until", expiry))
    y = 100
    for k, v in rows:
        d.text((260, y), k, font=fl, fill=(70, 70, 70))
        d.text((260, y + 20), v, font=fv, fill=(20, 20, 20))
        y += 54
    d.text((30, H - 80), number, font=_font("consolab.ttf", 40), fill=(20, 20, 20))
    d.text((30, H - 30), "FICTIONAL TEST DATA - NOT A GOVERNMENT DOCUMENT", font=_font("arialbd.ttf", 16), fill=(170, 0, 0))
    stamp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sf = _font("arialbd.ttf", 120)
    sd.text((W / 2, H / 2), "SPECIMEN", font=sf, fill=(200, 0, 0, 110), anchor="mm")
    stamp = stamp.rotate(22, resample=Image.BICUBIC)
    img = Image.alpha_composite(img.convert("RGBA"), stamp).convert("RGB")
    sheet = Image.new("RGB", (W + 160, H + 200), (246, 246, 242))       # scanned on an A4 glass
    sheet.paste(img, (80, 90))
    sheet = sheet.rotate(R.uniform(-1.5, 1.5), resample=Image.BICUBIC, fillcolor=(246, 246, 242))
    px = sheet.load()
    for _ in range(sheet.width * sheet.height // 30):
        x, y = R.randrange(sheet.width), R.randrange(sheet.height)
        r, g, b = px[x, y]
        n = R.randint(-10, 10)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    sheet = sheet.filter(ImageFilter.GaussianBlur(0.7))
    sheet.save(path, quality=88) if path.suffix.lower() in (".jpg", ".jpeg") else sheet.save(path)


def screenshot(path: Path, title: str, rows: list[tuple], note: str = "", highlight: int | None = None,
               bar=(31, 78, 121)) -> None:
    """A phone / desktop screenshot of a page (payslip, PF passbook, leave balance)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    W = 720
    H = 160 + 46 * len(rows) + (80 if note else 30)
    img = Image.new("RGB", (W, H), (248, 249, 251))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 40], fill=(20, 20, 20))
    d.text((16, 10), "9:41", font=_font("arialbd.ttf", 18), fill="white")
    d.text((W - 90, 10), "4G  87%", font=_font("arial.ttf", 16), fill="white")
    d.rectangle([0, 40, W, 110], fill=bar)
    d.text((24, 60), title, font=_font("arialbd.ttf", 26), fill="white")
    y = 130
    for i, (k, v) in enumerate(rows):
        if highlight == i:
            d.rectangle([12, y - 6, W - 12, y + 34], outline=(220, 30, 30), width=4)
        d.text((28, y), k, font=_font("arial.ttf", 20), fill=(80, 80, 80))
        d.text((W - 28, y), v, font=_font("arialbd.ttf", 20), fill=(20, 20, 20), anchor="ra")
        d.line([(24, y + 38), (W - 24, y + 38)], fill=(225, 225, 225))
        y += 46
    if note:
        d.text((24, y + 10), note, font=_font("ariali.ttf", 17), fill=(150, 30, 30))
    img.save(path)


def error_photo(path: Path, lines: list[str]) -> None:
    """A phone photo of a laptop screen showing an error."""
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 900, 560
    scr = Image.new("RGB", (W, H), (0, 90, 170))
    d = ImageDraw.Draw(scr)
    d.text((60, 60), ":(", font=_font("arial.ttf", 110), fill="white")
    y = 220
    for t in lines:
        d.text((60, y), t, font=_font("arial.ttf", 26), fill="white")
        y += 40
    d.text((60, H - 50), "Demo photo - test data", font=_font("arial.ttf", 18), fill=(200, 220, 255))
    frame = Image.new("RGB", (W + 60, H + 60), (25, 25, 25))
    frame.paste(scr, (30, 30))
    out = _photo(frame, angle=R.uniform(-6, 6), bg=(60, 58, 55))
    for i in range(0, out.height, 3):                      # moire from the screen
        ImageDraw.Draw(out).line([(0, i), (out.width, i)], fill=(0, 0, 0), width=1) if i % 9 == 0 else None
    out.save(path, quality=84)


def cheque_specimen(path: Path, bank: str, ifsc: str, account: str, name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 1000, 460
    img = Image.new("RGB", (W, H), (236, 244, 250))
    d = ImageDraw.Draw(img)
    d.text((30, 25), bank, font=_font("arialbd.ttf", 30), fill=(10, 50, 110))
    d.text((30, 65), f"IFSC: {ifsc}   Branch: Demo branch", font=_font("arial.ttf", 18), fill=(40, 40, 40))
    d.text((W - 260, 30), "Date  _ _ / _ _ / _ _ _ _", font=_font("arial.ttf", 20), fill=(40, 40, 40))
    d.text((30, 140), "Pay ____________________________________________", font=_font("arial.ttf", 22), fill=(60, 60, 60))
    d.text((30, 190), "Rupees _________________________________________", font=_font("arial.ttf", 22), fill=(60, 60, 60))
    d.text((30, 260), f"A/c No. {account}", font=_font("consolab.ttf", 26), fill=(20, 20, 20))
    d.text((W - 330, 330), name, font=_font("arialbd.ttf", 20), fill=(20, 20, 20))
    d.text((30, H - 50), "⑈000000⑈ 000000000⑆ 000000⑈ 31   (specimen)", font=_font("consola.ttf", 22), fill=(30, 30, 30))
    d.line([(60, 400), (W - 60, 60)], fill=(30, 30, 30), width=5)
    d.line([(100, 400), (W - 20, 60)], fill=(30, 30, 30), width=5)
    d.text((W / 2 - 120, H / 2 - 10), "CANCELLED", font=_font("arialbd.ttf", 54), fill=(170, 20, 20))
    d.text((30, H - 20), "FICTIONAL TEST DATA", font=_font("arial.ttf", 14), fill=(170, 0, 0))
    _photo(img, angle=1.5, bg=(120, 110, 95)).save(path, quality=86)


def passbook_photo(path: Path, title: str, holder: str, account: str, rows: list[tuple]) -> None:
    """A passbook page photo (PPF deposits): rows (date, particulars, deposit, balance)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    W = 900
    H = 210 + 40 * len(rows)
    img = Image.new("RGB", (W, H), (252, 250, 240))
    d = ImageDraw.Draw(img)
    d.text((30, 20), title, font=_font("arialbd.ttf", 26), fill=(20, 60, 20))
    d.text((30, 60), f"Account holder: {holder}    A/c: {account}", font=_font("arial.ttf", 19), fill=(30, 30, 30))
    hdr = ["Date", "Particulars", "Deposit", "Balance"]
    xs = [30, 190, 560, 730]
    for x, t in zip(xs, hdr):
        d.text((x, 120), t, font=_font("arialbd.ttf", 19), fill=(30, 30, 30))
    d.line([(20, 150), (W - 20, 150)], fill=(90, 90, 90), width=2)
    y = 165
    for r in rows:
        for x, t in zip(xs, r):
            d.text((x, y), str(t), font=_font("consola.ttf", 19), fill=(25, 25, 80))
        y += 40
    d.text((30, H - 30), "FICTIONAL TEST DATA", font=_font("arial.ttf", 14), fill=(170, 0, 0))
    _photo(img, bg=(110, 96, 80)).save(path, quality=86)


def banner(path: Path, title: str, sub: str, lines: list[str]) -> None:
    """The feed photo: a safety-week poster with a simple illustration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), (255, 193, 7))
    d = ImageDraw.Draw(img)
    for i in range(-H, W, 60):                             # hazard stripes at the bottom
        d.polygon([(i, H), (i + 30, H), (i + 30 + 60, H - 60), (i + 60, H - 60)], fill=(20, 20, 20))
    d.rectangle([0, 0, W, 120], fill=(20, 20, 20))
    d.text((40, 28), title, font=_font("arialbd.ttf", 58), fill=(255, 193, 7))
    d.text((40, 150), sub, font=_font("arialbd.ttf", 34), fill=(20, 20, 20))
    y = 220
    for t in lines:
        d.ellipse([44, y + 10, 62, y + 28], fill=(200, 30, 30))
        d.text((80, y), t, font=_font("arial.ttf", 32), fill=(20, 20, 20))
        y += 58
    cx, cy = 980, 330                                       # a hard hat
    d.pieslice([cx - 150, cy - 140, cx + 150, cy + 160], 180, 360, fill=(255, 255, 255), outline=(20, 20, 20), width=6)
    d.rectangle([cx - 190, cy + 5, cx + 190, cy + 35], fill=(255, 255, 255), outline=(20, 20, 20), width=6)
    d.rectangle([cx - 18, cy - 140, cx + 18, cy + 5], fill=(230, 230, 230), outline=(20, 20, 20), width=4)
    d.text((W - 330, H - 110), "Shreeji Auto Components (demo)", font=_font("arial.ttf", 22), fill=(20, 20, 20))
    img.save(path)
