"""
Phase 17 C: field-level security. One rule, used everywhere a sensitive field leaves the server:
the employee API, the statutory / bank details, Excel exports, the vault and the report builder (17 D).

CONTRACT (used by the report builder):
    SENSITIVE                                   the field names below
    can_see(db, viewer, field, subject_id=None) may this viewer see this field of this person?
    mask(field, value)                          the masked text ("••••1234" / "••••"), or None for no value
    apply(db, viewer, subject_id, data)         a copy of `data` (a dict) with the hidden fields masked

The sensitive fields (real column names; aliases kept for callers):
    pay        monthly_salary, pay_rate                          (employees)
    bank       bank_account, iban, bank_ifsc                     (employee_statutory)
    tax ids    pan, uan, esic_ip, pf_number                      (employee_statutory)
    personal   date_of_birth, address, emergency_contact, phone  (employees; "phone_personal" = phone)
               id_number (the vault's document number: passport, Emirates ID, Iqama ...),
               aadhaar (alias of an Aadhaar document's number), wps_person_id (labour card / Iqama no.)

Who sees what:
    the person themselves        everything of their own
    full HR, auditor             everything
    HR assistant                 personal fields only (not pay, bank or tax ids)
    payroll officer              everything (pay, bank, tax ids, and the personal fields payroll needs)
    managers                     the phone of their direct reports; nothing else
    colleagues                   none of it; the phone only when the person shows it in the directory

§66 phase 6: ID numbers and accounts (ID_FIELDS) are masked on every screen for everyone but the person; the full
value comes only through reveal(), for full HR, payroll, the auditor or a custom role with "See Full ID Numbers"
(sens_full_ids), and every reveal is audited (who, whose, which fields, when). Files keep the full values.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.permissions import has_switch, hr_role_of

PAY_FIELDS = frozenset({"monthly_salary", "pay_rate"})
BANK_FIELDS = frozenset({"bank_account", "iban", "bank_ifsc"})
TAX_ID_FIELDS = frozenset({"pan", "uan", "esic_ip", "pf_number", "trn", "nis_number"})   # §79: Jamaica too
PERSONAL_FIELDS = frozenset({"date_of_birth", "gender", "address", "emergency_contact", "phone", "phone_personal",
                             "id_number", "aadhaar", "wps_person_id"})
SENSITIVE = PAY_FIELDS | BANK_FIELDS | TAX_ID_FIELDS | PERSONAL_FIELDS
_SWITCH_OF = {**{f: "sens_pay" for f in PAY_FIELDS}, **{f: "sens_bank" for f in BANK_FIELDS},
              **{f: "sens_tax" for f in TAX_ID_FIELDS}, **{f: "sens_personal" for f in PERSONAL_FIELDS}}

DOTS = "••••"
_KEEP_LAST4 = BANK_FIELDS | TAX_ID_FIELDS | frozenset({"id_number", "aadhaar", "wps_person_id", "phone",
                                                       "phone_personal"})
ID_FIELDS = TAX_ID_FIELDS | frozenset({"bank_account", "iban", "id_number", "wps_person_id"})
REVEAL_SWITCH = "sens_full_ids"
REVEAL_ROLES = ("full", "auditor", "payroll")


def manager_sees_phone(viewer, emp) -> bool:
    """Company policy: a manager sees the phone of their direct reports (one level, as is_manager_of)."""
    return bool(viewer is not None and emp is not None and getattr(viewer, "role", None) in ("manager", "admin")
                and emp.reporting_manager_id == getattr(viewer, "id", None))


def _shows_phone(db: Session | None, subject_id: int | None, viewer=None) -> bool:
    if db is None or subject_id is None:
        return False
    from app.models.employee import Employee
    emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == subject_id).first()
    return bool(emp and emp.is_active and (emp.directory_show_phone or manager_sees_phone(viewer, emp)))


def can_see(db: Session | None, viewer, field: str, subject_id: int | None = None) -> bool:
    """May `viewer` see `field` of the person `subject_id` (None: no one in particular, the role decides)?"""
    if field not in SENSITIVE:
        return True
    if viewer is None:
        return False
    if subject_id is not None and subject_id == getattr(viewer, "id", None):
        return True
    r = hr_role_of(viewer)
    if r in ("full", "auditor", "payroll"):
        return True
    if r == "assistant":
        return field in PERSONAL_FIELDS
    if r == "custom":                                  # 28 K: the role's sensitive-field switches
        return has_switch(viewer, _SWITCH_OF[field])
    # managers and everyone else: nothing sensitive of anyone else (as today: managers never see pay);
    # the phone: shown in the directory by the person, or to their own manager
    if field in ("phone", "phone_personal"):
        return _shows_phone(db, subject_id, viewer)
    return False


def sees_restricted(viewer) -> bool:
    """Phase 5: restricted documents (a police record, a medical report): full HR, or a custom role with the switch."""
    r = hr_role_of(viewer)
    return r == "full" or (r == "custom" and has_switch(viewer, "sens_restricted"))


def sees_all(viewer) -> bool:
    """The viewer sees every sensitive field of everyone (full HR, auditor, payroll, a custom role with all
    four switches): nothing to mask."""
    if viewer is None:
        return False
    r = hr_role_of(viewer)
    return r in ("full", "auditor", "payroll") or (
        r == "custom" and all(has_switch(viewer, k) for k in ("sens_pay", "sens_bank", "sens_tax", "sens_personal")))


def mask(field: str, value) -> str | None:
    """The masked form: the last 4 kept for accounts, ids and phones ("••••1234"), "••••" for amounts,
    dates of birth (never even the day and month) and addresses. None stays None."""
    if value is None:
        return None
    if isinstance(value, str) and value == "":
        return ""
    if field in _KEEP_LAST4 and isinstance(value, (str, int)):
        s = str(value).strip()
        return DOTS + s[-4:] if len(s) > 4 else DOTS
    return DOTS


def is_masked(value) -> bool:
    return isinstance(value, str) and value.startswith(DOTS)


def looks_masked(value) -> bool:
    """A value sent back from a masked screen ("••••1234" or "••••••1234"): keep the stored one."""
    return isinstance(value, str) and "•" in value


def may_reveal(db: Session | None, viewer, field: str, subject_id: int | None = None) -> bool:
    if viewer is None:
        return False
    if subject_id is not None and subject_id == getattr(viewer, "id", None):
        return True
    r = hr_role_of(viewer)
    if r in REVEAL_ROLES:
        return True
    return r == "custom" and has_switch(viewer, REVEAL_SWITCH) and (field not in SENSITIVE
                                                                   or can_see(db, viewer, field, subject_id))


def mask_ids(viewer, subject_id: int | None, data: dict, fields=ID_FIELDS) -> dict:
    """A copy with the ID numbers masked (the person sees their own)."""
    if not isinstance(data, dict) or (subject_id is not None and subject_id == getattr(viewer, "id", None)):
        return data
    return {k: (mask(k if k in _KEEP_LAST4 else "id_number", v) if k in fields else v) for k, v in data.items()}


def reveal(db: Session, viewer, subject_id: int | None, values: dict, *, request=None, screen: str,
           resource_type: str = "employee", resource_id=None) -> dict:
    """The full values of `values` ({field: value}) for this viewer, audited; 403 for a field they may not see."""
    from app.core.errors import AppError
    from app.services.audit_service import log_action, log_failure
    fields = sorted(values)
    rid = resource_id if resource_id is not None else subject_id
    refused = [f for f in fields if not may_reveal(db, viewer, f, subject_id if resource_type == "employee" else None)]
    if refused or not fields:
        log_failure(db, "sensitive_field_viewed", getattr(viewer, "id", None),
                    details={"fields": fields, "screen": screen, "refused": refused}, request=request,
                    resource_type=resource_type, resource_id=rid)
        raise AppError(403, "You can't see the full numbers. Ask an HR admin for the \"See Full ID Numbers\" "
                            "switch.", "reveal_not_allowed")
    if subject_id is None or subject_id != getattr(viewer, "id", None):
        log_action(db, "sensitive_field_viewed", getattr(viewer, "id", None),
                   {"fields": fields, "screen": screen, **({"employee_id": subject_id} if subject_id else {})},
                   request=request, resource_type=resource_type, resource_id=rid)
    return {f: values[f] for f in fields}


def hidden_fields(db: Session | None, viewer, subject_id: int | None = None, fields=None) -> list[str]:
    """Which of `fields` (default: all sensitive ones) this viewer may not see of this person."""
    return sorted(f for f in (fields if fields is not None else SENSITIVE) if not can_see(db, viewer, f, subject_id))


def apply(db: Session | None, viewer, subject_id: int | None, data: dict) -> dict:
    """A copy of `data` with every sensitive key the viewer may not see masked (other keys untouched)."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for k in out.keys() & SENSITIVE:
        if not can_see(db, viewer, k, subject_id):
            out[k] = mask(k, out[k])
    return out


def apply_deep(db: Session | None, viewer, subject_id: int | None, obj):
    """apply(), into nested dicts and lists (e.g. a job change's before / after)."""
    if isinstance(obj, list):
        return [apply_deep(db, viewer, subject_id, x) for x in obj]
    if isinstance(obj, dict):
        sid = obj.get("employee_id", subject_id) if isinstance(obj.get("employee_id"), int) else subject_id
        out = apply(db, viewer, sid, obj)
        return {k: (apply_deep(db, viewer, sid, v) if isinstance(v, (dict, list)) else v) for k, v in out.items()}
    return obj


def apply_rows(db: Session | None, viewer, rows: list[dict], id_key: str = "employee_id") -> list[dict]:
    """apply() over rows that each carry their person's id under `id_key` (exports, report rows)."""
    return [apply(db, viewer, r.get(id_key) if isinstance(r, dict) else None, r) for r in rows]


def mask_cells(db: Session | None, viewer, headers: list[str], rows: list[list], fields_by_col: dict[int, str],
               id_col: int | None = None) -> list[list]:
    """For a sheet (headers + rows of cells): mask the columns given as {column index: field name}."""
    out = []
    for r in rows:
        sid = r[id_col] if id_col is not None and isinstance(r[id_col], int) else None
        row = list(r)
        for i, f in fields_by_col.items():
            if i < len(row) and not can_see(db, viewer, f, sid):
                row[i] = mask(f, row[i])
        out.append(row)
    return out
