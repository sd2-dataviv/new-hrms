import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, LogOut, LogIn, UserPlus, Search, Loader2, Siren, Camera } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError } from '../services/validate'
import { useI18n } from '../i18n'
import { PassRow, VisitorRow, MaterialRow, phoneProblem } from './Gate'

/* Roadmap 33: the guard's gate desk, phone / tablet first. /gate/desk
 *   today's gate passes (Out / In), visitors (register and tell the host, an invited one's code, let in with the
 *   safety rules and a badge, out), material passes (let out, what came back), and who is inside now. */

const ID_KINDS = ['aadhaar', 'driving_licence', 'passport', 'emirates_id', 'iqama', 'company_id', 'other']

function useDeskAct(site) {
  const { t } = useI18n()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ path, body }) => api.post(path, body || {}).then((r) => r.data),
    onSuccess: () => { toast.success(t('gate.desk.saved')); qc.invalidateQueries({ queryKey: ['gate-desk', site] }) },
    onError: (e) => toast.error(errorText(e, 'Could not save it')),
  })
}

function HostPicker({ value, onPick, error }) {
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const list = useQuery({
    queryKey: ['gate-hosts', q], enabled: q.trim().length >= 2,
    queryFn: () => api.get('/api/gate/hosts', { params: { q } }).then((r) => r.data),
  })
  if (value) {
    return (
      <p className="flex flex-wrap items-center gap-2 text-sm" data-testid="gate-host-chosen">
        <span className="font-medium min-w-0 [overflow-wrap:anywhere]">{value.name}</span>{value.designation && <span className="text-slate-500">· {value.designation}</span>}
        <button type="button" className="text-brand-700 underline text-xs min-h-11 sm:min-h-0" onClick={() => onPick(null)}>{t('gate.cancel')}</button>
      </p>
    )
  }
  return (
    <div>
      <label htmlFor="gd-host" className="label label-req">{t('gate.desk.host')}</label>
      <div className="relative">
        <Search size={14} className="absolute start-2.5 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
        <input id="gd-host" className="input ps-8 min-h-11 sm:min-h-0" placeholder={t('gate.desk.host_ph')} value={q} onChange={(e) => setQ(e.target.value)}
          autoComplete="off" {...errProps('gd-host', error)} data-testid="gate-host-search" />
      </div>
      <FieldError id="gd-host-error" text={error} />
      {(list.data || []).length > 0 && (
        <ul className="relative mt-1 rounded-lg border border-slate-200 divide-y divide-slate-100 max-h-56 overflow-y-auto" data-testid="gate-host-list">
          {list.data.map((h) => (
            <li key={h.id}>
              <button type="button" className="w-full text-start px-3 py-2 min-h-11 sm:min-h-0 text-sm hover:bg-slate-50" onClick={() => { onPick(h); setQ('') }} data-testid={`gate-host-${h.id}`}>
                <span className="font-medium">{h.name}</span> <span className="text-slate-500 text-xs">{[h.designation, h.department].filter(Boolean).join(' · ')}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Register({ site }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const blank = { name: '', phone: '', company: '', purpose: '', people: 1, id_kind: '', id_last4: '', vehicle: '' }
  const [f, setF] = useState(blank)
  const [host, setHost] = useState(null)
  const [photo, setPhoto] = useState(null)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('location_id', site)
      Object.entries(f).forEach(([k, v]) => fd.append(k, v ?? ''))
      if (host) fd.append('host_id', host.id)
      if (photo) fd.append('photo', photo)
      return api.post('/api/gate/visitors', fd).then((r) => r.data)
    },
    onSuccess: () => { toast.success(t('gate.desk.saved')); setF(blank); setHost(null); setPhoto(null); setErrors({}); qc.invalidateQueries({ queryKey: ['gate-desk', site] }) },
    onError: (e) => { const r = splitErrors(e, [...Object.keys(blank), 'host_id', 'photo'], 'Could not register the visitor'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  // services/gate.py _visitor_fields: name 2-100, phone 7-15 digits, ID 4 letters or digits, 1-50 people; photo JPG / PNG / WebP under 5 MB
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      name: { required: true, label: t('gate.v.name'), min: 2, max: 100 },
      phone: { max: 20 }, company: { max: 120 }, purpose: { max: 200 }, vehicle: { max: 20 }, id_last4: { max: 4 },
      people: { label: t('gate.v.people'), integer: true, minNum: 1, maxNum: 50 },
    })
    if (!errs.phone && phoneProblem(f.phone)) errs.phone = phoneProblem(f.phone)
    if (!errs.id_last4 && f.id_last4 && f.id_last4.replace(/[^A-Za-z0-9]/g, '').length < 4) errs.id_last4 = 'The last 4 letters or digits of the ID, or leave it empty'
    for (const k of ['name', 'company', 'purpose', 'vehicle']) if (!errs[k] && /[<>]/.test(f[k])) errs[k] = "Can't contain < or >"
    if (!host) errs.host_id = 'Choose who they are meeting'
    if (photo && photo.size > 5 * 1024 * 1024) errs.photo = 'The photo is over 5 MB'
    else if (photo && !/^image\/(jpeg|png|webp)$/.test(photo.type)) errs.photo = 'A JPG, PNG or WebP photo'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    send.mutate()
  }
  const input = (k, { label, ...props } = {}) => (
    <div>
      <label htmlFor={`gd-${k}`} className={`label ${k === 'name' ? 'label-req' : ''}`}>{label || t(`gate.v.${k}`)}</label>
      <input id={`gd-${k}`} className="input min-h-11 sm:min-h-0" value={f[k]} onChange={set(k)} {...errProps(`gd-${k}`, errors[k])} data-testid={`gate-reg-${k}`} {...props} />
      <FieldError id={`gd-${k}-error`} text={errors[k]} />
    </div>
  )
  return (
    <form className="space-y-3 rounded-lg border border-slate-200 p-3" onSubmit={submit} data-testid="gate-register" noValidate>
      <h3 className="font-medium text-slate-900 flex items-center gap-2"><UserPlus size={16} aria-hidden="true" /> {t('gate.desk.register')}</h3>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {input('name', { maxLength: 100, required: true })}
        {input('phone', { maxLength: 20, inputMode: 'tel', label: t('gate.v.phone').split(' (')[0] })}
        {input('company', { maxLength: 120 })}
        {input('purpose', { maxLength: 200 })}
        <div className="sm:col-span-2"><HostPicker value={host} onPick={(h) => { setHost(h); setErrors((er) => ({ ...er, host_id: undefined })) }} error={errors.host_id} /></div>
        {input('people', { type: 'number', min: 1, max: 50, step: 1, inputMode: 'numeric' })}
        {input('vehicle', { maxLength: 20 })}
        <div>
          <label htmlFor="gd-id_kind" className="label">{t('gate.desk.id_kind')}</label>
          <select id="gd-id_kind" className="input min-h-11 sm:min-h-0" value={f.id_kind} onChange={set('id_kind')} {...errProps('gd-id_kind', errors.id_kind)} data-testid="gate-reg-id_kind">
            <option value="">—</option>{ID_KINDS.map((k) => <option key={k} value={k}>{t(`gate.id.${k}`)}</option>)}
          </select>
          <FieldError id="gd-id_kind-error" text={errors.id_kind} />
        </div>
        {input('id_last4', { maxLength: 4, label: t('gate.desk.id_last4'), inputMode: 'numeric' })}
        <div className="sm:col-span-2">
          <label htmlFor="gd-photo" className="label flex items-center gap-1"><Camera size={14} aria-hidden="true" /> {t('gate.desk.photo')}</label>
          <input id="gd-photo" type="file" accept="image/*" capture="environment" className="text-sm max-w-full" onChange={(e) => { setPhoto(e.target.files?.[0] || null); setErrors((er) => ({ ...er, photo: undefined })) }} {...errProps('gd-photo', errors.photo)} data-testid="gate-reg-photo" />
          <FieldError id="gd-photo-error" text={errors.photo} />
        </div>
      </div>
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending || f.name.trim().length < 2 || !host} data-testid="gate-reg-send">
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserPlus size={15} aria-hidden="true" />} {t('gate.desk.register_btn')}
      </button>
    </form>
  )
}

function LetIn({ v, site, code }) {
  const { t } = useI18n()
  const act = useDeskAct(site)
  const [badge, setBadge] = useState('')
  const [safety, setSafety] = useState(false)
  const [phoneOk, setPhoneOk] = useState(false)
  const ready = v.status === 'allowed' || v.status === 'expected' || phoneOk
  return (
    <div className="w-full flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 p-2" data-testid={`gate-letin-${v.id}`}>
      <label htmlFor={`gb-${v.id}`} className="sr-only">{t('gate.desk.badge')}</label>
      <input id={`gb-${v.id}`} className="input min-h-11 sm:min-h-0 w-28" placeholder={t('gate.desk.badge')} maxLength={20} value={badge} onChange={(e) => setBadge(e.target.value)} data-testid={`gate-badge-${v.id}`} />
      <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={safety} onChange={(e) => setSafety(e.target.checked)} data-testid={`gate-safety-${v.id}`} /> {t('gate.desk.safety')}</label>
      {v.status === 'waiting' && (
        <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={phoneOk} onChange={(e) => setPhoneOk(e.target.checked)} data-testid={`gate-phoneok-${v.id}`} /> {t('gate.desk.phone_ok')}</label>
      )}
      <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!safety || !ready || act.isPending} data-testid={`gate-in-${v.id}`}
        onClick={() => act.mutate({ path: `/api/gate/visitors/${v.id}/in`, body: { badge: badge || null, safety_ok: safety, phone_ok: phoneOk, code: code || null } })}>
        <LogIn size={15} aria-hidden="true" /> {t('gate.desk.let_in')}
      </button>
    </div>
  )
}

function CodeCheck({ site, onFound }) {
  const { t } = useI18n()
  const [code, setCode] = useState('')
  const check = useMutation({
    mutationFn: () => api.post('/api/gate/visitors/code', { location_id: site, code }).then((r) => r.data),
    onSuccess: (v) => onFound({ v, code }),
    onError: (e) => toast.error(errorText(e, 'Could not check the code')),
  })
  return (
    <form className="flex flex-wrap items-end gap-2" noValidate onSubmit={(e) => { e.preventDefault(); if (code.length === 6) check.mutate() }} data-testid="gate-code-form">
      <div><label htmlFor="gd-code" className="label">{t('gate.desk.code')}</label>
        <input id="gd-code" className="input min-h-11 sm:min-h-0 w-36 tracking-widest" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} data-testid="gate-code" /></div>
      <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={code.length !== 6 || check.isPending} data-testid="gate-code-check">{t('gate.desk.check')}</button>
    </form>
  )
}

function MaterialBack({ m, site }) {
  const { t } = useI18n()
  const act = useDeskAct(site)
  const [qty, setQty] = useState({})
  const left = m.items.filter((it) => it.back_qty < it.qty)
  const bad = (it) => { const v = qty[it.id]; if (v === undefined || v === '') return ''; const n = Number(v); return !Number.isFinite(n) || n < 0 ? 'A number, 0 or more' : n > it.qty - it.back_qty ? `At most ${it.qty - it.back_qty}` : '' }
  const anyBad = left.some((it) => bad(it))
  return (
    <div className="w-full flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-2">
      {left.map((it) => (
        <div key={it.id}>
          <label htmlFor={`mb-${it.id}`} className="block text-xs text-slate-600 [overflow-wrap:anywhere]">{it.description} ({it.qty - it.back_qty} {t(`gate.unit.${it.unit}`)})</label>
          <input id={`mb-${it.id}`} type="number" min="0" max={it.qty - it.back_qty} step="any" className="input min-h-11 sm:min-h-0 w-24"
            inputMode="decimal" value={qty[it.id] ?? ''} onChange={(e) => setQty((x) => ({ ...x, [it.id]: e.target.value }))} {...errProps(`mb-${it.id}`, bad(it))} data-testid={`gate-mback-${it.id}`} />
          <FieldError id={`mb-${it.id}-error`} text={bad(it)} />
        </div>
      ))}
      <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={act.isPending || anyBad || !Object.values(qty).some((v) => Number(v) > 0)} data-testid={`gate-mback-send-${m.id}`}
        onClick={() => act.mutate({ path: `/api/gate/material/${m.id}/back`, body: { items: Object.fromEntries(Object.entries(qty).map(([k, v]) => [k, Number(v) || 0])) } })}>
        <LogIn size={15} aria-hidden="true" /> {t('gate.desk.mat_back')}
      </button>
    </div>
  )
}

export default function GateDesk() {
  const { t } = useI18n()
  const me = useQuery({ queryKey: ['gate-me'], queryFn: () => api.get('/api/gate/me').then((r) => r.data) })
  const [site, setSite] = useState(null)
  const [coded, setCoded] = useState(null)
  useEffect(() => { if (!site && me.data?.desk_sites?.length) setSite(me.data.desk_sites[0].id) }, [me.data, site])
  const desk = useQuery({
    queryKey: ['gate-desk', site], enabled: !!site, refetchInterval: 20_000,
    queryFn: () => api.get('/api/gate/desk', { params: { location_id: site } }).then((r) => r.data),
  })
  const act = useDeskAct(site)
  if (me.isLoading) return <LoadingSpinner />
  if (me.isError) return <LoadError error={me.error} onRetry={me.refetch} />
  if (!me.data.desk_sites.length) return <div className="card"><EmptyState icon={Siren} title={t('gate.desk.title')} text={t('gate.desk.no_desk')} testid="gate-no-desk" /></div>
  const d = desk.data
  const btn = (label, Icon, path, testid, primary = true) => (
    <button type="button" className={`${primary ? 'btn-primary' : 'btn-secondary'} min-h-11 sm:min-h-0`} disabled={act.isPending} data-testid={testid}
      onClick={() => act.mutate({ path })}><Icon size={15} aria-hidden="true" /> {label}</button>
  )
  return (
    <div className="space-y-4 max-w-4xl" data-testid="gate-desk">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 basis-full sm:basis-auto min-w-0">
          <h1 className="text-2xl font-bold text-slate-900 [overflow-wrap:anywhere]">{t('gate.desk.title')}</h1>
          {d && <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{d.site.name} · {d.today} · {d.now}</p>}
        </div>
        {me.data.desk_sites.length > 1 && (
          <div className="min-w-0 max-w-full"><label htmlFor="gd-site" className="label">{t('gate.desk.site')}</label>
            <select id="gd-site" className="input min-h-11 sm:min-h-0 max-w-full" value={site || ''} onChange={(e) => setSite(Number(e.target.value))} data-testid="gate-desk-site">
              {me.data.desk_sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
        )}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => desk.refetch()} disabled={desk.isFetching} data-testid="gate-desk-refresh">
          <RefreshCw size={15} className={desk.isFetching ? 'animate-spin' : ''} aria-hidden="true" /> {t('gate.desk.refresh')}
        </button>
      </div>
      {desk.isError && !d ? <LoadError error={desk.error} onRetry={desk.refetch} retrying={desk.isFetching} testId="gate-desk-error" /> : desk.isLoading || !d ? <LoadingSpinner /> : (
        <>
          <section className="card p-4 border-s-4 border-red-400" aria-labelledby="gd-inside-h" data-testid="gate-inside">
            <h2 id="gd-inside-h" className="font-semibold text-slate-900 flex items-center gap-2"><Siren size={16} className="text-red-600" aria-hidden="true" /> {t('gate.desk.inside')}</h2>
            <p className="text-sm text-slate-700">{t('gate.desk.inside_visitors', { n: d.inside.visitor_people })} · {t('gate.desk.employees_out', { n: d.inside.employees_out.length })}</p>
            {(d.inside.visitors.length > 0 || d.inside.employees_out.length > 0) && (
              <ul className="mt-1 text-xs text-slate-600 list-disc ps-4">
                {d.inside.visitors.map((v) => <li className="[overflow-wrap:anywhere]" key={`v${v.id}`}>{v.name}{v.badge ? ` #${v.badge}` : ''}{v.people > 1 ? ` (${v.people})` : ''} → {v.host}</li>)}
                {d.inside.employees_out.map((p) => <li key={`p${p.id}`}>{p.name}: {t('gate.out_at', { time: p.out_at })}, {p.back_time}</li>)}
              </ul>
            )}
          </section>

          <section className="card p-4" aria-labelledby="gd-passes-h">
            <h2 id="gd-passes-h" className="font-semibold text-slate-900">{t('gate.desk.passes')}</h2>
            {!d.passes.length ? <EmptyState icon={LogOut} title={t('gate.desk.no_passes')} compact /> : (
              <ul className="divide-y divide-slate-100" data-testid="gate-desk-passes">
                {d.passes.map((p) => (
                  <PassRow key={p.id} p={p} showName actions={
                    p.status === 'approved' ? btn(t('gate.desk.mark_out'), LogOut, `/api/gate/passes/${p.id}/out`, `gate-out-${p.id}`)
                      : ['out', 'not_back'].includes(p.status) ? btn(t('gate.desk.mark_in'), LogIn, `/api/gate/passes/${p.id}/in`, `gate-in-pass-${p.id}`) : null
                  } />
                ))}
              </ul>
            )}
          </section>

          <section className="card p-4 space-y-3" aria-labelledby="gd-vis-h">
            <h2 id="gd-vis-h" className="font-semibold text-slate-900">{t('gate.desk.visitors')}</h2>
            <CodeCheck site={site} onFound={setCoded} />
            {coded && (
              <ul className="rounded-lg border border-emerald-200 bg-emerald-50 px-2" data-testid="gate-coded">
                <VisitorRow v={coded.v} actions={<LetIn v={coded.v} site={site} code={coded.code} />} />
              </ul>
            )}
            {!d.visitors.length ? <EmptyState icon={UserPlus} title={t('gate.desk.no_visitors')} compact /> : (
              <ul className="divide-y divide-slate-100" data-testid="gate-desk-visitors">
                {d.visitors.map((v) => (
                  <VisitorRow key={v.id} v={v} actions={
                    ['waiting', 'allowed'].includes(v.status) ? <LetIn v={v} site={site} />
                      : v.status === 'in' ? btn(t('gate.desk.let_out'), LogOut, `/api/gate/visitors/${v.id}/out`, `gate-vout-${v.id}`, false) : null
                  } />
                ))}
              </ul>
            )}
            <Register site={site} />
          </section>

          <section className="card p-4" aria-labelledby="gd-mat-h">
            <h2 id="gd-mat-h" className="font-semibold text-slate-900">{t('gate.desk.material')}</h2>
            {!d.material.length ? <EmptyState icon={LogIn} title={t('gate.desk.no_material')} compact /> : (
              <ul className="divide-y divide-slate-100" data-testid="gate-desk-material">
                {d.material.map((m) => (
                  <MaterialRow key={m.id} m={m} actions={
                    m.status === 'approved' ? btn(t('gate.desk.mat_out'), LogOut, `/api/gate/material/${m.id}/out`, `gate-mout-${m.id}`)
                      : <MaterialBack m={m} site={site} />
                  } />
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}
