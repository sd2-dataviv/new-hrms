import { CheckCircle2, XCircle, AlertTriangle } from 'lucide-react'
import { fmtWhen } from './journeyCommon'

/* Phase 17 A: shared by the Sign-in security page and the employee page's security card. */

export const isPhone = (device) => /Android|iOS/.test(device || '')

export const METHOD_LABELS = {
  password: 'Password', mfa: 'Password + app code', recovery: 'Password + recovery code',
  device: 'Password (remembered device)', sso: 'Single sign-on', sign_in: 'Signed in',
  code: 'Code on the phone',                                    // roadmap 17
  mfa_code: 'Password + email / phone code',                   // roadmap 18
}
export const REASON_LABELS = {
  wrong_password: 'Wrong password', invalid_credentials: 'Wrong password', wrong_code: 'Wrong code',
  locked: 'Refused: the account was locked', locked_now: 'Too many wrong tries: the account was locked',
  account_disabled: 'Account disabled', access_pending: 'Waiting for HR approval', portal_hr_only: 'No portal access',
  hr_code_sign_in: 'HR accounts can\'t sign in with a code', scim_blocked: 'Turned off by the identity provider',
  password_sign_in_off: 'Single sign-on only', outside_limits: 'Codes not used for this site',
  domain_not_allowed: 'Email not on the company domains',      // roadmap 18
}

export function SignInRow({ r }) {
  return (
    <li className="flex items-start gap-3 py-3" data-testid={`sec-signin-${r.id}`}>
      {r.ok
        ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
        : <XCircle size={18} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-slate-900 break-words">
          {r.ok ? `Signed in: ${METHOD_LABELS[r.method] || 'Signed in'}` : `Not signed in: ${REASON_LABELS[r.reason] || (r.reason || 'refused').replace(/_/g, ' ')}`}
          {r.unusual && (
            <span className="ms-2 inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
              <AlertTriangle size={12} aria-hidden="true" /> New device or country
            </span>
          )}
        </p>
        <p className="mt-0.5 text-xs text-slate-500 break-words">
          {[r.device || 'Unknown device', r.ip && <span key="ip" dir="ltr">{r.ip}</span>, r.country].filter(Boolean)
            .reduce((acc, x, i) => (i ? [...acc, ' · ', x] : [x]), [])}
        </p>
      </div>
      <time className="shrink-0 text-xs text-slate-500" dateTime={r.at}>{fmtWhen(r.at)}</time>
    </li>
  )
}

