from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

VALID_CATEGORIES = ("leave", "salary", "conduct", "benefits", "general", "security")


def _months(v):
    if v is not None and not 1 <= v <= 36:
        raise ValueError("resign_months must be 1 to 36, or empty")
    return v


class HRPolicyCreate(BaseModel):
    policy_name:    str = Field(max_length=200)
    category:       str
    description:    str
    effective_date: Optional[date] = None
    is_active:      bool = True
    resign_months:  Optional[int] = None          # 35 B: sign again after N months (1-36)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in VALID_CATEGORIES:
            raise ValueError(f"category must be one of: {', '.join(VALID_CATEGORIES)}")
        return v

    @field_validator("resign_months")
    @classmethod
    def validate_resign(cls, v: Optional[int]) -> Optional[int]:
        return _months(v)

    @field_validator("policy_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("policy_name cannot be empty")
        return v.strip()


class HRPolicyUpdate(BaseModel):
    policy_name:    Optional[str] = Field(None, max_length=200)
    category:       Optional[str] = None
    description:    Optional[str] = None
    effective_date: Optional[date] = None
    is_active:      Optional[bool] = None
    resign_months:  Optional[int] = None

    @field_validator("resign_months")
    @classmethod
    def validate_resign(cls, v: Optional[int]) -> Optional[int]:
        return _months(v)

    @field_validator("policy_name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            raise ValueError("policy_name cannot be empty")
        return v.strip()

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in VALID_CATEGORIES:
            raise ValueError(f"category must be one of: {', '.join(VALID_CATEGORIES)}")
        return v

    @field_validator("category", "description", "is_active")
    @classmethod
    def not_null(cls, v):
        if v is None:                                   # sent as null: these columns always have a value
            raise ValueError("This can't be empty")
        return v


class HRPolicyResponse(BaseModel):
    id:             int
    policy_name:    str
    category:       str
    description:    str
    effective_date: Optional[date]
    is_active:      bool
    created_at:     datetime
    updated_at:     datetime
    # Phase 14 D: published versions that people acknowledge
    version:        int = 0
    require_ack:    bool = False
    audience:       Optional[dict] = None
    published_at:   Optional[datetime] = None
    file_name:      Optional[str] = None
    resign_months:  Optional[int] = None

    model_config = {"from_attributes": True}

    @field_validator("is_active", mode="before")
    @classmethod
    def null_is_active(cls, v):
        return True if v is None else v
