"""
Roadmap 29 B–F: hiring before "selected" (requisitions, vacancies, applicants, Meera, interviews, channels).

  JobTemplate     per designation: description, questions (knock-out rules), skills with weights, rounds
  Requisition     a manager's / HR's ask for headcount: draft -> pending -> approved / rejected -> filled
  Vacancy         an open job (from a requisition or HR): criteria, pay band and what Meera may say
  Applicant       one person (resume, parsed fields, consent, retention), many applications
  ApplicantFile   a resume or other file (encrypted on disk via filestore)
  Application     an applicant x a vacancy: stage, score, answers, HR discussion
  RecruitMessage  the conversation with an applicant: web chat, WhatsApp, SMS, e-mail, HR notes
  MeeraSession    a website / WhatsApp chat with Meera (the candidate assistant)
  RecruitLink     a link a candidate opens without a login (book a slot, see status, delete my data)
  InterviewSlot   a time HR opened for a round; candidates book it
  Interview       one round for one application; Scorecard: one interviewer's marks
  WalkInDrive     a drive day at a site; DriveToken: a candidate's token and gate check-in
  ChannelAccount  a job portal's account (sealed settings); ChannelPost: a vacancy on one channel
  Referral        an employee's referral (bonus as a pay input once the person joins)
  InboundMail     a mail read by e-mail-in (portal alerts, forwarded CVs)
  ShortlistRequest  §70 (phase 4): applicants HR sent to the hiring manager, one row per send, with its due day
  PanelSheet      §70: one joint rating sheet per interview round, signed by every panel member
  JobTemplateVersion / JobTemplateProposal  §77: every saved version of a JD template; a manager's proposed change

No column here is named employee_id (org_scope would treat it as an employee's row).
"""
from datetime import datetime

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, SmallInteger,
                        String, Text, UniqueConstraint, text)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.core.fieldcrypt import SealedJSON

REQ_STATUSES = ("draft", "pending", "approved", "rejected", "cancelled", "filled")
VACANCY_STATUSES = ("draft", "open", "paused", "closed", "filled")
PAY_DISCLOSURE = ("none", "up_to", "range")
STAGES = ("applied", "screening", "hr_review", "shortlisted", "interview", "selected", "rejected", "withdrawn",
          "on_hold")
OPEN_STAGES = ("applied", "screening", "hr_review", "shortlisted", "interview", "on_hold")
HR_REASONS = ("out_of_band", "above_band", "notice", "knockout_review", "question", "asked_person",
              "low_confidence", "manual")
ROUND_KINDS = ("phone", "trade_test", "technical", "hr", "manager", "video")
MODES = ("in_person", "phone", "video")
INTERVIEW_STATUSES = ("scheduled", "done", "no_show", "cancelled")
CHANNELS = ("careers", "google", "meera", "whatsapp", "qr", "referral", "agency", "email", "walk_in", "talent_pool",
            "naukri", "naukrigulf", "indeed", "linkedin", "bayt", "apna", "workindia", "other",
            "internal")                                                   # §77: an employee applied themselves
CONNECTORS = ("naukri", "naukrigulf", "indeed", "linkedin", "bayt")
CHANNEL_KINDS = ("newspaper", "job_board", "intranet", "other")          # §80 D1: HR's named channels
ADVERT_STATUSES = ("none", "waiting", "approved", "changes")
SHORTLIST_DECISIONS = ("shortlist", "reject", "hr", "closed")
PRESCREEN_OUTCOMES = ("pass", "fail", "hold")
# §70: the coded reasons for a rejection (HR renames them in Hiring Settings; the codes stay)
REASON_DEFAULTS = [
    {"code": "not_shortlisted", "label": "Not Shortlisted"},
    {"code": "requirements", "label": "Does Not Meet the Requirements"},
    {"code": "interview", "label": "Not Successful at Interview"},
    {"code": "no_show", "label": "Did Not Attend"},
    {"code": "filled", "label": "Position Filled or Closed"},
    {"code": "knockout", "label": "Did Not Pass a Screening Question"},
    {"code": "other", "label": "Other"},
]
SYSTEM_REASONS = ("filled", "knockout", "other")             # used by the system: never removed


class JobTemplate(Base):
    __tablename__ = "job_templates"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    name          = Column(String(120), nullable=False)
    designation   = Column(String(100), nullable=False, index=True)
    description   = Column(Text, nullable=True)
    i18n          = Column(JSON, nullable=True)       # {"hi": {"title", "description"}, "ar": {...}}
    # [{id, text, i18n:{hi,ar}, kind: yes_no|number|choice|text, options:[], required, knockout:{op, value}|null}]
    questions     = Column(JSON, nullable=False, default=list)
    skills        = Column(JSON, nullable=False, default=list)   # [{name, weight 1-5, keywords:[]}]
    # [{name, kind, minutes, mode, interviewer_ids:[], scorecard:[criterion]}]
    rounds        = Column(JSON, nullable=False, default=list)
    experience_min = Column(Float, nullable=True)
    education     = Column(String(200), nullable=True)
    grade_id      = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    is_active     = Column(Boolean, nullable=False, default=True)
    version       = Column(Integer, nullable=False, default=1)                 # §77: the saved version in use
    file          = Column(JSON, nullable=True)                               # §77: the JD document {stored, name, type, size}
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class JobTemplateVersion(Base):
    """§77: a JD template as it was saved (fields and document); a restore saves it again as a new version."""
    __tablename__ = "job_template_versions"
    __table_args__ = (UniqueConstraint("template_id", "version", name="uq_job_template_version"),)

    id            = Column(Integer, primary_key=True, index=True)
    template_id   = Column(Integer, ForeignKey("job_templates.id", ondelete="CASCADE"), nullable=False, index=True)
    version       = Column(Integer, nullable=False)
    fields        = Column(JSON, nullable=False, default=dict)
    file          = Column(JSON, nullable=True)
    note          = Column(String(300), nullable=True)
    changed_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class JobTemplateProposal(Base):
    """§77: a manager's proposed change to a JD template; HR approves it (a new version) or returns it."""
    __tablename__ = "job_template_proposals"

    id            = Column(Integer, primary_key=True, index=True)
    template_id   = Column(Integer, ForeignKey("job_templates.id", ondelete="CASCADE"), nullable=False, index=True)
    base_version  = Column(Integer, nullable=False)
    changes       = Column(JSON, nullable=False, default=dict)                # only the fields that differ
    note          = Column(String(500), nullable=True)
    status        = Column(String(10), nullable=False, default="pending", index=True)  # pending / approved / returned / withdrawn
    proposed_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    decision_note = Column(String(500), nullable=True)
    version_made  = Column(Integer, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class Requisition(Base):
    __tablename__ = "requisitions"

    id            = Column(Integer, primary_key=True, index=True)
    number        = Column(String(20), nullable=False, unique=True)          # RQ-0001
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="RESTRICT"), nullable=False, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    designation   = Column(String(100), nullable=False)
    headcount     = Column(Integer, nullable=False, default=1)
    grade_id      = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    employment_type = Column(String(20), nullable=False, default="full_time")
    budget_monthly = Column(Float, nullable=True)                           # per head
    reason        = Column(String(20), nullable=False, default="new")         # new / replacement / seasonal
    replacing_id  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    justification = Column(Text, nullable=True)
    needed_by     = Column(Date, nullable=True)
    template_id   = Column(Integer, ForeignKey("job_templates.id", ondelete="SET NULL"), nullable=True)
    job_description = Column(Text, nullable=True)                           # §70: needed for a new position
    status        = Column(String(12), nullable=False, default="draft", index=True)
    raised_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approver_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    decision_note = Column(String(500), nullable=True)
    # 34 B: the headcount plan check at submit; over plan needs one extra approval level
    plan_id       = Column(Integer, ForeignKey("headcount_plans.id", ondelete="SET NULL"), nullable=True)
    over_plan_by  = Column(Integer, nullable=True)
    plan_check    = Column(JSON, nullable=True)
    # 48 B1: the company's business head approved it (only when the company asks for that stage)
    head_approved_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    head_approved_at = Column(DateTime, nullable=True)
    first_approved_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    first_approved_at = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class RequisitionComment(Base):
    """48 B1: a comment or recommendation from the managers above the one who raised it (or HR)."""
    __tablename__ = "requisition_comments"

    id             = Column(Integer, primary_key=True, index=True)
    requisition_id = Column(Integer, ForeignKey("requisitions.id", ondelete="CASCADE"), nullable=False, index=True)
    person_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    person_name    = Column(String(150), nullable=True)
    kind           = Column(String(15), nullable=False, default="comment")   # comment / recommend / not_recommend
    text           = Column(String(500), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class Vacancy(Base):
    __tablename__ = "vacancies"

    id            = Column(Integer, primary_key=True, index=True)
    code          = Column(String(20), nullable=False, unique=True)          # V-0001 (also the e-mail-in tag)
    requisition_id = Column(Integer, ForeignKey("requisitions.id", ondelete="SET NULL"), nullable=True, index=True)
    template_id   = Column(Integer, ForeignKey("job_templates.id", ondelete="SET NULL"), nullable=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="RESTRICT"), nullable=False, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    designation   = Column(String(100), nullable=False)
    title         = Column(String(150), nullable=False)
    description   = Column(Text, nullable=True)                               # public
    i18n          = Column(JSON, nullable=True)                               # {"hi": {"title", "description"}, ...}
    openings      = Column(Integer, nullable=False, default=1)
    employment_type = Column(String(20), nullable=False, default="full_time")
    shift_id      = Column(Integer, ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True)
    grade_id      = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    pay_basis     = Column(String(10), nullable=False, default="monthly")     # monthly / daily / ctc_year
    currency      = Column(String(3), nullable=False, default="INR")
    pay_min       = Column(Float, nullable=True)
    pay_target    = Column(Float, nullable=True)
    pay_max       = Column(Float, nullable=True)
    pay_disclosure = Column(String(8), nullable=False, default="none")        # what Meera / the page may say
    notice_max_days = Column(Integer, nullable=True)
    experience_min = Column(Float, nullable=True)
    education     = Column(String(200), nullable=True)
    questions     = Column(JSON, nullable=False, default=list)                # as JobTemplate.questions
    skills        = Column(JSON, nullable=False, default=list)
    rounds        = Column(JSON, nullable=False, default=list)
    status        = Column(String(8), nullable=False, default="draft", index=True)
    is_public     = Column(Boolean, nullable=False, default=True)             # on the careers page
    opens_on      = Column(Date, nullable=True)
    closes_on     = Column(Date, nullable=True)                               # Google for Jobs validThrough
    hiring_manager_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    recruiter_id  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    posting_budget = Column(JSON, nullable=True)                              # {channel: amount}
    referral_bonus = Column(Float, nullable=True)
    # §70: the hiring manager approves the advert (when the company switches it on); the hash is of what was approved
    advert_status = Column(String(10), nullable=False, default="none", server_default="none")
    advert_sha256 = Column(String(64), nullable=True)
    advert_asked_at = Column(DateTime, nullable=True)
    advert_decided_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    advert_decided_at = Column(DateTime, nullable=True)
    advert_note   = Column(String(500), nullable=True)
    date_changes  = Column(JSON, nullable=True)                               # [{field, from, to, reason, by, at}]
    instant_booking = Column(Boolean, nullable=False, default=False, server_default="false")  # book right after screening
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    location = relationship("Location")
    requisition = relationship("Requisition")


class Applicant(Base):
    __tablename__ = "applicants"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    name          = Column(String(120), nullable=False)
    phone         = Column(String(20), nullable=True, index=True)             # E.164
    email         = Column(String(120), nullable=True, index=True)
    phone_verified_at = Column(DateTime, nullable=True)
    language      = Column(String(5), nullable=False, default="en")
    city          = Column(String(100), nullable=True)
    experience_years = Column(Float, nullable=True)
    current_employer = Column(String(150), nullable=True)
    current_pay   = Column(Float, nullable=True)
    expected_pay  = Column(Float, nullable=True)
    notice_days   = Column(Integer, nullable=True)
    skills        = Column(JSON, nullable=False, default=list)
    education     = Column(JSON, nullable=False, default=list)
    employers     = Column(JSON, nullable=False, default=list)                # [{name, title, from, to}]
    certifications = Column(JSON, nullable=False, default=list)
    languages     = Column(JSON, nullable=False, default=list)
    resume_text   = Column(Text, nullable=True)
    parsed        = Column(JSON, nullable=True)                               # what the AI read, as it read it
    parse_status  = Column(String(10), nullable=False, default="none")        # none / parsed / failed / checked
    parse_confidence = Column(Float, nullable=True)
    embedding     = Column(JSON, nullable=True)                               # bge-m3 vector of the profile
    source        = Column(String(20), nullable=False, default="careers")
    source_detail = Column(String(150), nullable=True)
    agency_id     = Column(Integer, ForeignKey("agencies.id", ondelete="SET NULL"), nullable=True)
    referrer_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    former_employee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    internal_employee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)  # §77
    consent_at    = Column(DateTime, nullable=True)                           # this application's notice
    consent_version = Column(String(20), nullable=True)
    pool_consent  = Column(Boolean, nullable=False, default=False)            # contact me for future jobs
    pool_consent_at = Column(DateTime, nullable=True)
    last_activity_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    delete_after  = Column(Date, nullable=True, index=True)
    deletion_notice_at = Column(DateTime, nullable=True)
    erased_at     = Column(DateTime, nullable=True)
    tags          = Column(JSON, nullable=False, default=list)
    notes         = Column(Text, nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    files = relationship("ApplicantFile", back_populates="applicant", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="applicant", cascade="all, delete-orphan")


class ApplicantFile(Base):
    __tablename__ = "applicant_files"

    id            = Column(Integer, primary_key=True, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False, index=True)
    kind          = Column(String(12), nullable=False, default="resume")
    filename      = Column(String(200), nullable=False)
    path          = Column(String(400), nullable=False)
    mime          = Column(String(100), nullable=True)
    size          = Column(Integer, nullable=True)
    sha256        = Column(String(64), nullable=True)
    uploaded_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    applicant = relationship("Applicant", back_populates="files")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("applicant_id", "vacancy_id", name="uq_application_person_vacancy"),
                      Index("uq_application_reserve", "vacancy_id", "reserve_rank", unique=True,
                            postgresql_where=text("reserve_rank IS NOT NULL"),
                            sqlite_where=text("reserve_rank IS NOT NULL")))

    id            = Column(Integer, primary_key=True, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    stage         = Column(String(12), nullable=False, default="applied", index=True)
    source        = Column(String(20), nullable=False, default="careers")
    channel_post_id = Column(Integer, ForeignKey("channel_posts.id", ondelete="SET NULL"), nullable=True)
    campaign_id   = Column(Integer, ForeignKey("recruit_campaigns.id", ondelete="SET NULL"), nullable=True, index=True)  # §78 K
    answers       = Column(JSON, nullable=False, default=dict)                # {question id: answer}
    score         = Column(Integer, nullable=True)                            # 0-100 match
    score_detail  = Column(JSON, nullable=True)
    screening     = Column(String(10), nullable=False, default="pending")     # pending / asking / passed / failed / needs_hr
    knockout_failed = Column(String(60), nullable=True)                       # the question id that ended it
    hr_reason     = Column(String(20), nullable=True)
    summary       = Column(Text, nullable=True)                               # Meera's summary for HR
    expected_pay  = Column(Float, nullable=True)
    owner_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    meera_active  = Column(Boolean, nullable=False, default=True)             # False while HR has taken over
    candidate_id  = Column(Integer, ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True)
    outcome_reason = Column(String(300), nullable=True)                       # rejected / withdrawn: why
    told_at       = Column(DateTime, nullable=True)                           # the candidate was told the outcome
    # §70
    reason_code   = Column(String(30), nullable=True)                         # rejected: the coded reason (internal)
    prescreen     = Column(JSON, nullable=True)                               # HR's phone pre-screen {by, at, outcome, notes}
    regret_due_at = Column(DateTime, nullable=True)                           # a regret letter waits to go
    regret_sent_at = Column(DateTime, nullable=True)                          # it went (once)
    form          = Column(JSON, nullable=True)                               # the application form's extra answers
    form_submitted_at = Column(DateTime, nullable=True)
    reserve_rank  = Column(SmallInteger, nullable=True)                       # 2 / 3: the next choice after a decline
    selection_call = Column(JSON, nullable=True)                              # §80 D5: {on, by, by_name, feedback, recorded_by, at}
    applied_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    stage_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_message_at = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    applicant = relationship("Applicant", back_populates="applications")
    vacancy = relationship("Vacancy")


class RecruitMessage(Base):
    __tablename__ = "recruit_messages"

    id            = Column(Integer, primary_key=True, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True)
    session_id    = Column(Integer, ForeignKey("meera_sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    channel       = Column(String(10), nullable=False, default="web")         # web / whatsapp / sms / email / note
    author        = Column(String(10), nullable=False)                        # candidate / meera / hr / system
    hr_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    body          = Column(Text, nullable=False)
    meta          = Column(JSON, nullable=True)
    read_at       = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class MeeraSession(Base):
    __tablename__ = "meera_sessions"

    id            = Column(Integer, primary_key=True, index=True)
    token_sha256  = Column(String(64), nullable=True, unique=True)            # web chat; WhatsApp: by phone
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    channel       = Column(String(10), nullable=False, default="web")
    phone         = Column(String(20), nullable=True, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="SET NULL"), nullable=True)
    language      = Column(String(5), nullable=False, default="en")
    state         = Column(JSON, nullable=False, default=dict)                # step, vacancy, pending question …
    otp_sha256    = Column(String(64), nullable=True)
    otp_expires_at = Column(DateTime, nullable=True)
    otp_fails     = Column(Integer, nullable=False, default=0)
    verified_at   = Column(DateTime, nullable=True)
    ip            = Column(String(45), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_at       = Column(DateTime, nullable=False, default=datetime.utcnow)


class RecruitLink(Base):
    __tablename__ = "recruit_links"

    id            = Column(Integer, primary_key=True, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=True)
    purpose       = Column(String(10), nullable=False)                        # book / status / erase
    token_sha256  = Column(String(64), nullable=False, unique=True)
    expires_at    = Column(DateTime, nullable=False)
    used_at       = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class InterviewSlot(Base):
    __tablename__ = "interview_slots"

    id            = Column(Integer, primary_key=True, index=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    round_no      = Column(Integer, nullable=False, default=1)
    starts_at     = Column(DateTime, nullable=False, index=True)              # UTC
    minutes       = Column(Integer, nullable=False, default=30)
    capacity      = Column(Integer, nullable=False, default=1)
    booked        = Column(Integer, nullable=False, default=0)
    mode          = Column(String(10), nullable=False, default="in_person")
    place         = Column(String(300), nullable=True)                        # address or video link
    interviewer_ids = Column(JSON, nullable=False, default=list)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class Interview(Base):
    __tablename__ = "interviews"

    id            = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    slot_id       = Column(Integer, ForeignKey("interview_slots.id", ondelete="SET NULL"), nullable=True)
    round_no      = Column(Integer, nullable=False, default=1)
    round_name    = Column(String(100), nullable=False)
    kind          = Column(String(12), nullable=False, default="hr")
    mode          = Column(String(10), nullable=False, default="in_person")
    starts_at     = Column(DateTime, nullable=False, index=True)              # UTC
    minutes       = Column(Integer, nullable=False, default=30)
    place         = Column(String(300), nullable=True)
    interviewer_ids = Column(JSON, nullable=False, default=list)
    status        = Column(String(10), nullable=False, default="scheduled", index=True)
    booked_by     = Column(String(10), nullable=False, default="hr")           # hr / candidate
    result        = Column(String(6), nullable=True)                          # pass / fail / hold
    reminders     = Column(JSON, nullable=False, default=dict)                # {"day": iso, "2h": iso}
    reschedules   = Column(Integer, nullable=False, default=0)
    # §70: who meets the candidate at the door, the panel's replies, the candidate's confirmation
    reception_ids = Column(JSON, nullable=True)
    panel_replies = Column(JSON, nullable=True)                               # {"<id>": {reply, note, at}}
    confirmed_at  = Column(DateTime, nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    application = relationship("Application")
    scorecards = relationship("Scorecard", back_populates="interview", cascade="all, delete-orphan")


class Scorecard(Base):
    __tablename__ = "scorecards"
    __table_args__ = (UniqueConstraint("interview_id", "interviewer_id", name="uq_scorecard_interviewer"),)

    id            = Column(Integer, primary_key=True, index=True)
    interview_id  = Column(Integer, ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False, index=True)
    interviewer_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    ratings       = Column(JSON, nullable=False, default=list)                # [{criterion, score 1-5, note}]
    overall       = Column(Integer, nullable=True)                            # 1-5
    recommendation = Column(String(10), nullable=True)                        # strong_yes / yes / no / strong_no
    note          = Column(Text, nullable=True)
    submitted_at  = Column(DateTime, nullable=True)

    interview = relationship("Interview", back_populates="scorecards")


class WalkInDrive(Base):
    __tablename__ = "walkin_drives"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False)
    title         = Column(String(150), nullable=False)
    vacancy_ids   = Column(JSON, nullable=False, default=list)
    day           = Column(Date, nullable=False, index=True)
    starts        = Column(String(5), nullable=False, default="09:00")
    ends          = Column(String(5), nullable=False, default="17:00")
    capacity      = Column(Integer, nullable=False, default=100)
    venue         = Column(String(300), nullable=True)
    status        = Column(String(10), nullable=False, default="planned")     # planned / running / done / cancelled
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class DriveToken(Base):
    __tablename__ = "drive_tokens"
    __table_args__ = (UniqueConstraint("drive_id", "number", name="uq_drive_token_number"),)

    id            = Column(Integer, primary_key=True, index=True)
    drive_id      = Column(Integer, ForeignKey("walkin_drives.id", ondelete="CASCADE"), nullable=False, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    number        = Column(Integer, nullable=False)
    code          = Column(String(32), nullable=False, unique=True)           # in the QR
    status        = Column(String(10), nullable=False, default="issued")      # issued / checked_in / tested / done / no_show
    checked_in_at = Column(DateTime, nullable=True)
    test_marks    = Column(JSON, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class ChannelAccount(Base):
    __tablename__ = "channel_accounts"
    __table_args__ = (UniqueConstraint("entity_id", "channel", name="uq_channel_account"),)

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    channel       = Column(String(20), nullable=False)
    enabled       = Column(Boolean, nullable=False, default=False)
    config        = Column(SealedJSON, nullable=True)                         # API keys, account ids (sealed)
    status        = Column(String(20), nullable=True)                         # ok / error / not_tested
    last_error    = Column(String(500), nullable=True)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class ChannelPost(Base):
    __tablename__ = "channel_posts"
    __table_args__ = (UniqueConstraint("vacancy_id", "channel", "channel_name", name="uq_channel_post"),)

    id            = Column(Integer, primary_key=True, index=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    channel       = Column(String(20), nullable=False)
    channel_name  = Column(String(80), nullable=False, default="", server_default="")   # §80 D1: a named channel ("other")
    status        = Column(String(10), nullable=False, default="draft")       # draft / live / manual / failed / closed
    external_id   = Column(String(120), nullable=True)
    url           = Column(String(500), nullable=True)
    cost          = Column(Float, nullable=True)
    currency      = Column(String(3), nullable=True)
    error         = Column(String(500), nullable=True)
    meta          = Column(JSON, nullable=True)
    posted_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    posted_at     = Column(DateTime, nullable=True)
    closed_at     = Column(DateTime, nullable=True)
    runs_from     = Column(Date, nullable=True)                               # §70: the planned run on this channel
    runs_to       = Column(Date, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class Referral(Base):
    __tablename__ = "referrals"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="CASCADE"), nullable=False)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    referrer_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    note          = Column(String(500), nullable=True)
    status        = Column(String(12), nullable=False, default="submitted")   # submitted / in_process / joined / bonus_due / bonus_paid / closed
    bonus_amount  = Column(Float, nullable=True)
    bonus_due_on  = Column(Date, nullable=True)                               # joining + the vacancy's wait (90 days)
    pay_input_id  = Column(Integer, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class InboundMail(Base):
    __tablename__ = "inbound_mails"

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    message_id    = Column(String(300), nullable=False, unique=True)
    sender        = Column(String(200), nullable=True)
    subject       = Column(String(300), nullable=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="SET NULL"), nullable=True)
    applicant_id  = Column(Integer, ForeignKey("applicants.id", ondelete="SET NULL"), nullable=True)
    channel       = Column(String(20), nullable=True)                         # the portal it came from
    status        = Column(String(10), nullable=False, default="new")         # new / made / duplicate / skipped / failed
    error         = Column(String(500), nullable=True)
    received_at   = Column(DateTime, nullable=False, default=datetime.utcnow)


class ShortlistRequest(Base):
    """§70: HR sent this application to the hiring manager; one row per send (a second send is a new request)."""
    __tablename__ = "shortlist_requests"

    id            = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id    = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    manager_id    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    sent_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    sent_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    note          = Column(String(500), nullable=True)
    due_on        = Column(Date, nullable=False, index=True)
    decision      = Column(String(10), nullable=True)                         # null: open; shortlist / reject / hr / closed
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    reason_code   = Column(String(30), nullable=True)
    decision_note = Column(String(500), nullable=True)

    application = relationship("Application")


class PanelSheet(Base):
    """§70: the panel's one rating sheet for an interview round; final when every panel member has signed it."""
    __tablename__ = "panel_sheets"

    id            = Column(Integer, primary_key=True, index=True)
    interview_id  = Column(Integer, ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False, unique=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    traits        = Column(JSON, nullable=False, default=list)                # [{key, label}] as when it was started
    ratings       = Column(JSON, nullable=False, default=list)                # [{trait, score 1-5, note}]
    total         = Column(Integer, nullable=True)
    max_total     = Column(Integer, nullable=True)
    band          = Column(String(40), nullable=True)
    comments      = Column(Text, nullable=True)
    recommendation = Column(String(10), nullable=True)
    signatures    = Column(JSON, nullable=False, default=list)                # [{id, name, at, sha256}]
    status        = Column(String(8), nullable=False, default="draft")        # draft / final
    version       = Column(Integer, nullable=False, default=1)
    updated_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    finalised_at  = Column(DateTime, nullable=True)
