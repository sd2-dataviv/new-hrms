"""Plans (limits, modules, prices) and the tax on an invoice: GST in India, VAT in the Gulf.
Prices are starting values (minor units); CP_PLANS_FILE (JSON, the same shape) replaces them."""
from __future__ import annotations

import json
import os

MODULES = ("payroll", "hiring", "learning", "gate", "field", "ai")
COUNTRIES = {"IN": "India", "AE": "United Arab Emirates", "SA": "Saudi Arabia", "QA": "Qatar", "KW": "Kuwait",
             "OM": "Oman", "BH": "Bahrain"}
CURRENCY = {"IN": "INR", "AE": "AED"}          # the other Gulf countries are invoiced in USD
GULF = ("AE", "SA", "QA", "KW", "OM", "BH")
VAT = {"AE": 5, "SA": 15, "OM": 5, "BH": 10, "QA": 0, "KW": 0}
GST = 18
YEARLY_MONTHS = 10                              # a year costs ten months

PLANS = {
    "trial": {"label": "Trial", "max_employees": 25, "modules": dict.fromkeys(MODULES, True), "price": {}},
    "starter": {"label": "Starter", "max_employees": 50,
                "modules": {"payroll": True, "hiring": False, "learning": False, "gate": True, "field": False, "ai": False},
                "price": {"INR": 499900, "AED": 24900, "USD": 6900}},
    "growth": {"label": "Growth", "max_employees": 200,
               "modules": {"payroll": True, "hiring": True, "learning": True, "gate": True, "field": True, "ai": False},
               "price": {"INR": 1499900, "AED": 74900, "USD": 19900}},
    "enterprise": {"label": "Enterprise", "max_employees": 1000, "modules": dict.fromkeys(MODULES, True),
                   "price": {"INR": 3999900, "AED": 199900, "USD": 54900}},
}

_file = os.environ.get("CP_PLANS_FILE", "").strip()
if _file:
    with open(_file, encoding="utf-8") as fh:
        PLANS = json.load(fh)


def currency_of(country: str) -> str:
    return CURRENCY.get(country, "USD")


def payment_of(country: str) -> str:
    return "bank_transfer" if country in GULF else "razorpay"


def price(code: str, period: str, currency: str) -> int:
    monthly = PLANS[code]["price"].get(currency)
    if monthly is None:
        raise KeyError(f"no {currency} price for {code}")
    return monthly * (YEARLY_MONTHS if period == "yearly" else 1)


def paid_plans(currency: str) -> list[dict]:
    return [{"code": c, "label": p["label"], "max_employees": p["max_employees"], "modules": p["modules"],
             "currency": currency, "monthly": p["price"][currency] / 100,
             "yearly": p["price"][currency] * YEARLY_MONTHS / 100}
            for c, p in PLANS.items() if p.get("price", {}).get(currency)]


def tax(country: str, region: str | None, seller_state: str, subtotal: int, gulf_vat: str = "charge") -> dict:
    """{label, lines: [{name, rate, amount}], tax} in minor units. India: CGST + SGST in the seller's state,
    IGST elsewhere. Gulf: the country's VAT (or reverse charge, CP_GULF_VAT=reverse_charge)."""
    lines = []
    if country == "IN":
        if (region or "").strip().upper() == (seller_state or "").strip().upper():
            half = round(subtotal * GST / 200)
            lines = [{"name": "CGST", "rate": GST / 2, "amount": half}, {"name": "SGST", "rate": GST / 2, "amount": half}]
        else:
            lines = [{"name": "IGST", "rate": GST, "amount": round(subtotal * GST / 100)}]
        label = "GST"
    else:
        rate = VAT.get(country, 0)
        if gulf_vat == "reverse_charge":
            lines = [{"name": "VAT (reverse charge)", "rate": 0, "amount": 0}]
        else:
            lines = [{"name": "VAT", "rate": rate, "amount": round(subtotal * rate / 100)}]
        label = "VAT"
    return {"label": label, "lines": lines, "tax": sum(x["amount"] for x in lines)}


def plan_payload(code: str, state: str, notice: str | None = None, trial_ends=None, period_end=None) -> dict:
    p = PLANS[code]
    return {"plan": code, "label": p["label"], "max_employees": p["max_employees"], "modules": dict(p["modules"]),
            "state": state, "notice": notice,
            "trial_ends": trial_ends.isoformat() + "Z" if trial_ends else None,
            "period_end": period_end.isoformat() + "Z" if period_end else None}
