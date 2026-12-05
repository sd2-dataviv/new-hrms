from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel


class PayrollComputeRequest(BaseModel):
    bonus: float = 0.0
    deductions: float = 0.0


class PayrollRecordResponse(BaseModel):
    id: int
    employee_id: int
    employee_name: Optional[str] = None   # resolved from the related Employee
    employee_email: Optional[str] = None  # resolved from the related Employee
    month: int
    year: int
    active_hours: float
    expected_hours: float
    basic_salary: float
    hra: float = 0.0
    overtime_pay: float = 0.0
    gross_salary: float
    bonus: float
    employee_pf: float
    employer_pf: float
    esi: float
    tds: float
    deductions: float
    leave_deduction: float = 0.0
    lop_days: float = 0
    paid_days: Optional[float] = None       # pay by day: salary x paid_days / days_in_month
    days_in_month: Optional[int] = None
    late_days: Optional[int] = None
    late_deduction: Optional[float] = None
    late_allowed: Optional[int] = None      # late days a month without a cut (setting, compute only)
    pay_basis: Optional[str] = None         # monthly / daily / hourly
    pay_rate: Optional[float] = None
    agency_id: Optional[int] = None
    is_contractor: Optional[bool] = None    # a contractor statement: no PF / ESI / TDS
    currency: Optional[str] = None          # the entity's currency (null = INR)
    professional_tax: Optional[float] = None    # Phase 6 B (India): state taxes
    lwf_employee: Optional[float] = None
    lwf_employer: Optional[float] = None
    loan_recovery: Optional[float] = None
    deduction_items: Optional[list[dict]] = None  # [{"kind", "label", "amount"}], summed in deductions
    overtime_hours: Optional[float] = None
    unapproved_ot_hours: Optional[float] = None
    min_wage: Optional[float] = None
    below_min_wage: Optional[bool] = None
    allowance_items: Optional[list[dict]] = None   # Phase 6 C (Gulf)
    allowances_total: Optional[float] = None
    social_employee: Optional[float] = None
    social_employer: Optional[float] = None
    social_items: Optional[list[dict]] = None
    air_ticket_accrual: Optional[float] = None
    hijri: Optional[bool] = None             # the employee's entity shows Hijri dates (compute only)
    production_pay: Optional[float] = None    # Phase 7 D: piece-rate pay / production incentive
    production_items: Optional[list[dict]] = None
    reimbursement: Optional[float] = None    # Phase 14 A: expense claims paid back (not taxed)
    reimbursement_items: Optional[list[dict]] = None
    arrears: Optional[float] = None          # Phase 15 D: salary arrears (inside gross)
    arrears_items: Optional[list[dict]] = None
    structure_id: Optional[int] = None           # 26 D: the salary structure's lines and the employer's part
    earning_items: Optional[list[dict]] = None
    employer_items: Optional[list[dict]] = None
    employer_esi: Optional[float] = None
    pf_wages: Optional[float] = None
    esi_wages: Optional[float] = None
    input_items: Optional[list[dict]] = None        # 26 G: the month's one-time inputs
    paid_days_adjustment: Optional[float] = None
    paid_days_note: Optional[str] = None
    payment_status: Optional[str] = None        # 26 F: held / released
    released_at: Optional[datetime] = None
    run_kind: Optional[str] = None             # 26 E: regular / off_cycle
    offcycle_id: Optional[int] = None
    label: Optional[str] = None
    pay_date: Optional[date] = None
    paid_at: Optional[datetime] = None          # 26 A: paid, and the UTR
    payment_ref: Optional[str] = None
    status: Optional[str] = None             # draft / final (Run payroll)
    finalized_at: Optional[datetime] = None
    net_salary: float
    warnings: list[str] = []   # e.g. the month's timesheet is not signed off (compute only)

    model_config = {"from_attributes": True}
