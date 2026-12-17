import { lazy, Suspense } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import ProtectedRoute from './components/ProtectedRoute'
import Layout from './components/Layout'
import Login from './pages/Login'
import ForgotPassword from './pages/ForgotPassword'   // roadmap 17: public, no app shell
import SetPassword from './pages/SetPassword'         // roadmap 20: the invitation link, public
import SystemLogin from './pages/system/SystemLogin'  // roadmap 20: the system root
import SystemConsole from './pages/system/SystemConsole'
import Dashboard from './pages/Dashboard'
import MyDashboard from './pages/MyDashboard'
import ManagerDashboard from './pages/ManagerDashboard'
import { useAuth } from './context/AuthContext'
import Employees from './pages/Employees'
import EmployeeDetail from './pages/EmployeeDetail'
import Attendance from './pages/Attendance'
import CameraLog from './pages/CameraLog'
import Payroll from './pages/Payroll'
import Documents from './pages/Documents'
import Analytics from './pages/Analytics'
import AuditLogs from './pages/AuditLogs'
import Attrition from './pages/Attrition'
import Leaves from './pages/Leaves'
import HRPolicies from './pages/HRPolicies'
import Reviews from './pages/Reviews'
import FaceAttendance from './pages/FaceAttendance'
import Shifts from './pages/Shifts'
import Punch from './pages/Punch'
import Kiosk from './pages/Kiosk'
import Agencies from './pages/Agencies'
import Reports from './pages/Reports'
import Organisation from './pages/Organisation'
import Messaging from './pages/Messaging'
import ShopFloor from './pages/ShopFloor'
import Timesheets from './pages/Timesheets'
import OAuthConsent from './pages/OAuthConsent'   // AI-3
import AiInsights from './pages/AiInsights'       // AI-4
import AgentInbox from './pages/AgentInbox'       // 47 B
import FactoryDashboard from './pages/FactoryDashboard'
import Inbox from './pages/Inbox'
import Journeys, { JourneyDetail } from './pages/Journeys'
import Probation, { ProbationReview, ProbationPerson } from './pages/Probation'
import Interns, { InternDetail } from './pages/Interns'
import Joiners, { JoinerDetail } from './pages/Joiners'
import OfferLink from './pages/OfferLink'
import JoinLink from './pages/JoinLink'
import Exits, { ExitDetail } from './pages/Exits'
import MyExit from './pages/MyExit'
import Alumni from './pages/Alumni'
import Expenses from './pages/Expenses'
import MyTax from './pages/MyTax'
import MyBenefits from './pages/MyBenefits'
import TaxAdmin, { TaxDeclarationPage } from './pages/TaxAdmin'
import ExpenseClaim from './pages/ExpenseClaim'
import ExpenseTrip from './pages/ExpenseTrip'
import Help, { HelpArticlePage } from './pages/Help'
import HelpTicket from './pages/HelpTicket'
import Helpdesk from './pages/Helpdesk'
import MyAssets from './pages/MyAssets'
import Gate from './pages/Gate'               // Roadmap 33
import GateDesk from './pages/GateDesk'
import Assets from './pages/Assets'
import AssetDetail from './pages/AssetDetail'
import MyDocuments from './pages/MyDocuments'
import PolicyRead from './pages/PolicyRead'
import DocumentsCheck from './pages/DocumentsCheck'
import MyProfile from './pages/MyProfile'                 // Phase 14 F
import InstallApp from './pages/InstallApp'               // roadmap 34 E1
import ProfileChanges from './pages/ProfileChanges'
import Directory from './pages/Directory'
import OrgChart from './pages/OrgChart'
import Performance from './pages/Performance'             // Phase 15 B
import ReviewCycle from './pages/ReviewCycle'
import ReviewForm from './pages/ReviewForm'
import PipPage from './pages/PipPage'
import JobChanges from './pages/JobChanges'               // Phase 15 D
import PayGrades from './pages/PayGrades'
import SalaryStructures from './pages/SalaryStructures'
import PayRevisions from './pages/PayRevisions'
import PayRevision from './pages/PayRevision'
import Surveys from './pages/Surveys'                     // Phase 16 A
import SurveyAnswer from './pages/SurveyAnswer'
import Feed from './pages/Feed'                           // Phase 16 B
import Awards from './pages/Awards'
import SsoSettings from './pages/SsoSettings'             // Phase 17 B
import SsoCallback from './pages/SsoCallback'
import ReportBuilder from './pages/ReportBuilder'         // Phase 17 D
import ReportCheck from './pages/ReportCheck'           // 35 A
import Security from './pages/Security'                   // Phase 17 A
import Privacy from './pages/Privacy'                     // Phase 17 C
import Okrs from './pages/Okrs'                           // Phase 15 C
import OkrDetail from './pages/OkrDetail'
import Feedback from './pages/Feedback'
import OneOnOnes from './pages/OneOnOnes'
import OneOnOne from './pages/OneOnOne'
import LoadingSpinner from './components/LoadingSpinner'
import NativeApp from './components/NativeApp'   // 34 E2: the phone app
const Billing = lazy(() => import('./pages/Billing'))   // 34 D
// Roadmap 28 R: loaded when first opened (keeps the main bundle under the offline cache's size limit)
const Agreements = lazy(() => import('./pages/Agreements'))
const AgreementPage = lazy(() => import('./pages/Agreements').then((m) => ({ default: m.AgreementPage })))
const AgreementWizard = lazy(() => import('./pages/AgreementWizard'))
const SignLink = lazy(() => import('./pages/SignLink'))
const LetterToSign = lazy(() => import('./pages/LetterToSign'))   // 48 A5
// Roadmap 29 D/E: the candidate's public pages (no sign-in)
const Careers = lazy(() => import('./pages/Careers'))
const CareersJob = lazy(() => import('./pages/CareersJob'))
const CareersStatus = lazy(() => import('./pages/CareersStatus'))
const InterviewBook = lazy(() => import('./pages/InterviewBook'))
const DriveToken = lazy(() => import('./pages/DriveToken'))
// Roadmap 29: Hiring (tabs in pages/hiring/HiringLayout.jsx TABS)
const HiringLayout = lazy(() => import('./pages/hiring/HiringLayout'))
const HiringVacancies = lazy(() => import('./pages/hiring/Vacancies'))
const HiringVacancyForm = lazy(() => import('./pages/hiring/VacancyForm'))
const HiringVacancyPage = lazy(() => import('./pages/hiring/VacancyPage'))
const HiringApplicant = lazy(() => import('./pages/hiring/ApplicantPage'))
const HiringApplication = lazy(() => import('./pages/hiring/ApplicationRedirect'))
const HiringRequisitions = lazy(() => import('./pages/hiring/Requisitions'))
const HiringTemplates = lazy(() => import('./pages/hiring/Templates'))
const HiringPool = lazy(() => import('./pages/hiring/TalentPool'))
const HiringSettings = lazy(() => import('./pages/hiring/HiringSettings'))
const HiringInterviews = lazy(() => import('./pages/hiring/Interviews'))
const HiringSlots = lazy(() => import('./pages/hiring/Slots'))
const HiringScorecard = lazy(() => import('./pages/hiring/Scorecard'))
const HiringDrives = lazy(() => import('./pages/hiring/Drives'))
const HiringDrivePage = lazy(() => import('./pages/hiring/DrivePage'))
// Roadmap 29 D/F/G: conversations, channels, referrals, reports; the employee's Jobs & referrals; the agency link
const HiringConversations = lazy(() => import('./pages/hiring/Conversations'))
const HiringChannels = lazy(() => import('./pages/hiring/Channels'))
const HiringReferrals = lazy(() => import('./pages/hiring/Referrals'))
const HiringReports = lazy(() => import('./pages/hiring/Reports'))
const JobsReferrals = lazy(() => import('./pages/JobsReferrals'))
const Manpower = lazy(() => import('./pages/Manpower'))          // 34 B
const Learning = lazy(() => import('./pages/Learning'))          // 34 J
const LearningPlayer = lazy(() => import('./pages/LearningPlayer'))
const LearningAdmin = lazy(() => import('./pages/LearningAdmin'))
const LearningCourseEditor = lazy(() => import('./components/LearningCourseEditor'))
const AccessReview = lazy(() => import('./pages/AccessReview'))   // 34 K
const Field = lazy(() => import('./pages/Field'))                // 34 I1
const FieldTeam = lazy(() => import('./pages/FieldTeam'))
const TeamEfficiency = lazy(() => import('./pages/TeamEfficiency'))   // 43 D
const EmploymentRelations = lazy(() => import('./pages/EmploymentRelations'))   // 43 B
const MyCases = lazy(() => import('./pages/MyCases'))
const SecurityControls = lazy(() => import('./pages/SecurityControls'))   // 35 B
const HRAccessRoles = lazy(() => import('./pages/HRAccessRoles'))   // 28 K
const SecurityRegisters = lazy(() => import('./pages/SecurityRegisters'))
const CertificateCheck = lazy(() => import('./pages/CertificateCheck'))
const AgencyLink = lazy(() => import('./pages/AgencyLink'))
// big HR pages load when first opened (offline cache size limit)
const ContractLabour = lazy(() => import('./pages/ContractLabour'))
const Integrations = lazy(() => import('./pages/Integrations'))
const Compliance = lazy(() => import('./pages/Compliance'))
const SalaryBenchmarks = lazy(() => import('./pages/SalaryBenchmarks'))
const ReportEditor = lazy(() => import('./pages/ReportEditor'))
const PrivacyAdmin = lazy(() => import('./pages/PrivacyAdmin'))
const SurveysAdmin = lazy(() => import('./pages/SurveysAdmin'))
const SurveyResults = lazy(() => import('./pages/SurveyResults'))
const Devices = lazy(() => import('./pages/Devices'))
const BulkImport = lazy(() => import('./pages/BulkImport'))
const LLMQuery = lazy(() => import('./pages/LLMQuery'))
const Workflow = lazy(() => import('./pages/Workflow'))
const later = (el) => <Suspense fallback={<LoadingSpinner />}>{el}</Suspense>

/**
 * /dashboard is one route with two faces: admins get the organisation view,
 * employees get their own. Keeping a single path means no redirect flash and
 * no broken bookmark when a user's role changes.
 */
function RoleDashboard() {
  const { user } = useAuth()
  if (user?.role === 'admin') return <Dashboard />
  if (user?.role === 'manager') return <ManagerDashboard />
  return <MyDashboard />
}

export default function App() {
  return (
    <AuthProvider>
      <NativeApp />
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/set-password" element={<SetPassword />} />
        {/* Roadmap 20: the system console (its own sign-in and token; no employee data) */}
        <Route path="/system/login" element={<SystemLogin />} />
        <Route path="/system" element={<SystemConsole />} />
        <Route path="/sso/callback" element={<SsoCallback />} />
        {/* AI-3: an outside AI app asks to connect (signs in first when needed) */}
        <Route path="/oauth/consent" element={<OAuthConsent />} />
        {/* The shared tablet: no sign-in, a paired device token instead */}
        <Route path="/kiosk" element={<Kiosk />} />
        {/* Phase 11 B: the candidate's offer, opened from WhatsApp / SMS: no sign-in, no app shell */}
        <Route path="/offer/:token" element={<OfferLink />} />
        {/* Phase 11 C: pre-boarding (details, bank, IDs, documents, face photos, consent), same kind of link */}
        <Route path="/join/:token" element={<JoinLink />} />
        {/* Roadmap 28 R: someone outside the app signs a document (a code to their phone or email first) */}
        <Route path="/sign/:token" element={later(<SignLink />)} />
        {/* Roadmap 29 D/E: careers page, job + apply, the candidate's status link, interview booking, drive token */}
        <Route path="/careers/link/:token" element={later(<CareersStatus />)} />
        <Route path="/careers/:entityId" element={later(<Careers />)} />
        <Route path="/careers/:entityId/jobs/:code" element={later(<CareersJob />)} />
        <Route path="/interview/token/:code" element={later(<DriveToken />)} />
        <Route path="/interview/:token" element={later(<InterviewBook />)} />
        {/* Roadmap 29 F: a recruitment agency submits candidates for one vacancy (no sign-in) */}
        <Route path="/hiring/agency/:token" element={later(<AgencyLink />)} />
        <Route path="/certificate/:number" element={later(<CertificateCheck />)} />{/* 34 J: the QR check */}
        <Route
          path="/"
          element={
            <ProtectedRoute>
              <Layout />
            </ProtectedRoute>
          }
        >
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="dashboard" element={<RoleDashboard />} />
          {/* Phase 10 B: what waits for this person (empty for most employees) */}
          <Route path="inbox" element={<Inbox />} />
          <Route path="letters/:id" element={later(<LetterToSign />)} />

          {/* Self-service — an employee sees only their own records here,
              enforced server-side on every request. */}
          <Route path="punch" element={<Punch />} />
          <Route path="attendance" element={<Attendance />} />
          <Route path="camera-log" element={<CameraLog />} />
          <Route path="payroll" element={<Payroll />} />
          <Route path="documents" element={<Documents />} />
          <Route path="leaves" element={<Leaves />} />
          <Route path="hr-policies" element={<HRPolicies />} />

          {/* Organisation-wide — admin only. */}
          <Route path="employees" element={<ProtectedRoute adminOnly><Employees /></ProtectedRoute>} />
          <Route path="employees/import" element={<ProtectedRoute adminOnly>{later(<BulkImport />)}</ProtectedRoute>} />
          <Route path="employees/:id" element={<ProtectedRoute adminOnly><EmployeeDetail /></ProtectedRoute>} />
          <Route path="analytics" element={<ProtectedRoute adminOnly><Analytics /></ProtectedRoute>} />
          <Route path="llm-query" element={<ProtectedRoute adminOnly>{later(<LLMQuery />)}</ProtectedRoute>} />
          <Route path="ai-insights" element={<ProtectedRoute adminOnly><AiInsights /></ProtectedRoute>} />
          <Route path="agents" element={<ProtectedRoute adminOnly><AgentInbox /></ProtectedRoute>} />
          <Route path="attrition" element={<ProtectedRoute adminOnly><Attrition /></ProtectedRoute>} />
          <Route path="audit-logs" element={<ProtectedRoute adminOnly><AuditLogs /></ProtectedRoute>} />
          <Route path="billing" element={<ProtectedRoute adminOnly>{later(<Billing />)}</ProtectedRoute>} />{/* 34 D */}
          <Route path="reviews" element={<ProtectedRoute adminOnly><Reviews /></ProtectedRoute>} />
          <Route path="face-attendance" element={<ProtectedRoute adminOnly><FaceAttendance /></ProtectedRoute>} />
          <Route path="shifts" element={<ProtectedRoute adminOnly><Shifts /></ProtectedRoute>} />
          <Route path="agencies" element={<ProtectedRoute adminOnly><Agencies /></ProtectedRoute>} />
          <Route path="contract-labour" element={<ProtectedRoute adminOnly>{later(<ContractLabour />)}</ProtectedRoute>} />
          <Route path="reports" element={<ProtectedRoute adminOnly><Reports /></ProtectedRoute>} />
          <Route path="organisation" element={<ProtectedRoute adminOnly><Organisation /></ProtectedRoute>} />
          <Route path="devices" element={<ProtectedRoute adminOnly>{later(<Devices />)}</ProtectedRoute>} />
          <Route path="messaging" element={<ProtectedRoute adminOnly><Messaging /></ProtectedRoute>} />
          <Route path="integrations" element={<ProtectedRoute adminOnly>{later(<Integrations />)}</ProtectedRoute>} />
          <Route path="report-builder/new" element={<ProtectedRoute adminOnly>{later(<ReportEditor />)}</ProtectedRoute>} />
          <Route path="report-builder/check/:key" element={<ProtectedRoute adminOnly><ReportCheck /></ProtectedRoute>} />
          <Route path="report-builder" element={<ProtectedRoute roles={['admin', 'manager']}><ReportBuilder /></ProtectedRoute>} />
          <Route path="report-builder/:id" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<ReportEditor />)}</ProtectedRoute>} />
          <Route path="security" element={<Security />} />
          <Route path="security/controls" element={<ProtectedRoute adminOnly>{later(<SecurityControls />)}</ProtectedRoute>} />{/* 35 B */}
          <Route path="security/registers" element={<ProtectedRoute adminOnly>{later(<SecurityRegisters />)}</ProtectedRoute>} />
          <Route path="settings/roles" element={<ProtectedRoute adminOnly>{later(<HRAccessRoles />)}</ProtectedRoute>} />{/* 28 K */}
          <Route path="privacy/admin" element={<ProtectedRoute adminOnly>{later(<PrivacyAdmin />)}</ProtectedRoute>} />
          <Route path="privacy" element={<Privacy />} />
          <Route path="sso-settings" element={<ProtectedRoute adminOnly><SsoSettings /></ProtectedRoute>} />
          {/* Managers (their direct reports) and HR. */}
          <Route path="timesheets" element={<ProtectedRoute roles={['admin', 'manager']}><Timesheets /></ProtectedRoute>} />
          <Route path="compliance" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<Compliance />)}</ProtectedRoute>} />
          <Route path="shop-floor" element={<ProtectedRoute roles={['admin', 'manager']}><ShopFloor /></ProtectedRoute>} />
          <Route path="factory" element={<ProtectedRoute roles={['admin', 'manager']}><FactoryDashboard /></ProtectedRoute>} />
          {/* Phase 10 C: stand-ins (managers + HR); reminders and automations (HR) */}
          <Route path="workflow" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<Workflow />)}</ProtectedRoute>} />
          {/* Phase 11 A: journeys. Everyone signed in (my tasks); people / templates / owners by role, checked server-side */}
          <Route path="journeys" element={<Journeys />} />
          <Route path="journeys/:id" element={<JourneyDetail />} />
          {/* Phase 12: probation. HR and managers (an employee sees their own status), checked server-side */}
          <Route path="probation" element={<Probation />} />
          <Route path="probation/reviews/:id" element={<ProbationReview />} />
          <Route path="probation/employees/:id" element={<ProbationPerson />} />
          {/* Internships and apprenticeships: HR, managers and mentors (an intern sees their own), checked server-side */}
          <Route path="interns" element={<Interns />} />
          <Route path="interns/:id" element={<InternDetail />} />
          {/* Phase 11 B: joiners (selected candidates) and their offers: HR only */}
          <Route path="joiners" element={<ProtectedRoute adminOnly><Joiners /></ProtectedRoute>} />
          <Route path="joiners/:id" element={<ProtectedRoute adminOnly><JoinerDetail /></ProtectedRoute>} />
          {/* Phase 13: exits. HR and managers (their team's); one exit is also reachable by the person
              leaving (it forwards them to /my-exit), checked server-side */}
          <Route path="exits" element={<ProtectedRoute roles={['admin', 'manager']}><Exits /></ProtectedRoute>} />
          <Route path="exits/:id" element={<ExitDetail />} />
          <Route path="my-exit" element={<MyExit />} />
          {/* Phase 14 A: expenses and travel. Everyone (their own); managers decide their team's first step,
              HR / Finance the second, checked server-side */}
          <Route path="expenses" element={<Expenses />} />
          <Route path="expenses/claims/:id" element={<ExpenseClaim />} />
          <Route path="expenses/travel/:id" element={<ExpenseTrip />} />
          {/* Phase 14 E: income tax (India). Everyone: their own; HR: declarations, proofs, rules, year end */}
          <Route path="tax" element={<MyTax />} />
          <Route path="benefits" element={<MyBenefits />} />
          <Route path="tax/admin" element={<ProtectedRoute roles={['admin']}><TaxAdmin /></ProtectedRoute>} />
          <Route path="tax/declarations/:id" element={<ProtectedRoute roles={['admin']}><TaxDeclarationPage /></ProtectedRoute>} />
          {/* Phase 14 B: helpdesk. Everyone: articles, raise a ticket, their own tickets. One ticket for the person
              and its handlers (owners, HR, the committee for a grievance); the team's queue (the page checks), all
              checked server-side */}
          <Route path="help" element={<Help />} />
          <Route path="help/articles/:id" element={<HelpArticlePage />} />
          <Route path="help/tickets/:id" element={<HelpTicket />} />
          <Route path="helpdesk" element={<Helpdesk />} />
          {/* Phase 14 C: assets. Everyone: what they hold; the register for HR and each category's owners
              (the page checks GET /api/assets/meta); one asset for its managers and its holder, checked server-side */}
          <Route path="my-assets" element={<MyAssets />} />
          <Route path="gate" element={<Gate />} />{/* Roadmap 33 */}
          <Route path="gate/desk" element={<GateDesk />} />
          <Route path="asset-register" element={<Assets />} />
          <Route path="asset-register/:id" element={<AssetDetail />} />
          {/* Phase 14 D: the document vault. Everyone: their documents, policies to accept, HR's letters (and, for a
              manager, what HR shared with them); one policy for those it is published to (HR: any); HR checks
              the documents people add, checked server-side */}
          <Route path="my-documents" element={<MyDocuments />} />
          {/* Roadmap 29 F: every employee: open jobs, refer someone, my referrals */}
          <Route path="jobs" element={later(<JobsReferrals />)} />
          <Route path="policies/:id" element={<PolicyRead />} />
          <Route path="documents/check" element={<ProtectedRoute adminOnly><DocumentsCheck /></ProtectedRoute>} />
          {/* Roadmap 28 R: agreements and e-sign (HR); a draft opens in the wizard */}
          <Route path="agreements" element={<ProtectedRoute adminOnly>{later(<Agreements />)}</ProtectedRoute>} />
          <Route path="agreements/new" element={<ProtectedRoute adminOnly>{later(<AgreementWizard />)}</ProtectedRoute>} />
          <Route path="agreements/:id" element={<ProtectedRoute adminOnly>{later(<AgreementPage />)}</ProtectedRoute>} />
          <Route path="my-profile" element={<MyProfile />} />
          <Route path="install-app" element={<InstallApp />} />
          <Route path="profile-changes" element={<ProtectedRoute adminOnly><ProfileChanges /></ProtectedRoute>} />
          <Route path="directory" element={<Directory />} />
          <Route path="org-chart" element={<OrgChart />} />
          <Route path="performance" element={<Performance />} />
          <Route path="performance/cycles/:id" element={<ReviewCycle />} />
          <Route path="performance/forms/:id" element={<ReviewForm />} />
          <Route path="performance/pips/:id" element={<PipPage />} />
          <Route path="job-changes" element={<ProtectedRoute roles={['admin', 'manager']}><JobChanges /></ProtectedRoute>} />
          <Route path="pay-grades" element={<ProtectedRoute adminOnly><PayGrades /></ProtectedRoute>} />
          <Route path="salary-structures" element={<ProtectedRoute adminOnly><SalaryStructures /></ProtectedRoute>} />
          <Route path="pay-revisions" element={<ProtectedRoute roles={['admin', 'manager']}><PayRevisions /></ProtectedRoute>} />
          <Route path="pay-revisions/:id" element={<ProtectedRoute roles={['admin', 'manager']}><PayRevision /></ProtectedRoute>} />
          <Route path="salary-benchmarks" element={<ProtectedRoute adminOnly>{later(<SalaryBenchmarks />)}</ProtectedRoute>} />
          {/* 34 B: HR; managers who approve a plan open it from the Inbox */}
          <Route path="manpower" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<Manpower />)}</ProtectedRoute>} />
          <Route path="surveys/admin" element={<ProtectedRoute adminOnly>{later(<SurveysAdmin />)}</ProtectedRoute>} />
          <Route path="surveys/admin/:id" element={<ProtectedRoute adminOnly>{later(<SurveyResults />)}</ProtectedRoute>} />
          <Route path="surveys" element={<Surveys />} />
          <Route path="surveys/:id" element={<SurveyAnswer />} />
          <Route path="learning" element={later(<Learning />)} />{/* 34 J */}
          <Route path="learning/admin" element={<ProtectedRoute adminOnly>{later(<LearningAdmin />)}</ProtectedRoute>} />
          <Route path="learning/admin/courses/:id" element={<ProtectedRoute adminOnly>{later(<LearningCourseEditor />)}</ProtectedRoute>} />
          <Route path="learning/:id" element={later(<LearningPlayer />)} />
          <Route path="access-review" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<AccessReview />)}</ProtectedRoute>} />{/* 34 K */}
          <Route path="field" element={later(<Field />)} />{/* 34 I1 */}
          <Route path="field/team" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<FieldTeam />)}</ProtectedRoute>} />
          <Route path="team-efficiency" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<TeamEfficiency />)}</ProtectedRoute>} />
          {/* 43 B: HR and managers; an inquiry officer or appeal authority opens a case from a link (checked server-side) */}
          <Route path="employment-relations" element={later(<EmploymentRelations />)} />
          <Route path="my-cases" element={later(<MyCases />)} />
          <Route path="feed" element={<Feed />} />
          <Route path="awards" element={<Awards />} />
          <Route path="okrs" element={<Okrs />} />
          <Route path="okrs/:id" element={<OkrDetail />} />
          <Route path="feedback" element={<Feedback />} />
          <Route path="one-on-ones" element={<OneOnOnes />} />
          <Route path="one-on-ones/:id" element={<OneOnOne />} />
          {/* Roadmap 29 E: any interviewer's own interviews and scorecards */}
          <Route path="my-interviews" element={later(<HiringInterviews my />)} />
          <Route path="my-interviews/:id" element={later(<HiringScorecard my />)} />
          {/* Roadmap 29: Hiring. HR, and managers (their requisitions, vacancies where they are hiring manager), checked server-side */}
          <Route path="hiring" element={<ProtectedRoute roles={['admin', 'manager']}>{later(<HiringLayout />)}</ProtectedRoute>}>
            <Route index element={<Navigate to="vacancies" replace />} />
            <Route path="vacancies" element={later(<HiringVacancies />)} />
            <Route path="vacancies/new" element={<ProtectedRoute adminOnly>{later(<HiringVacancyForm />)}</ProtectedRoute>} />
            <Route path="vacancies/:id" element={later(<HiringVacancyPage />)} />
            <Route path="vacancies/:id/edit" element={<ProtectedRoute adminOnly>{later(<HiringVacancyForm />)}</ProtectedRoute>} />
            <Route path="applicants/:id" element={later(<HiringApplicant />)} />
            <Route path="applications/:id" element={later(<HiringApplication />)} />
            <Route path="requisitions" element={later(<HiringRequisitions />)} />
            <Route path="interviews" element={later(<HiringInterviews />)} />
            <Route path="interviews/slots" element={<ProtectedRoute adminOnly>{later(<HiringSlots />)}</ProtectedRoute>} />
            <Route path="interviews/:id" element={later(<HiringScorecard />)} />
            <Route path="drives" element={<ProtectedRoute adminOnly>{later(<HiringDrives />)}</ProtectedRoute>} />
            <Route path="drives/:id" element={<ProtectedRoute adminOnly>{later(<HiringDrivePage />)}</ProtectedRoute>} />
            <Route path="templates" element={<ProtectedRoute adminOnly>{later(<HiringTemplates />)}</ProtectedRoute>} />
            <Route path="pool" element={<ProtectedRoute adminOnly>{later(<HiringPool />)}</ProtectedRoute>} />
            <Route path="conversations" element={<ProtectedRoute adminOnly>{later(<HiringConversations />)}</ProtectedRoute>} />
            <Route path="channels" element={<ProtectedRoute adminOnly>{later(<HiringChannels />)}</ProtectedRoute>} />
            <Route path="referrals" element={<ProtectedRoute adminOnly>{later(<HiringReferrals />)}</ProtectedRoute>} />
            <Route path="reports" element={<ProtectedRoute adminOnly>{later(<HiringReports />)}</ProtectedRoute>} />
            <Route path="settings" element={<ProtectedRoute adminOnly>{later(<HiringSettings />)}</ProtectedRoute>} />
          </Route>
          {/* A former employee's read-only home (Layout sends alumni here, and everyone else away) */}
          <Route path="alumni" element={<Alumni />} />

          {/* Anything unmatched inside the app shell. Without this an unknown
              path renders the layout with an empty body, which reads as a
              broken page rather than a wrong address. Sits inside the
              protected route, so an unauthenticated visitor is still sent to
              /login rather than bounced to a dashboard they cannot see. */}
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Route>
      </Routes>
    </AuthProvider>
  )
}
