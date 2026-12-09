"""
Roadmap 28 M: benefits and group insurance.

  BenefitPlan         a company's policy for a period: the type, insurer, TPA, cover, who is eligible, which
                      dependants, the premium table (data) and the employer / employee shares
  Dependant           a person's family member (relation, date of birth), with proof
  BenefitEnrolment    who a person has covered in a plan, from / to, and the year's premium (employer / employee)
  BenefitChange       a person's request (joining / the yearly window / a life event / leaving), pay HR decides
  BenefitEndorsement  a month's additions and deletions for the insurer, marked sent
  BenefitCard         the insurer's e-card, matched to a person
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base

PLAN_KINDS = {"health": "Group health (GMC)", "accident": "Group personal accident (GPA)",
              "life": "Group term life (GTL)", "medical_gulf": "Mandatory medical (Gulf)", "other": "Other"}
RELATIONS = {"spouse": "Spouse", "child": "Child", "father": "Father", "mother": "Mother",
             "father_in_law": "Father-in-law", "mother_in_law": "Mother-in-law"}
MEMBER_TYPES = ("self", "spouse", "child", "parent")
CHANGE_REASONS = ("joining", "window", "life_event", "exit", "hr")


class BenefitPlan(Base):
    __tablename__ = "benefit_plans"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    kind          = Column(String(14), nullable=False, default="health")
    name          = Column(String(120), nullable=False)
    insurer       = Column(String(120), nullable=True)
    policy_no     = Column(String(60), nullable=True)
    tpa_name      = Column(String(120), nullable=True)
    tpa_helpline  = Column(String(60), nullable=True)
    claim_url     = Column(String(300), nullable=True)
    valid_from    = Column(Date, nullable=False)
    valid_to      = Column(Date, nullable=False)
    cover_type    = Column(String(12), nullable=False, default="individual")   # individual / floater / ctc_multiple
    sum_insured   = Column(Float, nullable=True)
    ctc_multiple  = Column(Float, nullable=True)                              # term life: x the yearly CTC
    mandatory     = Column(Boolean, nullable=False, default=True)
    eligibility   = Column(JSON, nullable=False, default=dict)   # {employment_types, grade_ids, location_ids,
                                                                 #  after_probation, exclude_esi}
    dependants    = Column(JSON, nullable=False, default=dict)   # {spouse, children, child_age, parents}
    premium       = Column(JSON, nullable=False, default=dict)   # {mode, flat{}, bands[], gst, employer{}}
    top_ups       = Column(JSON, nullable=True)                  # [{code, label, sum_insured, premium}]
    recovery      = Column(String(8), nullable=False, default="monthly")       # monthly / once
    refund_on_exit = Column(Boolean, nullable=False, default=True)
    join_days     = Column(Integer, nullable=False, default=30)
    window_from   = Column(Date, nullable=True)
    window_to     = Column(Date, nullable=True)
    life_event_days = Column(Integer, nullable=False, default=30)
    file_layout   = Column(JSON, nullable=True)                  # the insurer's columns, in order
    is_active     = Column(Boolean, nullable=False, default=True)
    renewed_from_id = Column(Integer, ForeignKey("benefit_plans.id", ondelete="SET NULL"), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Dependant(Base):
    __tablename__ = "dependants"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    name        = Column(String(120), nullable=False)
    relation    = Column(String(14), nullable=False)
    date_of_birth = Column(Date, nullable=True)
    gender      = Column(String(10), nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class BenefitEnrolment(Base):
    __tablename__ = "benefit_enrolments"

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id       = Column(Integer, ForeignKey("benefit_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    dependant_ids = Column(JSON, nullable=False, default=list)
    top_up        = Column(String(20), nullable=True)
    from_date     = Column(Date, nullable=False)
    to_date       = Column(Date, nullable=True)                  # None: to the plan's end
    status        = Column(String(8), nullable=False, default="active")       # active / ended
    premium       = Column(JSON, nullable=True)                  # the year's working: members, base, gst, shares
    employer_year = Column(Float, nullable=False, default=0.0)
    employee_year = Column(Float, nullable=False, default=0.0)
    recovered_once = Column(Float, nullable=True)                # recovery "once": what was taken
    member_id     = Column(String(40), nullable=True)            # the insurer's member id
    change_id     = Column(Integer, ForeignKey("benefit_changes.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    plan = relationship("BenefitPlan")
    employee = relationship("Employee", foreign_keys=[employee_id])


class BenefitChange(Base):
    __tablename__ = "benefit_changes"

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id       = Column(Integer, ForeignKey("benefit_plans.id", ondelete="CASCADE"), nullable=False)
    action        = Column(String(8), nullable=False, default="enrol")        # enrol / change / leave
    reason        = Column(String(10), nullable=False, default="window")
    event         = Column(String(20), nullable=True)            # marriage / birth / adoption / other
    event_date    = Column(Date, nullable=True)
    effective     = Column(Date, nullable=False)
    dependant_ids = Column(JSON, nullable=False, default=list)
    top_up        = Column(String(20), nullable=True)
    document_id   = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    preview       = Column(JSON, nullable=True)                  # the premium it would mean
    status        = Column(String(10), nullable=False, default="requested")   # requested / approved / rejected / cancelled
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    reject_reason = Column(String(300), nullable=True)
    note          = Column(String(300), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    plan = relationship("BenefitPlan")
    employee = relationship("Employee", foreign_keys=[employee_id])


class BenefitEndorsement(Base):
    __tablename__ = "benefit_endorsements"

    id          = Column(Integer, primary_key=True, index=True)
    plan_id     = Column(Integer, ForeignKey("benefit_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    rows        = Column(JSON, nullable=False, default=list)
    additions   = Column(Integer, nullable=False, default=0)
    deletions   = Column(Integer, nullable=False, default=0)
    premium     = Column(Float, nullable=False, default=0.0)     # the additions less the deletions, pro rata
    sent_at     = Column(DateTime, nullable=True)
    sent_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class BenefitCard(Base):
    __tablename__ = "benefit_cards"

    id          = Column(Integer, primary_key=True, index=True)
    plan_id     = Column(Integer, ForeignKey("benefit_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    file_name   = Column(String(200), nullable=False)
    file_path   = Column(String(400), nullable=False)
    sha256      = Column(String(64), nullable=False)
    key_in_name = Column(String(40), nullable=True)              # the employee code / member id in the file name
    status      = Column(String(10), nullable=False, default="current")       # current / replaced
    uploaded_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = Column(DateTime, nullable=False, default=datetime.utcnow)
