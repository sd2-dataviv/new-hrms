import io
import os
import re
from typing import Any

from jinja2 import Environment, FileSystemLoader, pass_context, select_autoescape
from xhtml2pdf import pisa

_TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates")
# Stage 3 security: autoescape. The letters carry names, designations and HR's notes;
# unescaped, a name like <img src=x onerror=...> ran script in the HR browser (the AI
# chat's document preview) and could pull files or URLs into the PDF (see html_to_pdf).
_jinja_env = Environment(loader=FileSystemLoader(_TEMPLATES_DIR), autoescape=select_autoescape(("html",)))


def _format_inr(value: Any) -> str:
    """Format a number with Indian digit grouping, e.g. 1234567.5 -> '12,34,567.50'."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return str(value) if value is not None else ""
    neg = n < 0
    intpart, dec = f"{abs(n):.2f}".split(".")
    if len(intpart) > 3:
        head, tail = intpart[:-3], intpart[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        intpart = f"{head},{tail}"
    return f"{'-' if neg else ''}{intpart}.{dec}"


THREE_DECIMALS = {"KWD", "OMR", "BHD"}      # Gulf currencies with 3 decimals (fils / baisa)


@pass_context
def _format_money(ctx, value: Any) -> str:
    """The document's currency (context "currency", Phase 6 A): Indian grouping
    for INR (12,34,567.50), else 1,234,567.50 (3 decimals for KWD / OMR / BHD)."""
    cur = (ctx.get("currency") or "INR").upper()
    if cur == "INR":
        return _format_inr(value)
    try:
        n = float(value)
    except (TypeError, ValueError):
        return str(value) if value is not None else ""
    return f"{n:,.{3 if cur in THREE_DECIMALS else 2}f}"


_jinja_env.filters["inr"] = _format_money      # every template's amounts follow the document's currency

TEMPLATE_MAP = {
    "offer_letter":                   "offer_letter.html",
    "appointment_letter":             "appointment_letter.html",
    "employment_verification_letter": "employment_verification_letter.html",
    "payslip":                        "payslip.html",
    "warning_letter":                 "warning_letter.html",
    "experience_letter":              "experience_letter.html",
    "promotion_letter":               "promotion_letter.html",
    "appraisal_letter":               "appraisal_letter.html",
    "relieving_letter":               "relieving_letter.html",
    "confirmation_letter":            "confirmation_letter.html",          # Phase 12
    "probation_extension_letter":     "probation_extension_letter.html",   # Phase 12
    "internship_certificate":         "internship_certificate.html",       # internships (§11)
    "internship_offer":               "internship_offer.html",             # an intern joiner's letter (§11)
    "salary_revision_letter":         "salary_revision_letter.html",       # Phase 15 D: a pay change
    "exit_acknowledgement_letter":    "exit_acknowledgement_letter.html",  # 69: a resignation approved
    "final_settlement_letter":        "final_settlement_letter.html",      # 69: the F&F approved
    "award_certificate":              "award_certificate.html",            # Phase 16 B: an award winner
    "regret_letter":                  "regret_letter.html",                # §70: an applicant not taken further
    "termination_letter":             "termination_letter.html",           # §77: termination / not confirmed
    "labour_office_notice":           "labour_office_notice.html",         # §77: redundancy (HR files it)
    "retirement_statement":           "retirement_statement.html",         # §77: what a retiree receives
    "leaving_tax_statement":          "leaving_tax_statement.html",        # §77: India, the year to the last day
    "p45":                            "p45.html",                          # §79: Jamaica, the year to the last day
    "nis_contribution_letter":        "nis_contribution_letter.html",      # §79: Jamaica, a retiree's NIS by year
    "pension_exit_notice":            "pension_exit_notice.html",          # §80: to the pension administrator
    "fixed_asset_notice":             "fixed_asset_notice.html",           # §80: the assets returned, for Finance
    "counselling_information":        "counselling_information.html",      # §80: a redundancy's support information
}


def render_html(document_type: str, context: dict[str, Any]) -> str:
    if document_type not in TEMPLATE_MAP:
        raise ValueError(f"Unknown document type: {document_type}")
    template = _jinja_env.get_template(TEMPLATE_MAP[document_type])
    return template.render(**context)


# Returned for every resource a letter names: xhtml2pdf otherwise fetches http(s) URLs
# (server-side requests to the internal network / cloud metadata) and reads any local
# file named in <img src> / <link href> into the PDF. Only inline data: URIs are kept.
_NOTHING = "data:text/plain;base64,"


def _no_external_resources(uri, rel):
    if str(uri or "").strip().lower().startswith("data:"):
        return None                     # inline: nothing is fetched
    return _NOTHING


def html_to_pdf(html: str) -> bytes:
    buf = io.BytesIO()
    result = pisa.CreatePDF(io.StringIO(html), dest=buf, link_callback=_no_external_resources)
    if result.err:
        raise ValueError(f"PDF generation failed: {result.err}")
    return buf.getvalue()


def generate_document(document_type: str, context: dict[str, Any]) -> bytes:
    return html_to_pdf(render_html(document_type, context))
