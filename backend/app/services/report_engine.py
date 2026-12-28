"""
Roadmap 35 A: what the report builder does after the SQL (the QueryBuilder part).

A definition may also have:

    "calc":    [{"key": "gap", "label": "Gap", "formula": "sum__paid_days - r__count", "decimals": 1}]
    "combine": {"how": "left", "definition": {<a second grouped definition>}}
               joined on the group values, position by position; its summaries become columns "r__<key>"
    "pivot":   {"column": "<a group key>"}     that group's values become columns (with 2 groups)
    "totals":  true                          a totals row (sums and counts; formulas worked out again)
    "chart":   {"type": "bar", "x": "department", "y": ["count"]}   kept for the screen

Formulas: numbers, column keys, + - * /, ( ), comparisons (> < >= <= = !=) and round(x[, n]), abs(x),
min(a, b), max(a, b), if(cond, a, b), days(from, to), pct(part, whole), coalesce(a, b). They are parsed
here into a small tree and worked out in Python: nothing from the client reaches SQL.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any

from fastapi import HTTPException

MAX_CALC = 10
MAX_PIVOT_VALUES = 60
FORMULA_MAX = 300
CHARTS = ("bar", "line", "pie", "number")
HOWS = ("left", "inner", "full")
FUNCS = {"round": (1, 2), "abs": (1, 1), "min": (2, 2), "max": (2, 2), "if": (3, 3), "days": (2, 2),
         "pct": (2, 2), "coalesce": (2, 2)}
MASK = "••••"
KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(>=|<=|!=|==|[-+*/(),<>=]))")


# ─────────────────────────────────────────────────────────────── formulas

class FormulaError(ValueError):
    pass


def _tokens(text: str) -> list[tuple[str, Any]]:
    out, pos, text = [], 0, text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError(f"Can't read the formula at “{text[pos:pos + 10].strip()}”")
        num, name, op = m.groups()
        out.append(("num", float(num)) if num else ("name", name) if name else ("op", "=" if op == "==" else op))
        pos = m.end()
    return out


def parse(text, names: set[str]):
    """The formula's tree; names are the columns it may use."""
    if not isinstance(text, str) or not text.strip():
        raise FormulaError("Write a formula")
    if len(text) > FORMULA_MAX:
        raise FormulaError(f"At most {FORMULA_MAX} characters")
    toks, i = _tokens(text), 0

    def peek(*ops):
        return i < len(toks) and toks[i][0] == "op" and toks[i][1] in ops

    def take(op):
        nonlocal i
        if not peek(op):
            raise FormulaError(f"Expected “{op}”")
        i += 1

    def primary():
        nonlocal i
        if i >= len(toks):
            raise FormulaError("The formula ends too early")
        kind, v = toks[i]
        if kind == "num":
            i += 1
            return ("num", v)
        if kind == "name":
            i += 1
            if peek("("):
                fn = v.lower()
                if fn not in FUNCS:
                    raise FormulaError(f"Unknown function “{v}”: use {', '.join(FUNCS)}")
                take("(")
                args = []
                if not peek(")"):
                    args.append(compare())
                    while peek(","):
                        take(",")
                        args.append(compare())
                take(")")
                lo, hi = FUNCS[fn]
                if not lo <= len(args) <= hi:
                    raise FormulaError(f"{fn}() takes {lo if lo == hi else f'{lo} or {hi}'} values")
                return ("fn", fn, args)
            if v not in names:
                raise FormulaError(f"Unknown column “{v}”")
            return ("col", v)
        if peek("("):
            take("(")
            e = compare()
            take(")")
            return e
        if peek("-"):
            i += 1
            return ("neg", primary())
        raise FormulaError(f"Unexpected “{v}”")

    def term():
        e = primary()
        while peek("*", "/"):
            op = toks[i][1]
            take(op)
            e = ("bin", op, e, primary())
        return e

    def arith():
        e = term()
        while peek("+", "-"):
            op = toks[i][1]
            take(op)
            e = ("bin", op, e, term())
        return e

    def compare():
        e = arith()
        if peek(">", "<", ">=", "<=", "=", "!="):
            op = toks[i][1]
            take(op)
            e = ("cmp", op, e, arith())
        return e

    tree = compare()
    if i != len(toks):
        raise FormulaError(f"Unexpected “{toks[i][1]}”")
    return tree


def refs(tree) -> set[str]:
    if tree[0] == "col":
        return {tree[1]}
    if tree[0] == "num":
        return set()
    if tree[0] == "neg":
        return refs(tree[1])
    if tree[0] == "fn":
        return set().union(*[refs(a) for a in tree[2]]) if tree[2] else set()
    return refs(tree[2]) | refs(tree[3])


def _num(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _day(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def evaluate(tree, row: dict):
    k = tree[0]
    if k == "num":
        return tree[1]
    if k == "col":
        return row.get(tree[1])
    if k == "neg":
        v = _num(evaluate(tree[1], row))
        return None if v is None else -v
    if k == "bin":
        a, b = _num(evaluate(tree[2], row)), _num(evaluate(tree[3], row))
        if a is None or b is None:
            return None
        op = tree[1]
        if op == "/":
            return None if b == 0 else a / b
        return a + b if op == "+" else a - b if op == "-" else a * b
    if k == "cmp":
        a, b = evaluate(tree[2], row), evaluate(tree[3], row)
        na, nb = _num(a), _num(b)
        if na is not None and nb is not None:
            a, b = na, nb
        if a is None or b is None:
            return tree[1] == "!=" and (a is None) != (b is None)
        try:
            return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b, "=": a == b, "!=": a != b}[tree[1]]
        except TypeError:
            return False
    fn, args = tree[1], tree[2]
    if fn == "if":
        c = evaluate(args[0], row)
        return evaluate(args[1] if (c not in (None, False, 0, 0.0, "")) else args[2], row)
    if fn == "coalesce":
        a = evaluate(args[0], row)
        return a if a is not None else evaluate(args[1], row)
    if fn == "days":
        a, b = _day(evaluate(args[0], row)), _day(evaluate(args[1], row))
        return None if a is None or b is None else float((b - a).days)
    vals = [_num(evaluate(a, row)) for a in args]
    if any(v is None for v in vals):
        return None
    if fn == "round":
        return round(vals[0], int(vals[1]) if len(vals) > 1 else 0)
    if fn == "abs":
        return abs(vals[0])
    if fn == "min":
        return min(vals)
    if fn == "max":
        return max(vals)
    return None if vals[1] == 0 else vals[0] * 100.0 / vals[1]     # pct


# ─────────────────────────────────────────────────────────────── the columns before the extras

def base_columns(rb, ds, out: dict) -> list[tuple]:
    """(key, label, type, aggregate fn or None) of the SQL part's columns, as execute() makes them."""
    cols: list[tuple] = []
    if out["group_by"] or out["aggregates"]:
        for g in out["group_by"]:
            f = ds.by_key[g["field"]]
            b = g.get("bucket")
            cols.append((rb.group_key(g), f"{f.label} ({b})" if b in ("month", "year") else f.label,
                         "text" if b in ("month", "year") else f.type, None))
        for a in out["aggregates"]:
            f = ds.by_key.get(a.get("field") or "")
            fn = a["fn"]
            if fn == "count":
                label = "Count" if f is None else f"Count of {f.label}"
            else:
                label = f"{rb.AGGREGATES[fn]} {f.label}"
            typ = f.type if fn in ("min", "max") else "number"
            cols.append((rb.agg_key(a), label, typ, fn))
    else:
        for k in out["fields"]:
            f = ds.by_key[k]
            cols.append((k, f.label, f.type, None))
    return cols


def _summable(key: str, typ: str, fn: str | None, grouped: bool) -> bool:
    if typ != "number":
        return False
    if grouped:
        return fn in ("count", "count_distinct", "sum")
    return not (key.endswith("_id") or key in ("year", "month", "rating", "proposed_rating", "final_rating"))


# ─────────────────────────────────────────────────────────────── validating the extras

def check(rb, definition: dict, ds, out: dict, errors: list) -> list[str]:
    """Normalise the extras into `out`; the extra column keys a sort may use."""
    base = ["definition"]
    cols = base_columns(rb, ds, out)
    grouped = bool(out["group_by"] or out["aggregates"])
    known = {k: (label, typ) for k, label, typ, _ in cols}
    extra_keys: list[str] = []

    comb = definition.get("combine")
    if comb not in (None, {}, False):
        loc = base + ["combine"]
        if not isinstance(comb, dict) or not isinstance(comb.get("definition"), dict):
            errors.append((loc, "Pick the second dataset to join"))
        elif not out["group_by"]:
            errors.append((loc, "Group the report first: the two parts are joined on their groups"))
        else:
            how = comb.get("how") or "left"
            right = {k: v for k, v in comb["definition"].items()
                     if k not in ("combine", "pivot", "calc", "totals", "chart")}
            try:
                rv = rb.validate(right)
            except HTTPException as err:
                detail: list = err.detail if isinstance(err.detail, list) else []
                for x in detail:
                    errors.append((loc + ["definition", *x["loc"][2:]], x["msg"]))
                rv = None
            if how not in HOWS:
                errors.append((loc + ["how"], "Keep all rows of the first part, only matches, or both"))
            if rv is not None:
                rds = rb.CATALOGUE[rv["dataset"]]
                rcols = base_columns(rb, rds, rv)
                if len(rv["group_by"]) != len(out["group_by"]):
                    errors.append((loc + ["definition", "group_by"],
                                   f"Group the second part by {len(out['group_by'])} field(s) too, in the same order"))
                else:
                    for i in range(len(out["group_by"])):
                        if cols[i][2] != rcols[i][2]:
                            errors.append((loc + ["definition", "group_by", i],
                                           f"“{rcols[i][1]}” can't be matched with “{cols[i][1]}”"))
                for k, label, typ, fn in rcols[len(rv["group_by"]):]:
                    rk = f"r__{k}"
                    known[rk] = (f"{rds.label}: {label}", typ)
                    extra_keys.append(rk)
                out["combine"] = {"how": how if how in HOWS else "left", "definition": rv}

    calcs = definition.get("calc") or []
    if not isinstance(calcs, list):
        errors.append((base + ["calc"], "Must be a list"))
        calcs = []
    if len(calcs) > MAX_CALC:
        errors.append((base + ["calc"], f"At most {MAX_CALC} formula columns"))
        calcs = calcs[:MAX_CALC]
    norm = []
    for i, c in enumerate(calcs):
        loc = base + ["calc", i]
        if not isinstance(c, dict):
            errors.append((loc, "Not a formula column"))
            continue
        key = c.get("key")
        label = (c.get("label") or "").strip() if isinstance(c.get("label"), str) else ""
        if not isinstance(key, str) or not KEY.match(key) or key.startswith("r__"):
            errors.append((loc + ["key"], "A short key: small letters, digits and _"))
            continue
        if key in known:
            errors.append((loc + ["key"], f"“{key}” is already a column"))
            continue
        if not 1 <= len(label) <= 60:
            errors.append((loc + ["label"], "Name the column (1 to 60 characters)"))
            continue
        try:
            parse(c.get("formula"), set(known))
        except FormulaError as e:
            errors.append((loc + ["formula"], str(e)))
            continue
        dec = c.get("decimals", 2)
        if isinstance(dec, bool) or not isinstance(dec, int) or not 0 <= dec <= 4:
            errors.append((loc + ["decimals"], "0 to 4 decimals"))
            continue
        norm.append({"key": key, "label": label, "formula": c["formula"].strip(), "decimals": dec})
        known[key] = (label, "number")
        extra_keys.append(key)
    if norm:
        out["calc"] = norm

    piv = definition.get("pivot")
    if piv not in (None, {}, False):
        loc = base + ["pivot"]
        gkeys = [rb.group_key(g) for g in out["group_by"]]
        if not isinstance(piv, dict) or piv.get("column") not in gkeys:
            errors.append((loc, "Pick one of the report's groups to spread across"))
        elif len(gkeys) < 2:
            errors.append((loc, "A pivot needs two groups: one down the side, one across"))
        elif out.get("combine"):
            errors.append((loc, "A pivot can't be used with a joined second dataset"))
        else:
            out["pivot"] = {"column": piv["column"]}

    if definition.get("totals") not in (None, False):
        if definition.get("totals") is not True:
            errors.append((base + ["totals"], "Yes or no"))
        else:
            out["totals"] = True

    ch = definition.get("chart")
    if ch not in (None, {}, False):
        loc = base + ["chart"]
        if not isinstance(ch, dict) or ch.get("type") not in CHARTS:
            errors.append((loc, "Pick a bar, line, pie or number chart"))
        else:
            ys = ch.get("y") or []
            x = ch.get("x")
            if not isinstance(ys, list) or len(ys) > 6 or any(y not in known for y in ys):
                errors.append((loc + ["y"], "Pick up to 6 of the report's columns to show"))
            elif ch["type"] != "number" and x not in known:
                errors.append((loc + ["x"], "Pick the column for the labels"))
            elif ch["type"] != "number" and not ys and not out.get("pivot"):
                errors.append((loc + ["y"], "Pick at least one number column"))
            else:
                out["chart"] = {"type": ch["type"], **({"x": x} if x in known else {}), "y": ys}
    _ = grouped
    return extra_keys


def needs_post(d: dict) -> bool:
    if any(d.get(k) for k in ("calc", "combine", "pivot", "totals")):
        return True
    if month_span(d) is not None:
        return True
    return any(s["field"].startswith("r__") for s in d.get("sort", []))


# ─────────────────────────────────────────────────────────────── §78: every month, 0 without rows

MAX_FILL_MONTHS = 120
FILL_OPS = ("relative", "between", "on")


def month_span(d: dict) -> tuple[int, str] | None:
    """(the group's position, its date field) of a report grouped by a month whose filters (all of them) fix a
    date range on that field: its months without rows are shown with 0."""
    filters = d.get("filters") or []
    if d.get("match", "all") != "all" and len(filters) > 1:
        return None
    for i, g in enumerate(d.get("group_by") or []):
        if g.get("bucket") == "month" and any(x.get("field") == g.get("field") and x.get("op") in FILL_OPS
                                              for x in filters):
            return i, g["field"]
    return None


def _months(a: date, b: date) -> list[str]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fill_months(rb, d: dict, columns: list, rows: list[list], today) -> list[list]:
    """The missing months (for each value of the other group), counts and totals 0, in the report's order."""
    span = month_span(d)
    if span is None:
        return rows
    pos, fld = span
    lo = hi = None
    for x in d["filters"]:
        if x["field"] != fld or x["op"] not in FILL_OPS:
            continue
        v = x.get("value")
        a, b = (rb.period(v, today) if x["op"] == "relative" else
                (date.fromisoformat(v[0]), date.fromisoformat(v[1])) if x["op"] == "between" else
                (date.fromisoformat(v), date.fromisoformat(v)))
        lo, hi = (a, b) if lo is None else (max(lo, a), min(hi, b))
    if lo is None or lo > hi:
        return rows
    months = _months(lo, hi)
    n = len(d["group_by"])
    if len(months) > MAX_FILL_MONTHS or len(columns) < n:
        return rows
    other = lambda r: tuple(r[j] for j in range(n) if j != pos)  # noqa: E731
    others = list(dict.fromkeys(other(r) for r in rows)) if n > 1 else [()]
    have = {(r[pos], other(r)) for r in rows}
    zero = []
    for c, a in zip(columns[n:], d["aggregates"]):
        zero.append((0 if c.decimals == 0 else 0.0) if a["fn"] in ("count", "count_distinct", "sum") else None)
    added = []
    for o in others:
        for mth in months:
            if (mth, o) not in have:
                line = list(o)
                line.insert(pos, mth)
                added.append(line + zero)
    if not added or len(rows) + len(added) > rb.ROW_CAP:
        return rows
    keys = [c.key for c in columns]
    out = _sort_rows(rows + added, keys, [{"field": keys[j], "dir": "asc"} for j in range(n)])
    return _sort_rows(out, keys, d["sort"]) if d.get("sort") else out


# ─────────────────────────────────────────────────────────────── running

def _sort_rows(rows: list[list], keys: list[str], sorts: list[dict]) -> list[list]:
    idx = {k: i for i, k in enumerate(keys)}
    for s in reversed(sorts):
        i = idx.get(s["field"])
        if i is None:
            continue
        desc = s["dir"] == "desc"
        present = [r for r in rows if r[i] is not None and r[i] != MASK]
        missing = [r for r in rows if r[i] is None or r[i] == MASK]
        try:
            present.sort(key=lambda r: r[i], reverse=desc)
        except TypeError:
            present.sort(key=lambda r: str(r[i]), reverse=desc)
        rows = present + missing
    return rows


def _norm_key(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip().lower()
    return v


def post(rb, db, viewer, d: dict, *, report=None, preview=False, today=None, aud=None):
    """Run the SQL part(s) in full, then join, work out the formulas, pivot, total, sort and cut."""
    ds = rb.CATALOGUE[d["dataset"]]
    grouped = bool(d["group_by"] or d["aggregates"])
    base_keys = [k for k, *_ in base_columns(rb, ds, d)]
    left_d = {k: v for k, v in d.items() if k not in ("calc", "combine", "pivot", "totals", "chart")}
    left_d["sort"] = [s for s in d["sort"] if s["field"] in base_keys]
    left_d["limit"] = None
    left = rb.execute_sql(db, viewer, left_d, report=report, preview=False, today=today, aud=aud)
    columns = list(left.columns)
    rows = [list(r) for r in left.rows]
    capped, masked = left.capped, list(left.masked)
    masked = [str(m) for m in masked]
    if not capped:
        rows = fill_months(rb, d, columns, rows, today)       # §78

    comb = d.get("combine")
    if comb:
        right = rb.execute_sql(db, viewer, comb["definition"], report=report, preview=False, today=today, aud=aud)
        rds = rb.CATALOGUE[comb["definition"]["dataset"]]
        n = len(d["group_by"])
        rcols = right.columns[n:]
        index: dict = {}
        for r in right.rows:
            index.setdefault(tuple(_norm_key(v) for v in r[:n]), r[n:])
        used, out_rows = set(), []
        for r in rows:
            k = tuple(_norm_key(v) for v in r[:n])
            got = index.get(k)
            if got is None and comb["how"] == "inner":
                continue
            used.add(k)
            out_rows.append(r + (list(got) if got is not None else [None] * len(rcols)))
        if comb["how"] == "full":
            for r in right.rows:
                k = tuple(_norm_key(v) for v in r[:n])
                if k not in used:
                    out_rows.append(list(r[:n]) + [None] * (len(columns) - n) + list(r[n:]))
        rows = out_rows
        columns += [rb.Column(f"r__{c.key}", f"{rds.label}: {c.label}", c.type, c.decimals) for c in rcols]
        capped = capped or right.capped

    keys = [c.key for c in columns]
    for c in d.get("calc", []):
        tree = parse(c["formula"], set(keys))
        need = refs(tree)
        vals = []
        numeric = {col.key for col in columns if col.type == "number"}
        for r in rows:
            row = dict(zip(keys, r))
            if any(k in numeric and isinstance(row.get(k), str) for k in need):     # a masked amount
                vals.append(MASK)
                continue
            v = evaluate(tree, row)
            v = (1.0 if v else 0.0) if isinstance(v, bool) else v
            vals.append(None if v is None else round(float(v), c["decimals"]) if isinstance(v, (int, float)) else v)
        for r, v in zip(rows, vals):
            r.append(v)
        columns.append(rb.Column(c["key"], c["label"], "number", c["decimals"]))
        keys.append(c["key"])
        if MASK in vals:
            masked.append(str(c["key"]))

    fns = {k: fn for k, _, _, fn in base_columns(rb, ds, d)}
    if comb:
        rds = rb.CATALOGUE[comb["definition"]["dataset"]]
        fns.update({f"r__{k}": fn for k, _, _, fn in base_columns(rb, rds, comb["definition"])})
    summable = {c.key: _summable(c.key, c.type, fns.get(c.key), grouped) for c in columns}
    for c in d.get("calc", []):
        summable[c["key"]] = False          # worked out again on the totals instead

    piv = d.get("pivot")
    if piv:
        gkeys = [rb.group_key(g) for g in d["group_by"]]
        pi = keys.index(piv["column"])
        row_idx = [keys.index(k) for k in gkeys if k != piv["column"]]
        val_idx = [i for i in range(len(keys)) if keys[i] not in gkeys]
        pvals = []
        for r in rows:
            if r[pi] not in pvals:
                pvals.append(r[pi])
        if len(pvals) > MAX_PIVOT_VALUES:
            raise HTTPException(422, [{"loc": ["body", "definition", "pivot"], "type": "value_error",
                                       "msg": f"{len(pvals)} different values to spread across (at most "
                                              f"{MAX_PIVOT_VALUES}): filter the report first"}])
        try:
            pvals.sort(key=lambda v: (v is None, v))
        except TypeError:
            pvals.sort(key=lambda v: (v is None, str(v)))
        table: dict = {}
        order = []
        for r in rows:
            rk = tuple(r[i] for i in row_idx)
            if rk not in table:
                table[rk] = {}
                order.append(rk)
            table[rk][r[pi]] = [r[i] for i in val_idx]
        single = len(val_idx) == 1
        new_cols = [columns[i] for i in row_idx]
        for pv in pvals:
            for j, vi in enumerate(val_idx):
                c = columns[vi]
                name = "—" if pv in (None, "") else str(pv)
                new_cols.append(rb.Column(f"p{len(new_cols)}__{c.key}", name if single else f"{name} · {c.label}",
                                          c.type, c.decimals))
        row_tot = d.get("totals")
        if row_tot:
            for vi in val_idx:
                c = columns[vi]
                if summable.get(c.key):
                    new_cols.append(rb.Column(f"total__{c.key}", "Total" if single else f"Total · {c.label}",
                                              "number", c.decimals))
        new_rows = []
        for rk in order:
            line = list(rk)
            for pv in pvals:
                got = table[rk].get(pv)
                line += got if got is not None else [None] * len(val_idx)
            if row_tot:
                for j, vi in enumerate(val_idx):
                    if summable.get(columns[vi].key):
                        nums = [_num(table[rk][pv][j]) for pv in pvals if pv in table[rk]]
                        line.append(round(sum(x for x in nums if x is not None), columns[vi].decimals))
            new_rows.append(line)
        new_summ = {}
        for n, c in enumerate(new_cols):
            if n < len(row_idx):
                new_summ[c.key] = False
            elif c.key.startswith("total__"):
                new_summ[c.key] = True
            else:
                new_summ[c.key] = bool(summable.get(c.key.split("__", 1)[1]))
        columns, rows, keys, summable = new_cols, new_rows, [c.key for c in new_cols], new_summ
        if d["sort"]:
            rows = _sort_rows(rows, keys, d["sort"])
    else:
        if d["sort"] and (comb or d.get("calc") or any(s["field"] not in base_keys for s in d["sort"])):
            rows = _sort_rows(rows, keys, d["sort"])

    totals = None
    if d.get("totals"):
        totals = []
        for i, c in enumerate(columns):
            if summable.get(c.key):
                nums = [_num(r[i]) for r in rows]
                totals.append(round(sum(x for x in nums if x is not None), c.decimals))
            else:
                totals.append(None)
        if not piv:
            tot_row = dict(zip(keys, totals))
            for c in d.get("calc", []):
                i = keys.index(c["key"])
                tree = parse(c["formula"], set(keys))
                if all(tot_row.get(k) is not None for k in refs(tree)):
                    v = evaluate(tree, tot_row)
                    totals[i] = None if v is None or isinstance(v, bool) else round(float(v), c["decimals"])
        if totals and totals[0] is None and columns[0].type == "text":
            totals[0] = "Total"

    limit = min(d.get("limit") or rb.ROW_CAP, rb.ROW_CAP)
    total = len(rows)
    rows = rows[:limit]
    if preview:
        rows = rows[:rb.PREVIEW_ROWS]
    for c in columns:
        c.masked = c.key in masked
    res = rb.Result(d["dataset"], columns, rows, total, limit, capped, sorted(set(masked)), grouped)
    res.totals = totals
    return res


# ─────────────────────────────────────────────────────────────── PDF

def pdf_bytes(rb, res, title: str, note: str) -> bytes:
    """A landscape table: the first columns that fit, then the rest on the next pages' table."""
    import os

    from app.core.langs import FONTS
    from app.services.payslip_pdf import FONT_DIR, ShapedPDF, _vera

    pdf = ShapedPDF(orientation="L", format="A4")
    regular, bold = _vera()
    pdf.add_font("vera", "", regular)
    pdf.add_font("vera", "B", bold)
    fallbacks = []
    for name in sorted({v[0] for v in FONTS.values()}):
        path = os.path.join(FONT_DIR, f"{name}-Regular.ttf")
        if os.path.exists(path):
            pdf.add_font(name, "", path)
            fallbacks.append(name)
    if fallbacks:
        pdf.set_fallback_fonts(fallbacks, exact_match=False)
    pdf.set_auto_page_break(True, margin=12)
    pdf.set_margins(10, 10, 10)
    width = 297 - 20
    cols = res.columns
    per_page = max(1, min(len(cols), 10))
    chunks = [list(range(i, min(i + per_page, len(cols)))) for i in range(0, len(cols), per_page)]
    if len(chunks) > 1:                            # keep the first column (the name / group) on every part
        chunks = [chunks[0]] + [[0] + c for c in chunks[1:]]
    rows = res.rows + ([res.totals] if getattr(res, "totals", None) else [])
    for part, idx in enumerate(chunks):
        pdf.add_page()
        pdf.set_font("vera", "B", 12)
        pdf.cell(0, 7, title[:120] + (f"  ({part + 1}/{len(chunks)})" if len(chunks) > 1 else ""),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("vera", "", 7)
        pdf.multi_cell(0, 4, note[:400], new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        w = width / len(idx)

        def head():
            pdf.set_font("vera", "B", 7)
            pdf.set_fill_color(235, 238, 243)
            for i in idx:
                pdf.cell(w, 6, str(cols[i].label)[:40], border=1, fill=True)
            pdf.ln()
            pdf.set_font("vera", "", 7)

        head()
        for n, r in enumerate(rows):
            if pdf.get_y() > 210 - 14:
                pdf.add_page()
                head()
            last = getattr(res, "totals", None) is not None and n == len(rows) - 1
            if last:
                pdf.set_font("vera", "B", 7)
            for i in idx:
                v = r[i] if i < len(r) else None
                txt = rb._cell(v, cols[i], True)
                txt = f"{txt:,.{cols[i].decimals}f}" if isinstance(txt, float) else str(txt)
                pdf.cell(w, 5, txt[:48], border=1, align="R" if cols[i].type == "number" else "L")
            pdf.ln()
    buf = io.BytesIO(pdf.output())
    return buf.getvalue()
