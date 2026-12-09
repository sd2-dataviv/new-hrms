"""Phase 10 B: custom fields (HR).

  GET  /custom-fields?entity=employee&include_inactive=
  POST /custom-fields          {label, type, options?, required?, help?, show_in_list?, employee_editable?, key?}
  PUT  /custom-fields/{id}     everything but key and type (they are fixed: values are stored by key)
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.versioning import check_version, version_of
from app.models.custom_field import FIELD_TYPES, CustomField
from app.models.employee import Employee
from app.services import custom_fields
from app.services.audit_service import log_action

router = APIRouter(prefix="/custom-fields", tags=["Custom fields"])


def _options(v):
    if v is None:
        return v
    out = []
    for o in v:
        o = str(o).strip()
        if o and o not in out:
            out.append(o[:60])
    if len(out) > 100:
        raise ValueError("At most 100 options")
    return out


class FieldIn(BaseModel):
    entity: Literal["employee", "probation_review"] = "employee"
    label: str = Field(..., min_length=2, max_length=80)
    key: Optional[str] = Field(None, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    type: Literal[FIELD_TYPES]
    options: Optional[list[str]] = None
    required: bool = False
    help: Optional[str] = Field(None, max_length=200)
    show_in_list: bool = False
    employee_editable: bool = False
    sort: int = Field(0, ge=0, le=1000)

    @field_validator("options")
    @classmethod
    def clean_options(cls, v):
        return _options(v)


class FieldUpdate(BaseModel):
    label: Optional[str] = Field(None, min_length=2, max_length=80)
    options: Optional[list[str]] = None
    required: Optional[bool] = None
    help: Optional[str] = Field(None, max_length=200)
    show_in_list: Optional[bool] = None
    employee_editable: Optional[bool] = None
    sort: Optional[int] = Field(None, ge=0, le=1000)
    is_active: Optional[bool] = None

    @field_validator("options")
    @classmethod
    def clean_options(cls, v):
        return _options(v)


def view(f: CustomField) -> dict:
    return {"id": f.id, "entity": f.entity, "key": f.key, "label": f.label, "type": f.type, "options": f.options or [],
            "required": f.required, "help": f.help, "sort": f.sort, "show_in_list": f.show_in_list,
            "employee_editable": f.employee_editable, "is_active": f.is_active, "version": version_of(f)}


@router.get("")
def list_fields(entity: Literal["employee", "probation_review"] = "employee", include_inactive: bool = False,
                db: Session = Depends(get_db), _: Employee = Depends(get_current_user)):
    return [view(f) for f in custom_fields.definitions(db, entity, active_only=not include_inactive)]


@router.post("", status_code=201)
def add_field(payload: FieldIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    key = payload.key or custom_fields.slug(payload.label)
    if not key[0].isalpha():
        key = f"f_{key}"[:40]
    if db.query(CustomField).filter(CustomField.entity == payload.entity, CustomField.key == key).first():
        raise HTTPException(409, f"A field with the key '{key}' already exists")
    if payload.type == "select" and not payload.options:
        raise HTTPException(422, [{"loc": ["body", "options"], "msg": "Give the choices for a list field",
                                   "type": "value_error"}])
    f = CustomField(entity=payload.entity, key=key, label=payload.label.strip(), type=payload.type,
                    options=payload.options if payload.type == "select" else None, required=payload.required,
                    help=payload.help, show_in_list=payload.show_in_list, employee_editable=payload.employee_editable,
                    sort=payload.sort)
    db.add(f)
    db.commit()
    db.refresh(f)
    log_action(db, "custom_field_added", current_user.id, view(f), request=request, resource_type="custom_field",
               resource_id=f.id)
    return view(f)


@router.put("/{field_id}")
def update_field(field_id: int, payload: FieldUpdate, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin), if_match: Optional[str] = Header(None, alias="If-Match")):
    f = db.get(CustomField, field_id)
    if f is None:
        raise HTTPException(404, "Field not found")
    check_version(f, if_match, f"The field {f.label}")
    data = payload.model_dump(exclude_unset=True)
    if "options" in data and f.type != "select":
        data.pop("options")
    if f.type == "select" and data.get("options") == []:
        raise HTTPException(422, [{"loc": ["body", "options"], "msg": "A list field needs choices", "type": "value_error"}])
    for k, v in data.items():
        if v is not None:
            setattr(f, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    log_action(db, "custom_field_updated", current_user.id, {"key": f.key, **{k: str(v) for k, v in data.items()}},
               request=request, resource_type="custom_field", resource_id=f.id)
    return view(f)
