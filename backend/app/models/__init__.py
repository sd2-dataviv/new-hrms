from app.models.employee   import Employee
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.payroll    import OffCycleRun, PayrollRecord, PayrollRun, YtdFigure
from app.models.messaging  import MessageLog, WaSession
from app.models.imports    import ImportBatch
from app.models.integrations import ApiKey, ChatChannel, Connector, ConnectorRun, LedgerMap, Webhook, WebhookDelivery
from app.core.idempotency import IdempotencyRecord
from app.models.custom_field import CustomField
from app.models.workflow import ApprovalDelegation, ApprovalReminder, AutomationRule, AutomationRun
from app.models.approval_route import ApprovalFlow, ApprovalRoute   # §78 A
from app.models.journey import Journey, JourneyOwner, JourneyStep, JourneyTask, JourneyTemplate, TaskLink
from app.models.candidate import Candidate, CandidateLink, Offer
from app.models.preboarding import CandidateFile, JoinerDocument, Preboarding
from app.models.signatory import AuthorisedSignatory
from app.models.exit import ExitAlert, ExitCase
from app.models.expense import ExpenseClaim, ExpenseLine, TravelRequest
from app.models.tax import TaxDeclaration, TaxProof
from app.models.helpdesk import HelpArticle, HelpCategory, HelpCommittee, HelpDeflection, HelpMessage, HelpTicket
from app.models.asset import Asset, AssetCategory, AssetMovement
from app.models.profile_change import ProfileChangeRequest
from app.models.performance import CalibrationChange, PeerRequest, Pip, ReviewCycle, ReviewForm, ReviewTemplate  # Phase 15 B
from app.models.job import JobChange, PayGrade, PayRevision, PayRevisionLine   # Phase 15 D
from app.models.workforce import ApplicationStageEvent, EmploymentEvent       # §74 (§66 phase 8)
from app.models.succession import CriticalRole, Successor, TalentReview, TalentReviewDecision   # §74
from app.models.salary import EmployeeStructure, SalaryStructure                # Roadmap 26 D
from app.models.pay_inputs import PayDayAdjustment, PayInput, SalaryHold        # Roadmap 26 G, F
from app.models.payroll_check import PayrollCheck   # Phase 5 (ONB-06)
from app.models.payout import BankFileLayout, CompanyBankAccount, PayoutBatch, PayoutLine, PayoutResponse   # Roadmap 26 A, Phase 7
from app.models.bank_statement import BankStatement, BankStatementEntry   # §78 B
from app.models.incentive import (IncentiveLine, IncentiveMeasure, IncentivePlan,   # Phase 7 (§66)
                                  IncentivePlanVersion, IncentiveRun)
from app.models.dues import StatutoryChallan, StatutoryDue, TdsCertificate       # Roadmap 26 B, C
from app.models.payee import LowerDeductionCertificate, Payee, PayeeBill, TdsRate   # Roadmap 28 H
from app.models.advance import SalaryAdvance   # Roadmap 28 I
from app.models.benefits import (BenefitCard, BenefitChange, BenefitEndorsement, BenefitEnrolment,   # Roadmap 28 M
                                 BenefitPlan, Dependant)
from app.models.company_seal import CompanySeal   # Roadmap 28 O
from app.models.calendar_feed import CalendarFeed   # Roadmap 28 P
from app.models.benchmark import MarketMap, MarketRate, MarketSource, RegionMap   # Roadmap 28 Q
from app.models.recruit import (JobTemplate, Requisition, RequisitionComment, Vacancy, Applicant, ApplicantFile, Application, RecruitMessage, MeeraSession, RecruitLink, InterviewSlot, Interview, Scorecard, WalkInDrive, DriveToken, ChannelAccount, ChannelPost, Referral, InboundMail, ShortlistRequest, PanelSheet)  # Roadmap 29 B-F, §70
from app.models.recruit_campaign import RecruitCampaign, RecruitCampaignVacancy   # §78 K
from app.models.esign import SignEvent, SignLink, SignRequest, SignSigner, SignTemplate   # Roadmap 28 R
from app.models.survey import Survey, SurveyAnswer, SurveyInvite, SurveyQuestion, SurveyResponse  # Phase 16 A
from app.models.feed import Award, AwardNomination, FeedComment, FeedPost, FeedReaction, PostRead   # Phase 16 B
from app.models.sso import (SamlAssertionSeen, ScimGroup, ScimGroupMember, ScimGroupRole, ScimLink,  # 17 B, §66 6
                            SsoIdentity, SsoLoginState, SsoProvider)
from app.models.report_builder import ReportBuilderRun, SavedReport   # Phase 17 D
from app.models.security import AccountSecurity, LoginEvent, RecoveryCode, TrustedDevice   # Phase 17 A
from app.models.login_code import LoginCode   # roadmap §17: OTP sign-in and forgot password
from app.models.privacy import ConsentNotice, ConsentRecord, DataBreach, LegalHold, RetentionMark   # Phase 17 C
from app.models.okr import Feedback, FeedbackRequest, Objective, OkrCheckin, OneOnOne, OneOnOneItem   # Phase 15 C
from app.models.hiring import EmployeeCodeSeries
from app.models.probation import ProbationDecision, ProbationPolicy, ProbationReview
from app.models.internship import ApprenticeSite, Internship, InternshipGoal, InternshipReview
from app.models.shopfloor  import (CanteenMeal, EmployeeSkill, PieceRate, PPEIssue, ProductionEntry,
                                     ProductionLine, SafetyIncident, Skill)
from app.models.device     import BiometricDevice, Camera, DeviceOutage, FaceAlias, FaceServer, UnmatchedFace
from app.models.document   import Document
from app.models.audit_log  import AuditLog
from app.models.audit_log  import AuditChainAnchor                          # §78 H
from app.models.leave      import CompOffCredit, LeaveBalance, LeaveRequest, LeaveType
from app.models.hr_policy  import HRPolicy, PolicyAck
from app.models.refresh_token import RefreshToken
from app.models.task         import Task
from app.models.notification import Notification
from app.models.goal         import Goal
from app.models.department   import Department, Team
from app.models.app_setting  import AppSetting
from app.models.location     import Location
from app.models.holiday      import Holiday
from app.models.shift        import Shift, ShiftAssignment, WeeklyOffOverride
from app.models.timesheet    import AttendanceCorrection, TimeguardReview, TimesheetSignoff
from app.models.kiosk        import KioskDevice
from app.models.agency       import Agency
from app.models.report       import ReportRun, ReportSchedule
from app.models.compliance   import (AirTicketPayout, ContractorChallan, EmployeeAllowance, EmployeeLoan, EmployeeStatutory, FinalSettlement, StatutoryException,
                                     LoanRecovery, PayDeduction, PtExemption, StatutoryRate)
from app.models.org          import Division, EmployeeIdDocument, HRScope, LegalEntity, MinimumWage, OvertimeApproval

__all__ = [
    "AppSetting",
    "Location",
    "Holiday",
    "Shift",
    "ShiftAssignment",
    "AttendanceCorrection",
    "TimesheetSignoff",
    "TimeguardReview",
    "KioskDevice",
    "Agency",
    "ReportSchedule",
    "ReportRun",
    "LegalEntity",
    "Division",
    "HRScope",
    "EmployeeIdDocument",
    "MinimumWage",
    "StatutoryRate", "PtExemption",
    "EmployeeStatutory",
    "EmployeeLoan",
    "LoanRecovery",
    "PayDeduction",
    "ContractorChallan",
    "FinalSettlement",
    "EmployeeAllowance",
    "AirTicketPayout",
    "OvertimeApproval",
    "CompOffCredit",
    "WeeklyOffOverride",
    "RefreshToken",
    "Task",
    "Notification",
    "Goal",
    "Department",
    "Team",
    "Employee",
    "AttendanceLog",
    "AttendancePunch",
    "PayrollRecord", "OffCycleRun",
    "PayrollRun",
    "FaceServer",
    "Camera",
    "BiometricDevice",
    "DeviceOutage",
    "UnmatchedFace",
    "FaceAlias",
    "MessageLog",
    "ImportBatch",
    "ApiKey",
    "Webhook",
    "WebhookDelivery", "ChatChannel", "Connector", "ConnectorRun", "LedgerMap",
    "IdempotencyRecord",
    "CustomField",
    "ApprovalDelegation",
    "ApprovalReminder",
    "AutomationRule",
    "AutomationRun",
    "JourneyTemplate",
    "JourneyStep",
    "JourneyOwner",
    "Journey",
    "JourneyTask",
    "Candidate",
    "Offer",
    "CandidateLink",
    "Preboarding",
    "CandidateFile",
    "JoinerDocument",
    "TaskLink",
    "ExitCase",
    "ExitAlert",
    "ExpenseClaim",
    "ExpenseLine",
    "TravelRequest",
    "TaxDeclaration",
    "TaxProof",
    "HelpCategory",
    "HelpTicket",
    "HelpMessage",
    "HelpArticle",
    "HelpCommittee",
    "HelpDeflection",
    "AssetCategory",
    "Asset",
    "AssetMovement",
    "ProfileChangeRequest",
    "ReviewTemplate", "ReviewCycle", "ReviewForm", "PeerRequest", "CalibrationChange", "Pip",
    "JobTemplate", "Requisition", "Vacancy", "Applicant", "ApplicantFile", "Application", "RecruitMessage", "MeeraSession", "RecruitLink", "InterviewSlot", "Interview", "Scorecard", "WalkInDrive", "DriveToken", "ChannelAccount", "ChannelPost", "Referral", "InboundMail",
    "PayGrade", "JobChange", "PayRevision", "PayRevisionLine", "SalaryStructure", "EmployeeStructure", "PayInput", "PayDayAdjustment", "SalaryHold", "PayrollCheck", "BankFileLayout", "CompanyBankAccount", "PayoutBatch", "PayoutLine", "PayoutResponse", "IncentivePlan", "IncentivePlanVersion", "IncentiveMeasure", "IncentiveRun", "IncentiveLine", "StatutoryDue", "StatutoryChallan", "TdsCertificate", "Payee", "PayeeBill", "TdsRate", "LowerDeductionCertificate", "SalaryAdvance", "BenefitPlan", "Dependant", "BenefitEnrolment", "BenefitChange", "BenefitEndorsement", "BenefitCard", "CompanySeal", "CalendarFeed", "YtdFigure",
    "Survey", "SurveyQuestion", "SurveyInvite", "SurveyResponse", "SurveyAnswer",
    "FeedPost", "FeedReaction", "FeedComment", "PostRead", "Award", "AwardNomination",
    "SsoProvider", "SsoLoginState", "SsoIdentity", "ScimLink", "SamlAssertionSeen", "ScimGroup", "ScimGroupMember",
    "ScimGroupRole",
    "SavedReport", "ReportBuilderRun",
    "AccountSecurity", "RecoveryCode", "TrustedDevice", "LoginEvent", "LoginCode",
    "ConsentNotice", "ConsentRecord", "DataBreach", "LegalHold", "RetentionMark",
    "Objective", "OkrCheckin", "OneOnOne", "OneOnOneItem", "Feedback", "FeedbackRequest",
    "PieceRate",
    "ProductionEntry",
    "ProductionLine",
    "Skill",
    "EmployeeSkill",
    "CanteenMeal",
    "PPEIssue",
    "SafetyIncident",
    "Document",
    "AuditLog",
    "LeaveBalance",
    "LeaveRequest",
    "LeaveType",
    "HRPolicy",
    "PolicyAck",
    "AgentRun",
    "AgentItem",
]
from app.models.system_user  import PasswordLink, SystemUser                 # roadmap 20
from app.models.ai_action    import AiPendingAction                         # AI-1
from app.models.agent        import AgentItem, AgentRun                     # 47 B
from app.models.oauth        import OAuthClient, OAuthRequest, OAuthGrant, OAuthToken  # AI-3
from app.models.ai_trace     import AiTrace, AiEvalCase                      # AI-4
from app.models.ai_chat      import AiAttachment, AiConversation, AiMessage  # 51
from app.models.gate         import GatePass, MaterialItem, MaterialPass, Visitor   # roadmap 33
from app.models.supplies     import (SupplyAdjustment, SupplyBudget, SupplyCategory, SupplyItem,  # §76 (§66 phase 10)
                                     SupplyLedger, SupplyOrder, SupplyOrderCounter, SupplyOrderLine, SupplyRequest,
                                     SupplyRequestLine, SupplyStaff, SupplyStockLevel, SupplyStore, SupplySupplier)
from app.models.manpower     import HeadcountPlan, HeadcountPlanLine         # 34 B
from app.models.learning     import (Course, CourseAssignment, CourseItem, CourseRule, QuizAttempt,  # roadmap 34 J
                                     SessionAttendee, TrainingSession)
from app.models.learning_nudges import (LearningLease, LearningNudge, LearningNudgeRule,  # §75
                                        LearningOptout, LearningRecHide)
from app.models.lms          import LmsCompletion, LmsCourse, LmsSyncRun   # §75
from app.models.push         import PushSubscription                       # roadmap 34 E1
from app.models.field        import FieldPlace, FieldStaff, FieldVisit, LocationPoint   # roadmap 34 I1
from app.models.access_review import AccessReview, AccessReviewItem             # roadmap 34 K
from app.models.security_controls import (AuditDigest, ControlAttestation, ControlSnapshot,  # roadmap 35 B
                                        SecAction, SecReview, SecRisk, SecVendor)
from app.models.hr_access_role import HRAccessRole                         # roadmap 28 K
from app.models.contract_labour import (ContractAlert, ContractStatutoryFile, ContractWageCheck,  # roadmap 36
                                        ContractWorker, ContractWorkOrder)
from app.models.leaderboard import GoalUpdate, Leaderboard, LeaderboardSnapshot, TeamMetricSnapshot  # roadmap 43 C+D
from app.models.discipline import DisciplineCase, DisciplineEvent, DisciplinePenalty   # roadmap 43 B
from app.models.case_access import CaseRestriction                          # §78 C
from app.models.cctv import (CctvAction, CctvAlert, CctvCamera, CctvCameraOutage, CctvEvent,  # roadmap 68
                             CctvEvidence, CctvEvidenceAccess, CctvRule, CctvSource, CctvStaff, CctvZone)
from app.models.recruit import JobTemplateProposal, JobTemplateVersion           # §77 (§66 phase 11)
from app.models.privacy import PrivacyRequest                                     # §77
from app.models.disclosure import DisclosureAnswer, DisclosureForm, DisclosureRound   # §80 D7
