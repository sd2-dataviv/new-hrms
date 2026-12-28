"""
Phase 15 B: performance review cycles.

  ReviewTemplate     the rating scale (5 points by default, labels editable), the competencies, the text
                     questions, goals % against competencies %, whether there is a self review and peer feedback.
                     Two ready-made: staff (60 / 40) and shop floor (0 / 100, competency-only).
  ReviewCycle        the period, the templates (staff and shop floor), who is in it (entity / site / department /
                     worker type, joined before a cut-off; probation and notice left out), the due dates and the
                     status: draft -> open -> calibration -> released -> closed
  ReviewForm         one per person per cycle: the self answers, the manager's ratings and comments, the scores
                     (goals, competencies, overall), the proposed / calibrated / final rating, the potential (9-box),
                     the acknowledgement. status: self -> manager -> [approval] -> ready -> released -> acknowledged
                     (cancelled: left out at release). §78: a template's approval stages (up to 3) come between the
                     manager's review and ready; a return sends it back to the manager
  ReviewFormVersion  §78: every save and submit of the self answers or the manager's review (a draft by the same
                     person within 10 minutes replaces their last draft)
  PeerRequest        a peer the person nominated (up to 5), approved by the manager, then their answer
  CalibrationChange  a rating moved in calibration: from -> to, why, who, when
  Pip                a performance improvement plan: started by the manager, approved by HR; goals, support,
                     check-ins every 2 weeks, 30 / 60 / 90 days; the outcome set by the manager and approved by HR
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

SCALE_5 = [{"value": 1, "label": "Needs improvement"}, {"value": 2, "label": "Below expectations"},
           {"value": 3, "label": "Meets expectations"}, {"value": 4, "label": "Exceeds expectations"},
           {"value": 5, "label": "Outstanding"}]
TEMPLATE_KINDS = ("staff", "worker")
WORKER_TYPES = ("all", "worker", "staff")
CYCLE_STATUSES = ("draft", "open", "calibration", "released", "closed")
FORM_STATUSES = ("self", "manager", "approval", "ready", "released", "acknowledged", "cancelled")
STAGE_WHO = ("skip_manager", "department_head", "hr", "people")    # §78: who approves a stage
MAX_STAGES = 3
VERSION_PARTS = ("self", "manager")
VERSION_ACTIONS = ("draft", "submitted", "returned")
PEER_STATUSES = ("nominated", "approved", "answered", "declined", "rejected")
POTENTIALS = ("low", "medium", "high")
PIP_STATUSES = ("pending_hr", "active", "outcome_pending", "closed", "rejected")
PIP_OUTCOMES = ("successful", "extended", "not_successful")
PIP_LENGTHS = (30, 60, 90)
PIP_PROGRESS = ("on_track", "at_risk", "off_track")
DEFAULT_GUIDELINE = [10, 20, 40, 20, 10]        # % of people at 1..5: a warning only, never forced
MAX_PEERS = 5
MIN_PEERS_SHOWN = 3


class ReviewTemplate(Base):
    __tablename__ = "review_templates"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(120), nullable=False)
    kind          = Column(String(10), nullable=False, default="staff")          # staff / worker
    scale         = Column(JSON, nullable=False)                                  # [{value, label}]
    competencies  = Column(JSON, nullable=False, default=list)                    # [{key, name, description}]
    questions     = Column(JSON, nullable=False, default=list)                    # [{key, text}]
    goals_weight  = Column(Integer, nullable=False, default=60)                   # competencies = 100 - this
    self_review   = Column(Boolean, nullable=False, default=True)
    peer_feedback = Column(Boolean, nullable=False, default=False)
    is_active     = Column(Boolean, nullable=False, default=True)
    stages        = Column(JSON, nullable=True)                                   # §78: [{key, name, who, people}]
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReviewCycle(Base):
    __tablename__ = "review_cycles"

    id                 = Column(Integer, primary_key=True, index=True)
    name               = Column(String(120), nullable=False)
    period_start       = Column(Date, nullable=False)
    period_end         = Column(Date, nullable=False)
    template_id        = Column(Integer, ForeignKey("review_templates.id", ondelete="RESTRICT"), nullable=False)
    worker_template_id = Column(Integer, ForeignKey("review_templates.id", ondelete="SET NULL"), nullable=True)
    entity_ids         = Column(JSON, nullable=False, default=list)               # empty = all
    location_ids       = Column(JSON, nullable=False, default=list)
    department_ids     = Column(JSON, nullable=False, default=list)
    worker_type        = Column(String(10), nullable=False, default="all")         # all / worker / staff
    joined_before      = Column(Date, nullable=True)
    min_tenure_days    = Column(Integer, nullable=False, default=90, server_default="90")  # joined this long before period_end
    self_review       = Column(Boolean, nullable=False, default=True)             # HR can turn it off per cycle
    self_due           = Column(Date, nullable=True)
    peer_due           = Column(Date, nullable=True)
    manager_due        = Column(Date, nullable=False)
    calibration_due    = Column(Date, nullable=True)
    release_due        = Column(Date, nullable=True)
    guideline          = Column(JSON, nullable=True)                               # % at 1..5
    status             = Column(String(12), nullable=False, default="draft", index=True)
    created_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at         = Column(DateTime, nullable=False, default=datetime.utcnow)
    launched_at        = Column(DateTime, nullable=True)
    released_at        = Column(DateTime, nullable=True)
    released_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at          = Column(DateTime, nullable=True)

    template        = relationship("ReviewTemplate", foreign_keys=[template_id])
    worker_template = relationship("ReviewTemplate", foreign_keys=[worker_template_id])


class ReviewForm(Base):
    __tablename__ = "review_forms"
    __table_args__ = (UniqueConstraint("cycle_id", "employee_id", name="uq_review_form_person"),)

    id                   = Column(Integer, primary_key=True, index=True)
    cycle_id             = Column(Integer, ForeignKey("review_cycles.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id          = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    template_id          = Column(Integer, ForeignKey("review_templates.id", ondelete="RESTRICT"), nullable=False)
    manager_id           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    worker               = Column(Boolean, nullable=False, default=False)
    status               = Column(String(12), nullable=False, default="self", index=True)
    self_answers         = Column(JSON, nullable=True)        # {ratings: {key: n}, goal_ratings: {goal id: n}, answers: {key: text}}
    self_submitted_at    = Column(DateTime, nullable=True)
    manager_answers      = Column(JSON, nullable=True)        # {ratings: {key: n}, answers: {key: text}}
    manager_comment      = Column(Text, nullable=True)
    manager_submitted_at = Column(DateTime, nullable=True)
    manager_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    goals_pct            = Column(Float, nullable=True)       # weighted progress of the goals due in the period
    goals_score          = Column(Float, nullable=True)       # the same on the scale
    competency_score     = Column(Float, nullable=True)
    overall_score        = Column(Float, nullable=True)
    proposed_rating      = Column(Integer, nullable=True)
    potential            = Column(String(10), nullable=True)  # low / medium / high
    calibrated_rating    = Column(Integer, nullable=True)
    final_rating         = Column(Integer, nullable=True)
    released_at          = Column(DateTime, nullable=True)
    ack_at               = Column(DateTime, nullable=True)
    ack_comment          = Column(Text, nullable=True)
    disagreed            = Column(Boolean, nullable=False, default=False)
    ticket_id            = Column(Integer, ForeignKey("help_tickets.id", ondelete="SET NULL"), nullable=True)
    # §78: the stage now (1-based, while in approval); [{round, action, stages | step, stage, by, by_name, as, note, at}]
    approval_step        = Column(Integer, nullable=True)
    approval_history     = Column(JSON, nullable=True)
    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at           = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    cycle    = relationship("ReviewCycle", foreign_keys=[cycle_id])
    template = relationship("ReviewTemplate", foreign_keys=[template_id])
    employee = relationship("Employee", foreign_keys=[employee_id])
    manager  = relationship("Employee", foreign_keys=[manager_id])


class ReviewFormVersion(Base):
    __tablename__ = "review_form_versions"
    __table_args__ = (UniqueConstraint("form_id", "part", "number", name="uq_review_form_version"),)

    id      = Column(Integer, primary_key=True, index=True)
    form_id = Column(Integer, ForeignKey("review_forms.id", ondelete="CASCADE"), nullable=False)
    part    = Column(String(8), nullable=False)                    # self / manager
    number  = Column(Integer, nullable=False)                      # 1, 2, ... per form and part
    data    = Column(JSON, nullable=False)
    action  = Column(String(10), nullable=False, default="draft")  # draft / submitted / returned
    by_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    at      = Column(DateTime, nullable=False, default=datetime.utcnow)


class PeerRequest(Base):
    __tablename__ = "peer_requests"
    __table_args__ = (UniqueConstraint("form_id", "peer_id", name="uq_peer_request"),)

    id          = Column(Integer, primary_key=True, index=True)
    form_id     = Column(Integer, ForeignKey("review_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)  # reviewed
    peer_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    status      = Column(String(10), nullable=False, default="nominated", index=True)
    ratings     = Column(JSON, nullable=True)
    comment     = Column(Text, nullable=True)
    decided_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    answered_at = Column(DateTime, nullable=True)

    form = relationship("ReviewForm", foreign_keys=[form_id])
    peer = relationship("Employee", foreign_keys=[peer_id])


class CalibrationChange(Base):
    __tablename__ = "calibration_changes"

    id             = Column(Integer, primary_key=True, index=True)
    form_id        = Column(Integer, ForeignKey("review_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    from_rating    = Column(Integer, nullable=True)
    to_rating      = Column(Integer, nullable=True)
    from_potential = Column(String(10), nullable=True)
    to_potential   = Column(String(10), nullable=True)
    reason         = Column(String(500), nullable=False)
    changed_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class Pip(Base):
    __tablename__ = "pips"

    id                 = Column(Integer, primary_key=True, index=True)
    employee_id        = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    form_id            = Column(Integer, ForeignKey("review_forms.id", ondelete="SET NULL"), nullable=True)
    manager_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    reason             = Column(Text, nullable=False)
    goals              = Column(JSON, nullable=False, default=list)       # [{text}]
    support            = Column(Text, nullable=True)
    length_days        = Column(Integer, nullable=False, default=60)
    extended_days      = Column(Integer, nullable=False, default=0)
    start_date         = Column(Date, nullable=True)                      # set when HR approves
    end_date           = Column(Date, nullable=True)
    status             = Column(String(16), nullable=False, default="pending_hr", index=True)
    checkins           = Column(JSON, nullable=False, default=list)       # [{on, note, progress, by, by_name}]
    outcome            = Column(String(16), nullable=True)                # proposed, then decided
    outcome_note       = Column(Text, nullable=True)
    outcome_extend_days = Column(Integer, nullable=True)
    hr_by              = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hr_at              = Column(DateTime, nullable=True)
    hr_note            = Column(String(500), nullable=True)
    closed_at          = Column(DateTime, nullable=True)
    letter_document_id = Column(Integer, nullable=True)
    created_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at         = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    manager  = relationship("Employee", foreign_keys=[manager_id])
