"""
§78 B: a bank statement read into entries. Amounts are Decimals (never floats).

  detect(file_name, data)               csv / xlsx / mt940 / camt053 (else StatementError)
  parse(file_name, data, columns=None)  Parsed: format, the account it names, currency, period, balances, entries
  quantize(amount, currency)            to the currency's places (3 for the Kuwaiti and Bahraini dinar, Omani rial)

A bank's CSV / XLSX export: the header row is found among the first rows by the usual headers of Indian and Gulf
banks (date, value date, narration / particulars, reference / UTR / cheque no., withdrawal / debit, deposit / credit,
or one amount with a Dr / Cr column, balance); the account, currency and period come from the lines above it when
given. A company's saved column map ({field: its header in the file}) is tried first. When no header is found the
error carries the cells of the row that looks most like one, for the column map.
MT940: :25: the account, :60F: / :62F: the balances, each :61: line with its :86: text. camt.053: defusedxml.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.services import bulk_import
from app.services.gulf_payroll import money_dp

MAX_ENTRIES = 20_000
HEADER_ROWS = 60
FIELDS = ("date", "value_date", "narration", "reference", "debit", "credit", "amount", "dr_cr", "balance")
ALIASES = {
    "date": ("date", "txndate", "transactiondate", "trandate", "transdate", "postdate", "postingdate", "bookingdate",
             "dateoftransaction", "txnposteddate", "transactionposteddate", "entrydate", "trndate"),
    "value_date": ("valuedate", "valuedt", "valuedte", "valdate", "valuedated", "valuedateddate"),
    "narration": ("narration", "description", "particulars", "transactiondetails", "transactionremarks", "remarks",
                  "details", "transactiondescription", "transactionparticulars", "naration", "desc", "narrative"),
    "reference": ("chqrefno", "chqrefnumber", "refnochequeno", "refchequeno", "chequerefno", "refno", "chequeno",
                  "chequenumber", "chqno", "reference", "referenceno", "referencenumber", "utr", "utrno", "utrnumber",
                  "transactionid", "tranid", "txnid", "instrumentno", "chqnorefno", "bankreference", "chequeref"),
    "debit": ("debit", "debits", "withdrawal", "withdrawals", "withdrawalamt", "withdrawalamount", "debitamount",
              "debitamt", "dr", "dramount", "dramt", "withdrawaldr", "paidout", "moneyout"),
    "credit": ("credit", "credits", "deposit", "deposits", "depositamt", "depositamount", "creditamount", "creditamt",
               "cr", "cramount", "cramt", "depositcr", "paidin", "moneyin"),
    "amount": ("amount", "transactionamount", "txnamount", "amt", "tranamount"),
    "dr_cr": ("drcr", "crdr", "debitcredit", "creditdebit", "drcrindicator", "crdrindicator", "creditdebitindicator",
              "dc", "cd"),
    "balance": ("balance", "closingbalance", "runningbalance", "balanceamt", "availablebalance", "bal"),
}
_BY_ALIAS = {a: f for f, names in ALIASES.items() for a in names}
_CURRENCY_TAIL = re.compile(r"^(.*?)(inr|aed|sar|qar|kwd|omr|bhd|usd|eur|gbp|rs)$")
DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%Y/%m/%d",
                "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %b %y", "%d/%b/%Y", "%d/%b/%y", "%d %B %Y", "%d-%B-%Y",
                "%b %d, %Y", "%d%b%Y", "%Y%m%d")


class StatementError(ValueError):
    """The file can't be read as a statement. code: statement_unreadable / statement_columns (headers: the cells of
    the row that looks most like a header)."""

    def __init__(self, message: str, code: str = "statement_unreadable", headers: list[str] | None = None):
        super().__init__(message)
        self.code, self.headers = code, headers


@dataclass
class Entry:
    value_date: date
    direction: str                  # debit / credit
    amount: Decimal                 # more than 0
    reference: str = ""
    narration: str = ""
    balance: Decimal | None = None


@dataclass
class Parsed:
    format: str
    account: str = ""               # as the file names it ("" when it does not)
    currency: str = ""
    period_from: date | None = None
    period_to: date | None = None
    opening: Decimal | None = None
    closing: Decimal | None = None
    entries: list[Entry] = field(default_factory=list)


def quantize(amount: Decimal, currency: str | None) -> Decimal:
    return amount.quantize(Decimal(1).scaleb(-money_dp(currency)), rounding=ROUND_HALF_UP)


def detect(file_name: str, data: bytes) -> str:
    name = (file_name or "").lower()
    head = data[:20_000].lstrip(b"\xef\xbb\xbf").lstrip()
    if name.endswith(".xml") or head.startswith(b"<"):
        if b"BkToCstmrStmt" in data[:400_000]:
            return "camt053"
        raise StatementError("This XML file is not a camt.053 bank statement")
    if name.endswith((".xlsx", ".xlsm")):
        return "xlsx"
    if name.endswith(".xls"):
        raise StatementError("An old Excel file (.xls): open it and save it as .xlsx or .csv, then upload that")
    text = head.decode("latin-1")
    if re.search(r"(^|\n)\s*:20:", text) and re.search(r":(61|60F|60M|25):", text):
        return "mt940"
    if name.endswith((".csv", ".txt", ".tsv")):
        return "csv"
    raise StatementError("Upload the statement as CSV, XLSX, MT940 (.sta / .txt) or camt.053 (.xml)")


def parse(file_name: str, data: bytes, columns: dict | None = None) -> Parsed:
    fmt = detect(file_name, data)
    if fmt == "camt053":
        out = _camt(data)
    elif fmt == "mt940":
        out = _mt940(data.decode("utf-8-sig", errors="replace"))
    else:
        out = _table(file_name, data, fmt, columns)
    if not out.entries:
        raise StatementError("No transactions were found in this statement")
    if len(out.entries) > MAX_ENTRIES:
        raise StatementError(f"{len(out.entries)} transactions: at most {MAX_ENTRIES} in one file (split it)")
    days = [e.value_date for e in out.entries]
    out.period_from = out.period_from or min(days)
    out.period_to = out.period_to or max(days)
    out.currency = (out.currency or "").upper()[:3]
    return out


# ─────────────────────────────────────────────────────────────── values

def to_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 20_000 < v < 80_000:
        return date(1899, 12, 30) + timedelta(days=int(v))            # an Excel day number
    s = " ".join(str(v or "").split())
    if not s:
        return None
    s = re.split(r"[ T]\d{1,2}:\d{2}", s)[0].strip()                    # a time after the date
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def to_amount(v) -> tuple[Decimal | None, str | None]:
    """(signed amount, "dr" / "cr" when the cell says so): '1,23,456.78', '(1,234.50)', '-12.5', '1,234.50 Dr'."""
    if v is None or isinstance(v, bool):
        return None, None
    if isinstance(v, (int, Decimal)):
        return Decimal(v), None
    if isinstance(v, float):
        return Decimal(repr(v)), None
    s = " ".join(str(v).split())
    mark = None
    m = re.search(r"\s*\b(dr|cr)\.?$", s, re.I)
    if m:
        mark, s = m.group(1).lower(), s[:m.start()]
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    s = re.sub(r"[A-Za-z₹$€£\s]", "", s).replace(",", "")
    if s.endswith("-"):
        neg, s = not neg, s[:-1]
    if s[:1] in ("-", "+"):
        neg, s = (not neg) if s[0] == "-" else neg, s[1:]
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", s or ""):
        return None, mark
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None, mark
    return (-d if neg else d), mark


def _text(v) -> str:
    return " ".join(bulk_import._s(v).split())


def _norm(h) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())


def _field_of(cell) -> tuple[str | None, str | None]:
    """(field, currency) of a header cell: 'Withdrawal Amount (INR )' -> ('debit', 'INR')."""
    n = _norm(cell)
    if not n:
        return None, None
    if n in _BY_ALIAS:
        return _BY_ALIAS[n], None
    m = _CURRENCY_TAIL.match(n)
    if m and m.group(1) in _BY_ALIAS:
        cur = m.group(2).upper()
        return _BY_ALIAS[m.group(1)], (None if cur == "RS" else cur)
    return None, None


# ─────────────────────────────────────────────────────────────── a bank's CSV / XLSX export

def _delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()][:30]
    counts = {d: sum(ln.count(d) for ln in lines) for d in (",", "\t", ";", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _usable(found: dict) -> bool:
    return bool(("date" in found or "value_date" in found) and (("debit" in found and "credit" in found)
                                                               or "amount" in found))


def _header(rows: list, columns: dict | None) -> tuple[int | None, dict, str]:
    """(header row number, {field: column index}, currency named in a header) or (None, {}, "")."""
    if columns:
        wanted = {f: _norm(h) for f, h in columns.items() if f in FIELDS and _norm(h)}
        for n, r in rows[:HEADER_ROWS]:
            cells = [_norm(c) for c in r]
            found = {f: cells.index(h) for f, h in wanted.items() if h in cells}
            if len(found) == len(wanted) and _usable(found):
                return n, found, ""
    for n, r in rows[:HEADER_ROWS]:
        found, cur = {}, ""
        for i, c in enumerate(r):
            f, c_cur = _field_of(c)
            if f and f not in found:
                found[f] = i
                cur = cur or (c_cur or "")
        if _usable(found):
            return n, found, cur
    return None, {}, ""


def _guess_headers(rows: list) -> list[str]:
    """The cells of the row that looks most like a header: the most short text cells (not numbers or dates)."""
    best, score = [], 0
    for _, r in rows[:HEADER_ROWS]:
        cells = [_text(c) for c in r]
        words = [c for c in cells if c and len(c) <= 60 and to_amount(c)[0] is None and to_date(c) is None]
        if len(words) > score:
            best, score = words, len(words)
    return best[:40]


def _preamble(rows: list) -> dict:
    """The account, currency and period the lines above the table name."""
    out: dict = {}
    for _, r in rows:
        cells = [_text(c) for c in r]
        for i, c in enumerate(cells):
            m = re.match(r"^(?:account|a/c|acct\.?)\s*(?:no\.?|number|num|#)\s*[:.\-]?\s*(.*)$", c, re.I) or \
                re.match(r"^iban\s*[:.\-]?\s*(.*)$", c, re.I)
            if m and "account" not in out:
                value = m.group(1).strip() or next((x for x in cells[i + 1:] if x), "")
                value = re.sub(r"[^A-Za-z0-9*]", "", value)
                if len(re.sub(r"\D", "", value)) >= 4:
                    out["account"] = value[:40]
            m = re.match(r"^currency\s*[:.\-]?\s*([A-Za-z]{3})?\s*$", c, re.I)
            if m and "currency" not in out:
                value = m.group(1) or next((x for x in cells[i + 1:] if x), "")
                if re.fullmatch(r"[A-Za-z]{3}", value or ""):
                    out["currency"] = value.upper()
        line = " ".join(x for x in cells if x)
        m = re.search(r"(?:from|period)\D{0,12}?(\d{1,2}[-/. ]\w{2,9}[-/. ]\d{2,4})\s*(?:to|till|-)\W{0,4}"
                      r"(\d{1,2}[-/. ]\w{2,9}[-/. ]\d{2,4})", line, re.I)
        if m and "period" not in out:
            a, b = to_date(m.group(1)), to_date(m.group(2))
            if a and b and a <= b:
                out["period"] = (a, b)
    return out


def _table(file_name: str, data: bytes, fmt: str, columns: dict | None) -> Parsed:
    try:
        if fmt == "xlsx":
            rows = bulk_import.sheet_rows(file_name, data)
        else:
            delim = _delimiter(data[:20_000].decode("utf-8-sig", errors="replace"))
            rows = bulk_import.sheet_rows("statement.csv", data, delim)
    except bulk_import.ImportError_ as e:
        raise StatementError(str(e)) from None
    at, col, cur = _header(rows, columns)
    if at is None:
        raise StatementError("The statement's columns were not found: choose them (date, narration, reference, debit "
                             "and credit, or one amount) once for this company's bank", "statement_columns",
                             _guess_headers(rows))
    pre = _preamble([(n, r) for n, r in rows if n < at])

    def cell(r, f):
        i = col.get(f)
        return r[i] if i is not None and i < len(r) else None
    entries = []
    for n, r in rows:
        if n <= at:
            continue
        day = to_date(cell(r, "value_date")) or to_date(cell(r, "date"))
        if day is None:
            continue
        ref, text = _text(cell(r, "reference"))[:120], _text(cell(r, "narration"))[:500]
        bal = to_amount(cell(r, "balance"))
        balance = (-bal[0] if bal[1] == "dr" and bal[0] is not None else bal[0])
        found = []
        if "debit" in col and "credit" in col:
            d, c = to_amount(cell(r, "debit"))[0], to_amount(cell(r, "credit"))[0]
            if d:
                found.append(("debit", abs(d)))
            if c:
                found.append(("credit", abs(c)))
        else:
            a, mark = to_amount(cell(r, "amount"))
            if a:
                ind = _norm(cell(r, "dr_cr"))
                way = ("debit" if ind == "d" or ind.startswith(("dr", "debit", "withdraw")) else
                       "credit" if ind == "c" or ind.startswith(("cr", "credit", "deposit")) else
                       "debit" if mark == "dr" or (mark is None and a < 0) else "credit")
                found.append((way, abs(a)))
        for way, amount in found:
            entries.append(Entry(day, way, amount, ref, text, balance))
    out = Parsed(fmt, account=pre.get("account", ""), currency=cur or pre.get("currency", ""), entries=entries)
    if pre.get("period"):
        out.period_from, out.period_to = pre["period"]
    ordered = entries if not entries or entries[0].value_date <= entries[-1].value_date else entries[::-1]
    if ordered and ordered[0].balance is not None and ordered[-1].balance is not None:
        first = ordered[0]
        out.opening = first.balance + (first.amount if first.direction == "debit" else -first.amount)
        out.closing = ordered[-1].balance
    return out


# ─────────────────────────────────────────────────────────────── MT940

_L61 = re.compile(r"^(\d{6})(\d{4})?(RC|RD|C|D)([A-Z])?(\d+,\d*|\d+)([A-Z][A-Z0-9]{3})?(.*)$", re.S)
_BAL = re.compile(r"^([CD])(\d{6})([A-Z]{3})(\d+,?\d*)")


def _swift_date(s: str) -> date | None:
    try:
        return datetime.strptime(s, "%y%m%d").date()
    except ValueError:
        return None


def _swift_amount(s: str) -> Decimal:
    return Decimal(s.replace(",", ".").rstrip(".") or "0")


def _mt940(text: str) -> Parsed:
    text = re.sub(r"\{[1-35]:[^{}]*(\{[^{}]*\}[^{}]*)*\}", "\n", text).replace("{4:", "\n").replace("-}", "\n")
    tags: list[list[str]] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^:(\d\d[A-Z]?):(.*)$", line)
        if m:
            tags.append([m.group(1), m.group(2)])
        elif tags and line.strip() and line.strip() != "-":
            tags[-1][1] += "\n" + line.strip()
    out = Parsed("mt940")
    last: Entry | None = None
    for tag, value in tags:
        if tag == "25" and not out.account:
            out.account = value.split("\n")[0].strip()[:40]
        elif tag in ("60F", "60M", "62F", "62M"):
            m = _BAL.match(value.strip())
            if not m:
                continue
            amount = _swift_amount(m.group(4)) * (-1 if m.group(1) == "D" else 1)
            out.currency = out.currency or m.group(3)
            if tag.startswith("60") and out.opening is None:
                out.opening, out.period_from = amount, _swift_date(m.group(2))
            elif tag.startswith("62"):
                out.closing, out.period_to = amount, _swift_date(m.group(2))
        elif tag == "61":
            m = _L61.match(value.strip())
            day = _swift_date(m.group(1)) if m else None
            if not m or day is None:
                raise StatementError(f"An MT940 :61: line can't be read: {value[:40]}")
            mark = m.group(3)
            way = "debit" if mark in ("D", "RC") else "credit"
            rest = m.group(7).split("\n")
            own, _, bank = rest[0].partition("//")
            refs = [x.strip() for x in (own, bank) if x.strip() and x.strip().upper() != "NONREF"]
            last = Entry(day, way, _swift_amount(m.group(5)), " ".join(refs)[:120], " ".join(rest[1:]).strip()[:500])
            out.entries.append(last)
        elif tag == "86" and last is not None:
            words = " ".join(re.sub(r"\?\d\d", " ", value).split())
            last.narration = (f"{last.narration} {words}".strip())[:500]
            last = None
    return out


# ─────────────────────────────────────────────────────────────── camt.053 (ISO 20022)

def _local(tag) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _all(el, path: str) -> list:
    cur = [el]
    for part in path.split("/"):
        cur = [x for c in cur for x in c if _local(x.tag) == part]
        if not cur:
            return []
    return cur


def _one(el, path: str) -> str:
    found = _all(el, path)
    return (found[0].text or "").strip() if found else ""


def _dec(s: str) -> Decimal:
    try:
        return Decimal((s or "").strip())
    except InvalidOperation:
        raise StatementError(f"An amount in the camt.053 file can't be read: {s[:20]}") from None


def _camt(data: bytes) -> Parsed:
    from defusedxml import ElementTree as DET
    try:
        root = DET.fromstring(data)
    except Exception:  # noqa: BLE001 - defusedxml refuses entities and bad XML alike
        raise StatementError("This XML file can't be read (it must be a camt.053 statement)") from None
    stmts = [x for x in root.iter() if _local(x.tag) == "Stmt"]
    if not stmts:
        raise StatementError("No statement in this camt.053 file")
    out = Parsed("camt053")
    for st in stmts:
        out.account = out.account or (_one(st, "Acct/Id/IBAN") or _one(st, "Acct/Id/Othr/Id"))[:40]
        out.currency = out.currency or _one(st, "Acct/Ccy")
        frm, to = to_date(_one(st, "FrToDt/FrDtTm")[:10]), to_date(_one(st, "FrToDt/ToDtTm")[:10])
        out.period_from = min(x for x in (out.period_from, frm) if x) if (out.period_from or frm) else None
        out.period_to = max(x for x in (out.period_to, to) if x) if (out.period_to or to) else None
        for bal in _all(st, "Bal"):
            code = _one(bal, "Tp/CdOrPrtry/Cd")
            amt = _all(bal, "Amt")
            if not amt:
                continue
            v = _dec(amt[0].text) * (-1 if _one(bal, "CdtDbtInd") == "DBIT" else 1)
            out.currency = out.currency or (amt[0].get("Ccy") or "")
            if code in ("OPBD", "PRCD") and out.opening is None:
                out.opening = v
            elif code == "CLBD":
                out.closing = v
        for n in _all(st, "Ntry"):
            amt = _all(n, "Amt")
            day = to_date((_one(n, "ValDt/Dt") or _one(n, "ValDt/DtTm") or _one(n, "BookgDt/Dt")
                           or _one(n, "BookgDt/DtTm"))[:10])
            if not amt or day is None:
                continue
            way = "debit" if _one(n, "CdtDbtInd") == "DBIT" else "credit"
            if _one(n, "RvslInd").lower() == "true":
                way = "credit" if way == "debit" else "debit"
            refs, words = [], [_one(n, "AddtlNtryInf")]
            for tx in _all(n, "NtryDtls/TxDtls"):
                refs += [_one(tx, f"Refs/{k}") for k in ("EndToEndId", "InstrId", "TxId", "UETR")]
                words += [x.text or "" for x in _all(tx, "RmtInf/Ustrd")]
                words += [_one(tx, p) for p in ("RltdPties/Cdtr/Nm", "RltdPties/Cdtr/Pty/Nm", "RltdPties/Dbtr/Nm",
                                                "RltdPties/Dbtr/Pty/Nm", "RltdPties/CdtrAcct/Id/IBAN",
                                                "RltdPties/CdtrAcct/Id/Othr/Id", "AddtlTxInf")]
            refs += [_one(n, "AcctSvcrRef"), _one(n, "NtryRef")]
            refs = list(dict.fromkeys(r for r in refs if r and r.upper() != "NOTPROVIDED"))
            out.entries.append(Entry(day, way, abs(_dec(amt[0].text)), " ".join(refs)[:120],
                                     " ".join(" ".join(w for w in words if w).split())[:500]))
    return out
