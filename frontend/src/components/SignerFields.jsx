import { useState } from 'react'
import { ClipboardList } from 'lucide-react'
import { useI18n } from '../i18n'

/* Phase 5: the questions a signer answers before they sign (a disclosure form, an ID signature sheet), on the sign
 * link (/sign/:token) and in My Documents → To Sign. fields: [{key, label, kind: text | long | yes_no | date, required}];
 * values: {key: text}, a yes / no answer is "yes" or "no", a date YYYY-MM-DD. The labels are the sender's own words. */

const blank = (v) => v === undefined || v === null || String(v).trim() === ''
const safe = (k) => String(k).replace(/[^A-Za-z0-9_-]/g, '_')

// The required questions not answered yet (their keys)
export const unanswered = (fields, values) => (fields || []).filter((f) => f.required && blank(values?.[f.key])).map((f) => f.key)

// What is sent: the answered questions, trimmed
export const answersOut = (fields, values) => Object.fromEntries((fields || [])
  .filter((f) => !blank(values?.[f.key])).map((f) => [f.key, String(values[f.key]).trim()]))

// The server's 422 for answers.<key> (from fieldErrors) as { key: message }
export const answerErrors = (fe) => Object.fromEntries(Object.entries(fe || {})
  .filter(([k]) => k.startsWith('answers.')).map(([k, m]) => [k.slice('answers.'.length), m]))

export default function SignerFields({ fields, values, onChange, errors = {}, showMissing = false, disabled = false, idPrefix, big = false, testid }) {
  const { t } = useI18n()
  const [touched, setTouched] = useState({})
  if (!fields?.length) return null
  const touch = (k) => setTouched((x) => (x[k] ? x : { ...x, [k]: true }))
  const size = big ? 'min-h-12 text-base' : 'min-h-11 sm:min-h-0'
  const labelCls = (req) => `block mb-1.5 font-medium text-slate-800 ${big ? 'text-base' : 'text-sm'} ${req ? 'label-req' : ''}`
  return (
    <section className={`card ${big ? 'p-5' : 'p-4'} space-y-4`} aria-labelledby={`${idPrefix}-title`} data-testid={testid}>
      <div className="space-y-1">
        <h2 id={`${idPrefix}-title`} className={`font-semibold text-slate-900 flex items-center gap-2 ${big ? 'text-lg' : 'text-base'}`}>
          <ClipboardList size={big ? 20 : 16} className="text-brand-600 shrink-0" aria-hidden="true" /> {t('sign.qTitle')}
        </h2>
        <p className="text-sm text-slate-600">{t('sign.qHelp')}</p>
      </div>
      {fields.map((f) => {
        const id = `${idPrefix}-${safe(f.key)}`
        const v = values?.[f.key] ?? ''
        const server = errors[f.key]
        const msg = server ? (server === 'Required' ? t('sign.qRequired') : server)
          : f.required && blank(v) && (showMissing || touched[f.key]) ? t('sign.qRequired') : ''
        const inv = msg ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {}
        const label = (
          <>
            <bdi>{f.label}</bdi>
            {!f.required && <span className="font-normal text-slate-500"> {t('sign.qOptional')}</span>}
          </>
        )
        const error = msg && <p id={`${id}-error`} className={big ? 'mt-1 text-base text-red-700' : 'field-error'} role="alert" data-testid={`${id}-error`}>{msg}</p>
        if (f.kind === 'yes_no') {
          return (
            <fieldset key={f.key} role="radiogroup" aria-required={f.required || undefined} data-testid={`${id}-field`}
              onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) touch(f.key) }}>
              <legend className={labelCls(f.required)}>{label}</legend>
              <div className="grid grid-cols-2 gap-2 max-w-xs">
                {['yes', 'no'].map((o) => (
                  <label key={o} htmlFor={`${id}-${o}`}
                    className={[
                      'rounded-[10px] border px-3 flex items-center gap-2 cursor-pointer focus-within:ring-4 focus-within:ring-brand-500/30',
                      big ? 'min-h-12 text-base' : 'min-h-11 sm:min-h-[38px] text-sm',
                      v === o ? 'border-brand-600 ring-1 ring-brand-600 bg-brand-50/50 font-medium text-slate-900' : 'border-slate-300 bg-white text-slate-800',
                      disabled ? 'opacity-60 pointer-events-none' : '',
                    ].join(' ')}>
                    <input id={`${id}-${o}`} type="radio" name={id} value={o} checked={v === o} disabled={disabled} className="h-5 w-5 shrink-0 accent-brand-600"
                      onChange={() => onChange(f.key, o)} data-testid={`${id}-${o}`} {...inv} />
                    {t(o === 'yes' ? 'common.yes' : 'common.no')}
                  </label>
                ))}
              </div>
              {error}
            </fieldset>
          )
        }
        const common = {
          id, value: v, disabled, 'aria-required': f.required || undefined, 'data-testid': id,
          onChange: (e) => onChange(f.key, e.target.value), onBlur: () => touch(f.key), ...inv,
        }
        return (
          <div key={f.key} data-testid={`${id}-field`}>
            <label htmlFor={id} className={labelCls(f.required)}>{label}</label>
            {f.kind === 'long' ? <textarea {...common} rows={4} maxLength={3000} dir="auto" className={`input ${big ? 'text-base min-h-[7rem]' : 'min-h-[6rem]'}`} />
              : f.kind === 'date' ? <input {...common} type="date" className={`input ${size}`} />
                : <input {...common} type="text" maxLength={500} dir="auto" autoComplete="off" className={`input ${size}`} />}
            {error}
          </div>
        )
      })}
    </section>
  )
}
