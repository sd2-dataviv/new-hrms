import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Check, GraduationCap, Loader2, PlugZap } from 'lucide-react'
import sys from '../../services/systemApi'
import { focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import { Chip } from '../../components/SystemHealth'
import { Field, msg, split } from '../../components/system/sysCommon'
import { SecretInput, SettingsCard, TestResult, settingsKey, useSetting } from './SettingsParts'

/* §75 (§66 phase 9): the outside LMS ("SV University") for every company: off, file import only, or its REST API
 * (address, sign-in, the key, how people are matched, the paths and field names). A REST connector is saved only
 * after the LMS answered; the key is never shown again. HR maps courses and sees the sync on Learning Admin. */
export const LMS_ICON = GraduationCap
const URL_BASE = '/api/system/settings/lms'
const FIELDS = {
  courses: [['id', 'Course id'], ['title', 'Title'], ['description', 'Description'], ['url', 'Link'], ['category', 'Category'], ['minutes', 'Minutes'], ['active', 'Active'], ['updated_at', 'Updated at']],
  completions: [['id', 'Completion id'], ['user', 'Person (e-mail or code)'], ['course_id', 'Course id'], ['completed_at', 'Completed at'], ['score', 'Score'], ['status', 'Status']],
}
const PART_KEYS = { courses: ['path', 'list_field', 'next_field', 'page_param'], completions: ['path', 'list_field', 'next_field', 'page_param', 'since_param'] }
const PART_LABEL = { path: 'Path', list_field: 'List field', next_field: 'Next-page field', page_param: 'Page parameter', since_param: 'Updated-since parameter' }

const toForm = (d) => ({
  mode: d.mode, name: d.name || '', base_url: d.base_url || '', auth: d.auth || 'bearer', header_name: d.header_name || 'X-API-Key',
  username: d.username || '', match_by: d.match_by || 'email', every_hours: String(d.every_hours ?? 6), first_sync_from: d.first_sync_from || '',
  courses: { ...d.courses, fields: { ...d.courses.fields } },
  completions: { ...d.completions, fields: { ...d.completions.fields }, done_values: (d.completions.done_values || []).join(', ') },
})

function check(f) {
  const e = {}
  if (f.mode !== 'off' && (f.name.trim().length < 2 || f.name.trim().length > 60)) e.name = "The name people see, like SV University"
  if (f.mode === 'rest') {
    if (!/^https?:\/\/[^\s/]+/i.test(f.base_url.trim())) e.base_url = "The LMS's full address, starting with https://"
    if (f.auth === 'header' && !/^[A-Za-z0-9-]{1,60}$/.test(f.header_name.trim())) e.header_name = "The header's name, like X-API-Key"
    if (f.auth === 'basic' && !f.username.trim()) e.username = 'The user name the LMS gave'
    if (!/^\d+$/.test(f.every_hours) || Number(f.every_hours) < 1 || Number(f.every_hours) > 48) e.every_hours = 'Every 1 to 48 hours'
  }
  if (!f.first_sync_from) e.first_sync_from = 'A date within the last 5 years'
  return e
}

function body(f, key) {
  const out = { mode: f.mode, name: f.name.trim(), match_by: f.match_by, first_sync_from: f.first_sync_from }
  if (f.mode === 'rest') {
    Object.assign(out, { base_url: f.base_url.trim(), auth: f.auth, header_name: f.header_name.trim(), username: f.username.trim(),
      every_hours: Number(f.every_hours), courses: f.courses,
      completions: { ...f.completions, done_values: f.completions.done_values.split(',').map((x) => x.trim()).filter(Boolean) } })
  }
  if (key) out.secret = key
  return out
}

function LmsForm({ d, keep }) {
  const ref = useRef(null)
  const [f, setF] = useState(() => toForm(d))
  const [key, setKey] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [result, setResult] = useState(null)
  const set = (patch) => { setF((x) => ({ ...x, ...patch })); setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !(k in patch)))); setFormErr(''); setResult(null) }
  const setPart = (part, patch) => setF((x) => ({ ...x, [part]: { ...x[part], ...patch } }))
  const fail = (e, words) => { const x = split(e, ['name', 'base_url', 'auth', 'header_name', 'username', 'secret', 'match_by', 'every_hours', 'first_sync_from'], words); setErrors(x.fields); setFormErr(x.text); focusFirstError(ref.current) }
  const save = useMutation({
    mutationFn: () => sys.put(URL_BASE, body(f, key)).then((r) => r.data),
    onSuccess: (v) => { keep(v); setF(toForm(v)); setKey(''); setErrors({}); setFormErr(''); toast.success(v.mode === 'rest' ? 'Saved: the LMS answered' : 'Saved') },
    onError: (e) => { fail(e, 'Could not save the LMS settings'); toast.error(msg(e, 'Could not save the LMS settings')) },
  })
  const test = useMutation({
    mutationFn: () => sys.post(`${URL_BASE}/check`, body(f, key)).then((r) => r.data),
    onSuccess: (r) => setResult({ ok: r.ok, text: r.ok ? (r.courses_seen == null ? 'Nothing to check for this choice.' : `The LMS answered: ${r.courses_seen} courses on the first page.`) : `Not connected: ${r.error}` }),
    onError: (e) => fail(e, 'Could not check the LMS'),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = check(f)
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(ref.current); return }
    save.mutate()
  }
  const rest = f.mode === 'rest'
  return (
    <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="set-lms-form">
      <fieldset>
        <legend className="label">The LMS</legend>
        <div className="flex flex-wrap gap-x-5">
          {[['off', 'Off'], ['file', 'File Import Only'], ['rest', 'Connected by API']].map(([v, l]) => (
            <label key={v} className="flex min-h-11 items-center gap-2 text-sm text-slate-700 sm:min-h-8">
              <input type="radio" name="set-lms-mode" className="h-4 w-4" checked={f.mode === v} onChange={() => set({ mode: v })} data-testid={`set-lms-mode-${v}`} /> {l}
            </label>
          ))}
        </div>
      </fieldset>
      {f.mode !== 'off' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="set-lms-name" label="Name People See" req err={errors.name}>
            <input id="set-lms-name" className="input" maxLength={60} value={f.name} onChange={(e) => set({ name: e.target.value })} placeholder="SV University" data-testid="set-lms-name" {...invalidProps('set-lms-name', errors.name)} />
          </Field>
          <Field id="set-lms-match" label="People Are Matched By" err={errors.match_by}>
            <select id="set-lms-match" className="input" value={f.match_by} onChange={(e) => set({ match_by: e.target.value })}>
              <option value="email">E-mail</option><option value="employee_code">Employee code</option>
            </select>
          </Field>
          <Field id="set-lms-first" label="First Sync From" req err={errors.first_sync_from} hint="Completions on or after this day are read the first time.">
            <input id="set-lms-first" type="date" className="input" value={f.first_sync_from} onChange={(e) => set({ first_sync_from: e.target.value })} {...invalidProps('set-lms-first', errors.first_sync_from)} />
          </Field>
        </div>
      )}
      {rest && (
        <>
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_9rem]">
            <Field id="set-lms-url" label="Address" req err={errors.base_url}>
              <input id="set-lms-url" className="input font-mono text-xs" dir="ltr" autoComplete="off" spellCheck={false} maxLength={300} placeholder="https://lms.company.com"
                value={f.base_url} onChange={(e) => set({ base_url: e.target.value })} data-testid="set-lms-url" {...invalidProps('set-lms-url', errors.base_url)} />
            </Field>
            <Field id="set-lms-every" label="Sync Every (Hours)" req err={errors.every_hours}>
              <input id="set-lms-every" className="input tabular-nums" inputMode="numeric" maxLength={2} value={f.every_hours} onChange={(e) => set({ every_hours: e.target.value.replace(/\D/g, '') })} {...invalidProps('set-lms-every', errors.every_hours)} />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="set-lms-auth" label="Sign-In" err={errors.auth}>
              <select id="set-lms-auth" className="input" value={f.auth} onChange={(e) => set({ auth: e.target.value })} data-testid="set-lms-auth">
                <option value="bearer">Bearer token</option><option value="header">API key in a header</option><option value="basic">User name and password</option>
              </select>
            </Field>
            {f.auth === 'header' && (
              <Field id="set-lms-header" label="Header Name" req err={errors.header_name}>
                <input id="set-lms-header" className="input font-mono text-xs" dir="ltr" maxLength={60} value={f.header_name} onChange={(e) => set({ header_name: e.target.value })} {...invalidProps('set-lms-header', errors.header_name)} />
              </Field>
            )}
            {f.auth === 'basic' && (
              <Field id="set-lms-user" label="User Name" req err={errors.username}>
                <input id="set-lms-user" className="input" dir="ltr" autoComplete="off" maxLength={120} value={f.username} onChange={(e) => set({ username: e.target.value })} {...invalidProps('set-lms-user', errors.username)} />
              </Field>
            )}
            <SecretInput id="set-lms-key" label={f.auth === 'basic' ? 'Password' : 'Key'} saved={d.secret_set} hint={d.secret_hint} value={key} maxLength={500} testid="set-lms-key"
              onChange={(v) => { setKey(v); setErrors((x) => ({ ...x, secret: undefined })); setResult(null) }} err={errors.secret} keepText="Leave empty to keep it (same server)" />
          </div>
          <details className="rounded-lg border border-slate-200 p-3">
            <summary className="cursor-pointer text-sm font-medium min-h-11 sm:min-h-0 flex items-center">Advanced: paths and field names</summary>
            <div className="mt-3 space-y-4">
              {['courses', 'completions'].map((part) => (
                <fieldset key={part} className="space-y-2">
                  <legend className="text-sm font-semibold">{part === 'courses' ? 'Catalogue' : 'Completions'}</legend>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {PART_KEYS[part].map((k) => (
                      <div key={k}><label className="label" htmlFor={`set-lms-${part}-${k}`}>{PART_LABEL[k]}</label>
                        <input id={`set-lms-${part}-${k}`} className="input font-mono text-xs" dir="ltr" maxLength={k === 'path' ? 200 : 80} value={f[part][k] || ''} onChange={(e) => setPart(part, { [k]: e.target.value })} /></div>
                    ))}
                    {FIELDS[part].map(([k, l]) => (
                      <div key={k}><label className="label" htmlFor={`set-lms-${part}-f-${k}`}>{l}</label>
                        <input id={`set-lms-${part}-f-${k}`} className="input font-mono text-xs" dir="ltr" maxLength={80} value={f[part].fields[k] || ''} onChange={(e) => setPart(part, { fields: { ...f[part].fields, [k]: e.target.value } })} /></div>
                    ))}
                  </div>
                  {part === 'completions' && (
                    <div className="grid gap-2 sm:grid-cols-2">
                      <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={!!f.completions.since_is_updated} onChange={(e) => setPart('completions', { since_is_updated: e.target.checked })} /> The since-parameter means "changed since" (else: completed since; a daily re-read of 30 days catches late entries)</label>
                      <div><label className="label" htmlFor="set-lms-done">Status words that mean done</label>
                        <input id="set-lms-done" className="input text-xs" maxLength={300} value={f.completions.done_values} onChange={(e) => setPart('completions', { done_values: e.target.value })} placeholder="completed, passed" /></div>
                    </div>
                  )}
                </fieldset>
              ))}
              <p className="text-xs text-slate-500">Field names may be dotted (user.email). Next-page links are followed only on this address's server.</p>
            </div>
          </details>
        </>
      )}
      <FormError text={formErr} testid="set-lms-error" />
      <TestResult r={result} testid="set-lms-result" />
      <div className="flex flex-wrap justify-end gap-2">
        {rest && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { const errs = check(f); setErrors(errs); if (!Object.keys(errs).length) test.mutate() }} disabled={test.isPending} data-testid="set-lms-check">
          {test.isPending ? <Loader2 size={15} className="animate-spin" /> : <PlugZap size={15} />} Check Connection</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="set-lms-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} {save.isPending ? (rest ? 'Checking the LMS…' : 'Saving…') : rest ? 'Check and Save' : 'Save'}</button>
      </div>
    </form>
  )
}

export default function LmsCard() {
  const qc = useQueryClient()
  const q = useSetting('lms')
  const d = q.data
  const st = d?.state
  const chip = !d ? null : d.mode === 'off' ? <Chip status="unknown" label="Off" /> : d.mode === 'file' ? <Chip status="ok" label="File Import" />
    : <Chip status={st?.last_error ? 'degraded' : st?.last_ok_at ? 'ok' : 'unknown'} label={st?.last_error ? 'Last Sync Failed' : st?.last_ok_at ? 'Syncing' : 'Not Synced Yet'} />
  return (
    <SettingsCard id="lms" icon={GraduationCap} title="Outside LMS" q={q} fallback="Could not load the LMS settings"
      text="The company's learning system (e.g. SV University): its courses and completions come into Learning. HR links the courses."
      status={chip}>
      {(data) => <LmsForm key={`${data.mode}-${data.base_url}-${data.secret_hint}`} d={data} keep={(v) => qc.setQueryData(settingsKey('lms'), v)} />}
    </SettingsCard>
  )
}
