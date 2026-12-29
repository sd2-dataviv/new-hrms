"""
The organisation, built to grow (Phase 6 A):

    Group (this installation)
      └─ LegalEntity   one company per country: country, currency, timezone, weekend, payroll rules
           └─ Division  a business unit (e.g. "Packaging"); ABC opening a new one is just a new row
                └─ Location (site, location.entity_id) ─ Department ─ Team
    Employee: belongs to an entity through their site (no site = the default site), and
              optionally to a division (employee.division_id).

HR access: an HR Head with no HRScope rows is Group HR and sees everything (as
before Phase 6). One with rows sees only those entities (division_id null) or
divisions; services/org_scope.py enforces it on every query.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from app.core.fieldcrypt import SealedJSON, SealedString   # 28 O: encrypted in the database
from sqlalchemy.orm import relationship

from app.core.database import Base

# Country packs: what each country's payroll and calendar defaults are
COUNTRIES = {
    "IN": {"name": "India", "currency": "INR", "timezone": "Asia/Kolkata", "weekend": [6], "pack": "india"},
    "AE": {"name": "United Arab Emirates", "currency": "AED", "timezone": "Asia/Dubai", "weekend": [5, 6], "pack": "uae"},
    "SA": {"name": "Saudi Arabia", "currency": "SAR", "timezone": "Asia/Riyadh", "weekend": [4, 5], "pack": "ksa"},
    "QA": {"name": "Qatar", "currency": "QAR", "timezone": "Asia/Qatar", "weekend": [4, 5], "pack": "qatar"},
    "KW": {"name": "Kuwait", "currency": "KWD", "timezone": "Asia/Kuwait", "weekend": [4, 5], "pack": "kuwait"},
    "OM": {"name": "Oman", "currency": "OMR", "timezone": "Asia/Muscat", "weekend": [4, 5], "pack": "oman"},
    "BH": {"name": "Bahrain", "currency": "BHD", "timezone": "Asia/Bahrain", "weekend": [4, 5], "pack": "bahrain"},
    "JM": {"name": "Jamaica", "currency": "JMD", "timezone": "America/Jamaica", "weekend": [5, 6], "pack": "jamaica"},
}
# date.weekday(): Mon=0 .. Sun=6. UAE: Saturday-Sunday since 2022; the others Friday-Saturday.

# Factories Act (India) defaults for an entity marked as a factory. Every number is
# data (Organisation -> entity -> Factory rules), to be confirmed per state.
FACTORY_RULES = {
    "factory": False,               # True: the Factories Act rules below apply
    "ot_multiplier_min": 2.0,       # overtime at least twice the ordinary rate (Section 59)
    "max_daily_hours": 10.0,        # hours a day including overtime
    "max_weekly_hours": 60.0,       # hours a week including overtime
    "spread_over_hours": 10.5,      # first check-in to last check-out (Section 56)
    "quarter_ot_cap_hours": 75.0,   # overtime hours a quarter (state rules: 50-125)
    "ot_requires_approval": True,   # overtime is paid only when approved
}
# India statutory parameters (any India entity, factory or not), also data
INDIA_RULES = {
    # S.O. 5109(E), 17 Sep 2026: the EPF, EPS and EDLI wage ceiling Rs 15,000 -> 25,000 (G.S.R. 890(E) keeps
    # only the Government's 1.16 % EPS share on 15,000). Before 17 Sep 2026: 15,000 (india_compliance.capped_wage)
    "eps_wage_ceiling": 25000.0,    # PF ECR: EPS / EDLI wages capped here
    "pf_wage_ceiling": 25000.0,     # 0 = no ceiling; PF on more only when the company chooses to
    "pf_on_full_basic": False,      # True: PF on the whole basic, above the ceiling too
    "bonus_percent": 8.33,          # Payment of Bonus Act: 8.33 % to 20 %
    "bonus_eligible_upto": 21000.0, # monthly salary up to this is eligible
    "bonus_wage_ceiling": 7000.0,   # bonus on at most this a month (or the minimum wage, if higher)
    "gratuity_cap": 2000000.0,      # Payment of Gratuity Act ceiling
    "deduction_limit_percent": 50.0,  # Payment of Wages Act: all deductions together
    "fine_limit_percent": 3.0,      # fines in a month
    "encashment_divisor": 26,       # leave encashment: monthly salary / this, a day
    "leaver_leave": "auto",         # 48 A4: a leaver's earned leave. auto: Karnataka sites by days worked, others by the
                                    # year's days; days_worked: always by days worked; policy: the greater of the two
    "leave_per_days_worked": 20.0,  # one day of earned leave for this many days worked (Karnataka s. 15)
    "pt_half_yearly_spread": False, # 28 J: half-yearly PT a sixth each month (else in the half-year's last month)
}
ENTITY_RULE_DEFAULTS = {**FACTORY_RULES, **INDIA_RULES}

# Phase 6 C: the Gulf. Seeded from the public rules (UAE Decree-Law 33/2021, Saudi
# Labour Law, GOSI, GPSSA), every figure data to confirm with the client's advisor.
_GULF_COMMON = {
    "standard_daily_hours": 8.0,     # the hourly rate: monthly basic x 12 / 365 / this
    "ot_formula": "basic",           # "basic": basic hourly x rate; "ksa": wage hourly + 50 % of basic hourly
    "ot_multiplier": 1.25,
    "ot_night_multiplier": 1.5,      # overtime between ot_night_start and ot_night_end
    "ot_night_start": "22:00",
    "ot_night_end": "04:00",
    "ot_rest_day_multiplier": 1.5,   # work on the weekly rest day or a public holiday
    "ot_max_daily_hours": 0.0,       # 0 = not checked
    "ot_max_yearly_hours": 0.0,
    "ramadan_periods": [],           # [{"start": "2027-02-08", "end": "2027-03-09"}], entered each year
    "ramadan_mode": "reduce",        # "reduce": ramadan_reduce_hours shorter; "daily_hours": at most ramadan_daily_hours
    "ramadan_reduce_hours": 2.0,
    "ramadan_daily_hours": 6.0,
    "ramadan_applies": "all",        # "all", or "marked": staff HR marks "Ramadan hours"
    "midday_ban": {"from": "06-15", "to": "09-15", "start": "12:30", "end": "15:00"},
    "midday_ban_mode": "refuse",     # refuse / warn / off: rostering outdoor staff in the banned hours
    "social_insurance": "none",      # gpssa / gosi / none
    "eosb_formula": "uae",           # uae / ksa
    "eosb_includes_housing": False,  # the end-of-service wage: basic (+ housing)
    "encashment_divisor": 30,        # leave encashment: basic / this, a day
    "deduction_limit_percent": 50.0,
    "fine_limit_percent": 16.67,     # 5 days' wage a month
    "hijri": False,
    "nationals_target_percent": 0.0,
    "nationals_scope": "all",        # all / skilled (skill grade skilled or highly skilled)
    "nitaqat_bands": [],             # [{"band": "Low Green", "min": 10, "ok": true}, ...]
    "annual_leave_days": 30.0,
    "annual_leave_days_after_5y": 30.0,
    "wps_employer_id": "",           # UAE: the MOHRE establishment id (13 digits)
    "wps_bank_routing_code": "",     # UAE: the employer's bank / agent routing code (9 digits)
    # Phase 6 D: the rules Qatar, Kuwait, Oman and Bahrain need (UAE / KSA keep their own formulas)
    "eosb_tiers": [],                # [{"years": 5, "days": 15}, {"years": None, "days": 30}]: days' pay a year
    "eosb_day_divisor": 30.0,        # a day's pay = the monthly wage / this (Kuwait: 26)
    "eosb_min_years": 1.0,           # less service: no end-of-service benefit
    "eosb_cap_months": 0.0,          # at most this many months' wage (0 = no cap)
    "eosb_resignation": [],          # [{"under_years": 3, "share": 0}, ...]: on resignation, the share paid
    "eosb_nationals": True,          # False: nationals get a pension (social insurance) instead
    "eosb_via_insurance": False,     # True: expats' end-of-service is paid by the social insurer (monthly contributions)
    "si_items": [],                  # social insurance as a table (social_insurance "table"), see SI_ITEM_KEYS
    "wps_payer_id": "",              # Qatar: the employer's establishment id; Oman: the CR number
    "wps_payer_bank": "",            # the employer's bank (short name / code), as the bank asks
    "wps_payer_iban": "",            # the employer's account the salaries are paid from
}
# A social insurance line (Phase 6 D): who it applies to ("nationals" = nationality is
# the entity's country, "others", "all"), the shares in %, the wage it is on, its floor
# and cap (0 = none), and optionally only for service from_years .. to_years.
SI_ITEM_KEYS = ("label", "applies", "employee_percent", "employer_percent", "wage", "min", "cap", "from_years",
                "to_years")
UAE_RULES = {**_GULF_COMMON, "ot_max_daily_hours": 2.0, "social_insurance": "gpssa",
             "gpssa_employee_percent": 11.0, "gpssa_employer_percent": 12.5, "gpssa_government_percent": 2.5,
             "gpssa_employer_full_above": 20000.0,   # Phase 9 (gpssa.gov.ae): from this wage the employer pays the 2.5 % too
             "gpssa_wage_min": 3000.0, "gpssa_wage_cap": 70000.0,
             "nationals_target_percent": 10.0, "nationals_scope": "skilled"}
KSA_RULES = {**_GULF_COMMON, "ot_formula": "ksa", "ot_multiplier": 1.5, "ot_night_multiplier": 1.5,
             "ot_max_yearly_hours": 720.0, "ramadan_mode": "daily_hours", "ramadan_applies": "marked",
             "midday_ban": {"from": "06-15", "to": "09-15", "start": "12:00", "end": "15:00"},
             "social_insurance": "gosi", "gosi_annuity_employee_percent": 9.0, "gosi_annuity_employer_percent": 9.0,
             "gosi_saned_employee_percent": 0.75, "gosi_saned_employer_percent": 0.75,
             "gosi_hazards_employer_percent": 2.0, "gosi_wage_min": 1500.0, "gosi_wage_cap": 45000.0,
             # Phase 9: Saudis registered from 3 Jul 2024 (joining date used): annuity each side, by date
             "gosi_new_joiner_since": "2024-07-03",
             "gosi_new_annuity_schedule": [{"from": "2025-07-01", "percent": 9.5}, {"from": "2026-07-01", "percent": 10.0},
                                           {"from": "2027-07-01", "percent": 10.5}, {"from": "2028-07-01", "percent": 11.0}],
             "eosb_formula": "ksa", "eosb_includes_housing": True, "annual_leave_days": 21.0,
             "nitaqat_bands": [{"band": "Red", "min": 0, "ok": False}, {"band": "Low Green", "min": 10, "ok": True},
                               {"band": "Medium Green", "min": 15, "ok": True},
                               {"band": "High Green", "min": 20, "ok": True}, {"band": "Platinum", "min": 30, "ok": True}]}
# Phase 6 D: Qatar (Law 14/2004, GRSIA Law 1/2022), Kuwait (Law 6/2010, PIFSS), Oman (Labour
# Law 53/2023, Social Protection Fund), Bahrain (Law 36/2012, SIO). Seeded from the public
# rules; every figure is data to confirm with the client's advisor before go-live.
_TIERED = {**_GULF_COMMON, "eosb_formula": "tiers", "social_insurance": "table", "eosb_nationals": False,
           "ramadan_mode": "daily_hours", "ramadan_daily_hours": 6.0}
QATAR_RULES = {**_TIERED, "ot_night_start": "21:00", "ot_night_end": "06:00", "ot_max_daily_hours": 2.0,
               "ramadan_applies": "all",
               "midday_ban": {"from": "06-01", "to": "09-15", "start": "10:00", "end": "15:30"},
               "eosb_tiers": [{"years": None, "days": 21}], "eosb_day_divisor": 30.0,
               "annual_leave_days": 21.0, "annual_leave_days_after_5y": 28.0,
               "si_items": [{"label": "GRSIA pension", "applies": "nationals", "employee_percent": 7.0,
                             "employer_percent": 14.0, "wage": "basic_housing", "min": 0.0, "cap": 100000.0}]}
KUWAIT_RULES = {**_TIERED, "ot_night_multiplier": 1.25, "ot_max_daily_hours": 2.0, "ot_max_yearly_hours": 180.0,
                "ramadan_applies": "all",
                "midday_ban": {"from": "06-01", "to": "08-31", "start": "11:00", "end": "16:00"},
                "eosb_tiers": [{"years": 5, "days": 15}, {"years": None, "days": 26}], "eosb_day_divisor": 26.0,
                "eosb_min_years": 0.0, "eosb_cap_months": 18.0, "eosb_includes_housing": True,
                "eosb_resignation": [{"under_years": 3, "share": 0.0}, {"under_years": 5, "share": 0.5},
                                     {"under_years": 10, "share": 0.6667}],
                "si_items": [{"label": "PIFSS social insurance", "applies": "nationals", "employee_percent": 10.5,
                              "employer_percent": 11.5, "wage": "basic_housing", "min": 0.0, "cap": 2750.0}]}
OMAN_RULES = {**_TIERED, "ot_night_start": "21:00", "ot_night_end": "06:00", "ramadan_applies": "marked",
              "midday_ban": {"from": "06-01", "to": "08-31", "start": "12:30", "end": "15:30"},
              "eosb_tiers": [{"years": None, "days": 30}], "eosb_day_divisor": 30.0,
              # Phase 9: Royal Decree 52/2023 (Arts 70, 90, 116, 123, 128); expats' work injury postponed
              # to Jul 2028 (Decree 60/2025); sick leave from 19 Jul 2026; maternity for everyone
              "si_items": [{"label": "SPF old age, disability and death", "applies": "nationals",
                            "employee_percent": 7.5, "employer_percent": 11.0, "wage": "basic_housing", "min": 0.0,
                            "cap": 3000.0},
                           {"label": "SPF job security", "applies": "nationals", "employee_percent": 0.5,
                            "employer_percent": 0.5, "wage": "basic_housing", "min": 0.0, "cap": 3000.0},
                           {"label": "SPF work injury", "applies": "nationals", "employee_percent": 0.0,
                            "employer_percent": 1.0, "wage": "basic_housing", "min": 0.0, "cap": 3000.0},
                           {"label": "SPF sick leave", "applies": "all", "employee_percent": 0.0,
                            "employer_percent": 1.0, "wage": "basic_housing", "min": 0.0, "cap": 3000.0},
                           {"label": "SPF maternity", "applies": "all", "employee_percent": 0.0,
                            "employer_percent": 1.0, "wage": "basic_housing", "min": 0.0, "cap": 3000.0}]}
BAHRAIN_RULES = {**_TIERED, "ot_night_start": "21:00", "ot_night_end": "06:00", "ramadan_applies": "marked",
                 "midday_ban": {"from": "06-15", "to": "08-31", "start": "12:00", "end": "16:00"},   # Decision 5/2026
                 "eosb_tiers": [{"years": 3, "days": 15}, {"years": None, "days": 30}], "eosb_day_divisor": 30.0,
                 "eosb_includes_housing": True, "eosb_via_insurance": True,
                 # Phase 9: Bahrainis' employer share 16 % (2024), 17 % (2025), 18 % (2026): pension 14 + injury 3 + unemployment 1
                 "si_items": [{"label": "SIO pension", "applies": "nationals", "employee_percent": 7.0,
                               "employer_percent": 14.0, "wage": "basic_housing", "min": 0.0, "cap": 4000.0},
                              {"label": "SIO occupational injury", "applies": "all", "employee_percent": 0.0,
                               "employer_percent": 3.0, "wage": "basic_housing", "min": 0.0, "cap": 4000.0},
                              {"label": "SIO unemployment", "applies": "all", "employee_percent": 1.0,
                               "employer_percent": 1.0, "wage": "basic_housing", "min": 0.0, "cap": 4000.0},
                              {"label": "SIO end-of-service (first 3 years)", "applies": "others",
                               "employee_percent": 0.0, "employer_percent": 4.2, "wage": "basic_housing", "min": 0.0,
                               "cap": 4000.0, "to_years": 3},
                              {"label": "SIO end-of-service (after 3 years)", "applies": "others",
                               "employee_percent": 0.0, "employer_percent": 8.4, "wage": "basic_housing", "min": 0.0,
                               "cap": 4000.0, "from_years": 3}]}
# §79: Jamaica. Seeded from public sources on 2026-12-29 (TAJ thresholds, NIS, NHT, Education Tax, HEART/NSTA,
# the Minimum Wage and Holidays with Pay Orders, the ETRP Act); every figure is data to confirm with the client's adviser.
JAMAICA_RULES = {
    "nis_employee_percent": 3.0, "nis_employer_percent": 3.0,
    "nis_yearly_ceiling": 5000000.0,           # insurable pay a year; applied per month (a twelfth)
    "nht_employee_percent": 2.0, "nht_employer_percent": 3.0,
    "edtax_employee_percent": 2.25, "edtax_employer_percent": 3.5,
    "heart_employer_percent": 3.0,
    "heart_min_monthly_payroll": 14444.0,      # no HEART when the month's whole payroll is at most this (S01)
    "paye_rate": 25.0, "paye_higher_rate": 30.0,
    "paye_higher_from_yearly": 6000000.0,      # statutory income a year above this: the higher rate
    # the yearly tax-free threshold, dated (the month's last day picks the row)
    "paye_threshold_schedule": [{"from": "2025-04-01", "yearly": 1799376.0},
                                {"from": "2026-04-01", "yearly": 1902360.0},
                                {"from": "2027-04-01", "yearly": 2003496.0}],
    "pension_name": "",                        # e.g. the approved superannuation plan ("" = no plan)
    "pension_employee_percent": 0.0, "pension_employer_percent": 0.0,
    "pension_tax_cap_percent": 20.0,           # approved pension off statutory income, at most this % of gross
    "pension_from": "joining",                 # joining / confirmation (after probation)
    "minimum_wage_schedule": [{"from": "2025-06-01", "weekly": 16000.0}, {"from": "2026-07-01", "weekly": 17000.0}],
    "minimum_wage_weekly_hours": 40.0,
    "annual_leave_days": 10.0,                 # Holidays with Pay Order: 2 weeks after 220 days worked
    "annual_leave_days_after_10y": 10.0,       # some employers give 15: the adviser confirms
    "sick_leave_days": 10.0,                   # after 110 days worked
    "leaver_leave": "days_worked",
    "leave_per_days_worked": 22.0,             # 1 day of vacation for 22 days worked
    "encashment_divisor": 21.67,               # a day's pay: the month x 12 / 260 working days
    "notice_tiers": [{"under_years": 5, "weeks": 2}, {"under_years": 10, "weeks": 4},
                     {"under_years": 15, "weeks": 6}, {"under_years": 20, "weeks": 8},
                     {"under_years": None, "weeks": 12}],     # the employer's notice by years of service
    "redundancy_min_weeks": 104.0,             # continuous service before redundancy pay is due
    "redundancy_tiers": [{"years": 10, "weeks": 2}, {"years": None, "weeks": 3}],   # weeks' pay a year of service
    "holiday_sunday_to_monday": True,          # a public holiday on a Sunday is kept on the Monday
    "data_breach_hours": 72.0,                 # Data Protection Act 2020: report to the Information Commissioner
}
RULES_BY_PACK = {"india": ENTITY_RULE_DEFAULTS, "uae": UAE_RULES, "ksa": KSA_RULES, "qatar": QATAR_RULES,
                 "kuwait": KUWAIT_RULES, "oman": OMAN_RULES, "bahrain": BAHRAIN_RULES, "jamaica": JAMAICA_RULES}
ALL_RULE_DEFAULTS = {**JAMAICA_RULES, **QATAR_RULES, **KSA_RULES, **UAE_RULES, **ENTITY_RULE_DEFAULTS}   # every known key (for validation)
SKILL_GRADES = ("unskilled", "semi_skilled", "skilled", "highly_skilled")

ID_DOCUMENT_KINDS = ("passport", "visa", "residence_id", "work_permit", "labour_card", "medical_insurance",
                     "licence", "other",
                     # Phase 14 D: the document vault
                     "national_id", "driving_licence", "forklift_licence", "crane_licence", "degree",
                     "trade_certificate", "training_certificate", "medical_fitness", "police_verification",
                     # §79: Jamaica
                     "trn_card", "nis_card", "birth_certificate", "marriage_certificate", "vehicle_documents",
                     "previous_p45")
ID_DOCUMENT_LABELS = {"passport": "Passport", "visa": "Visa", "residence_id": "Residence ID (Emirates ID / Iqama)",
                      "work_permit": "Work permit", "labour_card": "Labour card",
                      "medical_insurance": "Medical insurance", "licence": "Licence", "other": "Other",
                      "national_id": "National ID (Aadhaar / PAN / voter ID)", "driving_licence": "Driving licence",
                      "forklift_licence": "Forklift licence", "crane_licence": "Crane / hoist licence",
                      "degree": "Degree / diploma", "trade_certificate": "Trade certificate (ITI, ...)",
                      "training_certificate": "Training certificate", "medical_fitness": "Medical fitness certificate",
                      "police_verification": "Police verification",
                      "trn_card": "TRN card", "nis_card": "NIS card", "birth_certificate": "Birth certificate",
                      "marriage_certificate": "Marriage certificate",
                      "vehicle_documents": "Motor vehicle documents (fitness, registration, insurance)",
                      "previous_p45": "P45 from the previous employer"}
# Phase 14 D: how "My documents" groups them
ID_DOCUMENT_CATEGORY = {"passport": "id", "national_id": "id", "residence_id": "id",
                        "visa": "permit", "work_permit": "permit", "labour_card": "permit",
                        "licence": "licence", "driving_licence": "licence", "forklift_licence": "licence",
                        "crane_licence": "licence", "degree": "certificate", "trade_certificate": "certificate",
                        "training_certificate": "certificate", "medical_fitness": "medical",
                        "medical_insurance": "medical", "police_verification": "other", "other": "other",
                        "trn_card": "id", "nis_card": "id", "birth_certificate": "id", "marriage_certificate": "other",
                        "vehicle_documents": "licence", "previous_p45": "other"}
ID_DOCUMENT_STATUSES = ("pending", "verified", "rejected")
# An expired one of these means the person may not work (the Roster warns)
WORK_AUTH_KINDS = ("visa", "residence_id", "work_permit", "labour_card")


class LegalEntity(Base):
    __tablename__ = "legal_entities"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(120), nullable=False, unique=True)     # e.g. "ABC India"
    legal_name    = Column(String(200), nullable=True)                   # e.g. "ABC Industries Pvt Ltd"
    country       = Column(String(2), nullable=False)                    # ISO: IN, AE, SA, QA, KW, OM, BH
    currency      = Column(String(3), nullable=False)                    # ISO: INR, AED, SAR, ...
    timezone      = Column(String(64), nullable=False)
    weekend_days  = Column(JSON, nullable=False, default=list)           # date.weekday() numbers
    payroll_pack  = Column(String(10), nullable=False)                   # india / uae / ksa / gulf
    registration  = Column(JSON, nullable=False, default=dict)           # PAN, TAN, PF code / trade licence, MOHRE id, CR, GOSI no.
    # Phase 6 B: labour-law rules, see FACTORY_RULES (factory, overtime 2x, hour limits, approval)
    rules         = Column(JSON, nullable=False, default=dict)
    address       = Column(Text, nullable=True)
    is_default    = Column(Boolean, nullable=False, default=False)
    is_active     = Column(Boolean, nullable=False, default=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    divisions = relationship("Division", back_populates="entity", order_by="Division.name")


class Division(Base):
    __tablename__ = "divisions"
    __table_args__ = (UniqueConstraint("entity_id", "name", name="uq_division_name"),)

    id         = Column(Integer, primary_key=True, index=True)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    name       = Column(String(100), nullable=False)
    code       = Column(String(20), nullable=True)
    is_active  = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    entity = relationship("LegalEntity", back_populates="divisions")


class HRScope(Base):
    """What one HR Head may see: an entity, narrowed by a division, a department and / or a site (§66 phase 6);
    all of one row's conditions apply together, several rows add up."""
    __tablename__ = "hr_scopes"
    __table_args__ = (UniqueConstraint("employee_id", "entity_id", "division_id", "department_id", "location_id",
                                       name="uq_hr_scope"),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False)
    division_id   = Column(Integer, ForeignKey("divisions.id", ondelete="CASCADE"), nullable=True)
    # RESTRICT: a row lost with its department or site would widen this HR user's access
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="RESTRICT"), nullable=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class EmployeeIdDocument(Base):
    """A passport, visa, residence ID (Emirates ID / Iqama), work permit, labour
    card, insurance or licence, with its expiry: alerts at 90 / 60 / 30 days."""
    __tablename__ = "employee_id_documents"

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind            = Column(String(20), nullable=False)
    number          = Column(SealedString(200), nullable=True)
    issuing_country = Column(String(2), nullable=True)
    issue_date      = Column(Date, nullable=True)
    expiry_date     = Column(Date, nullable=True, index=True)
    notes           = Column(String(300), nullable=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Phase 14 D: the document vault (a file, HR's check, who added it, replaced versions, shared with)
    status          = Column(String(10), nullable=False, default="verified")   # pending / verified / rejected
    reject_reason   = Column(String(300), nullable=True)
    verified_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    verified_at     = Column(DateTime, nullable=True)
    source          = Column(String(12), nullable=False, default="hr")         # hr / employee / preboarding
    file_stored     = Column(String(120), nullable=True)
    file_name       = Column(String(120), nullable=True)
    file_type       = Column(String(40), nullable=True)
    file_size       = Column(Integer, nullable=True)
    superseded      = Column(Boolean, nullable=False, default=False)          # a newer one of the kind replaced it
    shared_with     = Column(JSON, nullable=True)                              # manager ids HR shared it with
    restricted      = Column(Boolean, nullable=False, default=False)          # Phase 5: only HR who see restricted ones
    review_date     = Column(Date, nullable=True, index=True)                  # §77: HR re-checks it by this day


class MinimumWage(Base):
    """A state's minimum wage for a skill grade, from a date (basic + VDA), Phase 6 B.
    Payroll warns when someone is paid less."""
    __tablename__ = "minimum_wages"
    __table_args__ = (UniqueConstraint("state", "skill_grade", "effective_from", name="uq_min_wage"),)

    id             = Column(Integer, primary_key=True, index=True)
    state          = Column(String(40), nullable=False)        # e.g. "Maharashtra"
    skill_grade    = Column(String(20), nullable=False)        # SKILL_GRADES
    monthly        = Column(Float, nullable=True)
    daily          = Column(Float, nullable=True)
    effective_from = Column(Date, nullable=False)
    notes          = Column(String(200), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class OvertimeApproval(Base):
    """Overtime approved before it is worked (Phase 6 B): asked by the employee or
    set by their manager / HR; in a factory with ot_requires_approval only
    approved hours are paid."""
    __tablename__ = "overtime_approvals"
    __table_args__ = (Index("ix_overtime_approvals_employee_date", "employee_id", "date"),)   # load test (Stage 2)

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date         = Column(Date, nullable=False, index=True)
    hours        = Column(Float, nullable=False)
    reason       = Column(String(300), nullable=True)
    status       = Column(String(10), nullable=False, default="pending")   # pending / approved / rejected
    requested_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at   = Column(DateTime, nullable=True)
    note         = Column(String(300), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
