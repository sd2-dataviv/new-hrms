"""
Phase 10 B: checking custom field values.

  definitions(db, entity)            the active fields, in order
  clean(db, values, current, ...)    {key: value} checked against the definitions:
                                     types, options, required; null / "" removes a value.
                                     Errors come back as FastAPI-style 422 details on
                                     body.custom.<key>, so forms show them on the field.
"""
import math
import re
from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.custom_field import CustomField


def definitions(db: Session, entity: str = "employee", active_only: bool = True) -> list[CustomField]:
    q = db.query(CustomField).filter(CustomField.entity == entity)
    if active_only:
        q = q.filter(CustomField.is_active == True)  # noqa: E712
    return q.order_by(CustomField.sort, CustomField.label).all()


def slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")[:40] or "field"


def coerce(f: CustomField, value):
    """One value as the field's type, or ValueError with a message for people."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if f.type == "text":
        v = str(value).strip()
        if len(v) > 500:
            raise ValueError("At most 500 characters")
        return v
    if f.type == "number":
        try:
            n = float(str(value).replace(",", ""))
        except ValueError:
            raise ValueError("A number")
        if not math.isfinite(n) or abs(n) > 1e12:            # NaN / Infinity can't be stored
            raise ValueError("A number")
        return int(n) if n.is_integer() else n
    if f.type == "date":
        if isinstance(value, date):
            return value.isoformat()
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise ValueError("A date like 2026-04-01")
    if f.type == "boolean":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("yes", "y", "true", "1"):
            return True
        if s in ("no", "n", "false", "0"):
            return False
        raise ValueError("Yes or no")
    if f.type == "select":
        opts = f.options or []
        match = next((o for o in opts if str(o).lower() == str(value).strip().lower()), None)
        if match is None:
            raise ValueError(f"One of: {', '.join(map(str, opts))}")
        return match
    raise ValueError("Unknown field type")


def clean(db: Session, values: dict | None, current: dict | None = None, *, entity: str = "employee",
          creating: bool = False, self_service: bool = False) -> dict:
    """The new {key: value} after applying `values` over `current`."""
    defs = {f.key: f for f in definitions(db, entity)}
    out = dict(current or {})
    errors = []
    for key, value in (values or {}).items():
        f = defs.get(key)
        if f is None:
            errors.append({"loc": ["body", "custom", key], "msg": "Unknown field", "type": "value_error"})
            continue
        if self_service and not f.employee_editable:
            errors.append({"loc": ["body", "custom", key], "msg": "Only HR can change this field", "type": "value_error"})
            continue
        try:
            v = coerce(f, value)
        except ValueError as e:
            errors.append({"loc": ["body", "custom", key], "msg": str(e), "type": "value_error"})
            continue
        if v is None:
            out.pop(key, None)
        else:
            out[key] = v
    if not self_service:
        for f in defs.values():
            if f.required and out.get(f.key) in (None, "") and (creating or key_given(values, f.key)):
                errors.append({"loc": ["body", "custom", f.key], "msg": f"{f.label} is required", "type": "value_error"})
    if errors:
        raise HTTPException(422, errors)
    return out


def key_given(values: dict | None, key: str) -> bool:
    return values is not None and key in values
