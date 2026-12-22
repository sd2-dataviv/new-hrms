import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MapPinned, Navigation, ShieldCheck, Play, Square, Camera, Loader2, Receipt, Users, Fingerprint, BatteryCharging } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { splitErrors } from '../components/expenseCommon'
import { useI18n } from '../i18n'
import { useConfirm } from '../components/hiringCommon'
import { useGeolocation } from './Punch'
import { FieldMap, useFieldMe, useBackgroundState } from '../components/fieldCommon'
import { batterySettings, canTrack } from '../native'

/* Roadmap 34 I1: field visits for the field person. /field
 * Agree once (what is collected and what never is), then start / end visits at a place, see my route today
 * and claim the day's km in Expenses. The location is shared only while this app is open and I am punched in. */

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)

function useRefresh() {
  const qc = useQueryClient()
  return () => ['field-me', 'field-day', 'field-mileage', 'field-places'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

function useDistance() {
  const { t } = useI18n()
  return (m) => (m >= 1000 ? t('punch.km', { n: (m / 1000).toFixed(1) }) : t('punch.m', { n: Math.round(m) }))
}

function WhatWeCollect({ me }) {
  const { t } = useI18n()
  const s = me.settings
  return (
    <div className="grid gap-3 sm:grid-cols-2 text-sm">
      <div>
        <p className="font-medium text-slate-800">{t('field.consent.what')}</p>
        <ul className="mt-1 list-disc ps-5 space-y-1 text-slate-700">
          <li>{t('field.consent.w1', { n: s.interval_min })}</li>
          <li>{t('field.consent.w2')}</li>
          <li>{t('field.consent.w3')}</li>
          <li>{t('field.consent.w4')}</li>
        </ul>
      </div>
      <div>
        <p className="font-medium text-slate-800">{t('field.consent.not')}</p>
        <ul className="mt-1 list-disc ps-5 space-y-1 text-slate-700">
          <li>{t('field.consent.n1')}</li>
          <li>{t('field.consent.n2')}</li>
        </ul>
      </div>
      <p className="sm:col-span-2 text-slate-600">{t('field.consent.who')} {t('field.consent.keep', { days: s.keep_days })} {t('field.consent.stop')}</p>
    </div>
  )
}

function Consent({ me }) {
  const { t, lang } = useI18n()
  const refresh = useRefresh()
  const agree = useMutation({
    mutationFn: () => api.post('/api/field/consent', { version: me.consent_version, lang }).then((r) => r.data),
    onSuccess: () => { toast.success(t('field.consent.saved')); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not save your answer')),
  })
  return (
    <section className="card p-4 sm:p-5 space-y-4" aria-labelledby="field-consent-h" data-testid="field-consent">
      <h2 id="field-consent-h" className="font-semibold text-slate-900 flex items-center gap-2"><ShieldCheck size={18} className="text-brand-600" aria-hidden="true" /> {t('field.consent.title')}</h2>
      <p className="text-sm text-slate-700">{t('field.consent.intro')}</p>
      <WhatWeCollect me={me} />
      <button type="button" className="btn-primary min-h-11" onClick={() => agree.mutate()} disabled={agree.isPending} data-testid="field-agree">
        {agree.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ShieldCheck size={15} aria-hidden="true" />} {t('field.consent.agree')}
      </button>
    </section>
  )
}

/* 35 C: in a browser the location goes only while this page is open and the screen is on: keep it on */
function WakeLock() {
  const { t } = useI18n()
  const [on, setOn] = useState(false)
  const lock = useRef(null)
  useEffect(() => {
    if (!on) return undefined
    let gone = false
    const take = async () => {
      if (document.visibilityState !== 'visible') return
      try {
        const l = await navigator.wakeLock.request('screen')
        if (gone) l.release(); else lock.current = l
      } catch { setOn(false) }
    }
    take()
    document.addEventListener('visibilitychange', take)
    return () => { gone = true; document.removeEventListener('visibilitychange', take); lock.current?.release?.(); lock.current = null }
  }, [on])
  return (
    <label className="flex items-start gap-2 text-sm text-slate-700" data-testid="field-wake">
      <input type="checkbox" className="mt-0.5" checked={on} onChange={(e) => setOn(e.target.checked)} data-testid="field-wake-switch" />
      <span>{t('field.wake.label')}<span className="block text-xs text-slate-500">{t('field.wake.hint')}</span></span>
    </label>
  )
}

function Status({ me }) {
  const { t, fmtDate } = useI18n()
  const bg = useBackgroundState()
  const native = canTrack()
  const wake = !native && typeof navigator !== 'undefined' && 'wakeLock' in navigator
  const refresh = useRefresh()
  const [open, setOpen] = useState(false)
  const stop = useMutation({
    mutationFn: () => api.post('/api/field/consent/withdraw').then((r) => r.data),
    onSuccess: () => { toast.success(t('field.withdrawn')); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not stop sharing the location')),
  })
  const [ask, dialog] = useConfirm()
  return (
    <section className="card p-4 space-y-3" data-testid="field-status">
      <div className={`flex items-start gap-2.5 rounded-lg px-3 py-2.5 text-sm ${me.on_duty ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-700'}`}>
        <Navigation size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
        <p data-testid="field-status-text">{!me.on_duty ? t('field.status.off_duty')
          : bg === 'started' ? t('field.bg.on', { n: me.settings.interval_min }) : t('field.status.on', { n: me.settings.interval_min })}</p>
      </div>
      {native && me.on_duty && bg === 'denied' && <p className="text-sm text-red-700" role="alert" data-testid="field-bg-denied">{t('field.bg.denied')}</p>}
      {native && me.on_duty && bg === 'started' && (
        <p className="flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid="field-battery">
          {t('field.bg.battery')}
          <button type="button" className="btn-secondary text-xs" onClick={() => batterySettings()}>
            <BatteryCharging size={13} aria-hidden="true" /> {t('field.bg.battery_open')}
          </button>
        </p>
      )}
      {wake && me.on_duty && <WakeLock />}
      {!native && !wake && me.on_duty && <p className="text-xs text-slate-500" data-testid="field-wake-none">{t('field.wake.none')}</p>}
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        {me.consent_at && <span>{t('field.status.agreed', { date: fmtDate(me.consent_at, { day: 'numeric', month: 'short', year: 'numeric' }) })}</span>}
        <button type="button" className="underline hover:text-slate-800" aria-expanded={open} onClick={() => setOpen((x) => !x)}>{t('field.consent.what')}</button>
        <span className="flex-1" />
        <button type="button" className="text-red-700 hover:underline" disabled={stop.isPending} data-testid="field-withdraw"
          onClick={async () => {
            if (await ask({ title: t('field.withdraw'), text: t('field.withdraw_confirm'), confirmLabel: t('field.withdraw'), cancelLabel: t('common.cancel'), danger: true })) stop.mutate()
          }}>{t('field.withdraw')}</button>
      </div>
      {open && <WhatWeCollect me={me} />}
      {dialog}
    </section>
  )
}

// services/field.py: a JPG, PNG or WebP photo under 5 MB
const photoProblem = (f) => (!f ? '' : f.size > 5 * 1024 * 1024 ? 'The photo is over 5 MB' : !/^image\/(jpeg|png|webp)$/.test(f.type) ? 'A JPG, PNG or WebP photo' : '')

function PhotoPick({ file, setFile, id }) {
  const { t } = useI18n()
  const ref = useRef(null)
  const problem = photoProblem(file)
  return (
    <div>
      <label htmlFor={id} className="label">{t('field.visit.photo')}</label>
      <input ref={ref} id={id} type="file" accept="image/*" capture="environment" className="sr-only"
        onChange={(e) => setFile(e.target.files?.[0] || null)} />
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 max-w-full" onClick={() => ref.current?.click()}
        aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${id}-error` : undefined}>
        <Camera size={15} aria-hidden="true" className="shrink-0" /> <span className="truncate" title={file?.name}>{file ? file.name : t('field.visit.photo')}</span>
      </button>
      {problem && <p id={`${id}-error`} className="field-error" role="alert">{problem}</p>}
    </div>
  )
}

function Visit({ me }) {
  const { t } = useI18n()
  const refresh = useRefresh()
  const geo = useGeolocation()
  const dist = useDistance()
  const [placeId, setPlaceId] = useState('')
  const [name, setName] = useState('')
  const [address, setAddress] = useState('')
  const [note, setNote] = useState('')
  const [photo, setPhoto] = useState(null)
  const fix = geo.fix
  const near = useQuery({
    queryKey: ['field-places', fix ? Math.round(fix.lat * 1000) : null, fix ? Math.round(fix.lng * 1000) : null],
    queryFn: () => api.get('/api/field/places', { params: fix ? { lat: fix.lat, lng: fix.lng } : {} }).then((r) => r.data),
    enabled: !me.open_visit,
    staleTime: 60_000,
  })
  const reset = () => { setPlaceId(''); setName(''); setAddress(''); setNote(''); setPhoto(null) }
  const form = () => {
    const f = new FormData()
    if (fix) { f.append('lat', fix.lat); f.append('lng', fix.lng); f.append('accuracy', fix.accuracy) }
    if (note.trim()) f.append('note', note.trim())
    if (photo) f.append('photo', photo)
    return f
  }
  const start = useMutation({
    mutationFn: () => {
      const f = form()
      f.append('client_uuid', newId())
      if (placeId === 'new') { f.append('new_place', 'true'); f.append('place_name', name.trim()); f.append('address', address.trim()) }
      else f.append('place_id', placeId)
      return api.post('/api/field/visits/start', f).then((r) => r.data)
    },
    onSuccess: () => { toast.success(t('field.visit.started')); reset(); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not start the visit'), { duration: 6000 }),
  })
  const end = useMutation({
    mutationFn: () => api.post(`/api/field/visits/${me.open_visit.id}/end`, form()).then((r) => r.data),
    onSuccess: () => { toast.success(t('field.visit.ended')); reset(); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not end the visit'), { duration: 6000 }),
  })
  const busy = start.isPending || end.isPending
  const badPhoto = !!photoProblem(photo)
  const gpsLine = geo.error || (fix ? t('field.visit.accuracy', { distance: dist(fix.accuracy) }) : t('field.visit.finding'))

  if (!me.open_visit && !me.on_duty) {
    return (
      <section className="card p-4 flex flex-wrap items-center gap-3 text-sm" data-testid="field-punch-first">
        <p className="flex-1 text-slate-700">{t('field.visit.punch_first')}</p>
        <Link to="/punch" className="btn-secondary"><Fingerprint size={15} aria-hidden="true" /> {t('field.punch.punch')}</Link>
      </section>
    )
  }
  return (
    <section className="card p-4 space-y-3" aria-labelledby="field-visit-h" data-testid="field-visit">
      <h2 id="field-visit-h" className="font-semibold text-slate-900">{t('field.visit.title')}</h2>
      <p className={`text-xs ${geo.error ? 'text-red-700' : 'text-slate-500'}`} data-testid="field-gps">{gpsLine}</p>
      {me.open_visit ? (
        <p className="rounded-lg bg-emerald-50 px-3 py-2.5 text-sm text-emerald-800 font-medium [overflow-wrap:anywhere]" data-testid="field-open-visit">
          {t('field.visit.at', { place: me.open_visit.place, time: me.open_visit.start })}
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="fv-place" className="label">{t('field.visit.place')}</label>
            <select id="fv-place" className="input min-h-11 sm:min-h-0" value={placeId} onChange={(e) => setPlaceId(e.target.value)} data-testid="field-place">
              <option value="">{t('field.visit.choose')}</option>
              {(near.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.distance_m != null ? ` · ${dist(p.distance_m)}` : ''}</option>)}
              <option value="new">{t('field.visit.new')}</option>
            </select>
          </div>
          {placeId === 'new' && (
            <>
              <div><label htmlFor="fv-name" className="label label-req">{t('field.visit.new_name')}</label>
                <input id="fv-name" className="input" value={name} maxLength={150} onChange={(e) => setName(e.target.value)} /></div>
              <div><label htmlFor="fv-address" className="label">{t('field.visit.address')}</label>
                <input id="fv-address" className="input" value={address} maxLength={300} onChange={(e) => setAddress(e.target.value)} /></div>
            </>
          )}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label htmlFor="fv-note" className="label">{t('field.visit.note')}</label>
          <input id="fv-note" className="input" value={note} maxLength={500} placeholder={t('field.visit.note_ph')} onChange={(e) => setNote(e.target.value)} /></div>
        <PhotoPick id="fv-photo" file={photo} setFile={setPhoto} />
      </div>
      {me.open_visit ? (
        <button type="button" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={busy || badPhoto} onClick={() => end.mutate()} data-testid="field-end">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Square size={15} aria-hidden="true" />} {t('field.visit.end')}
        </button>
      ) : (
        <button type="button" className="btn-primary min-h-11 w-full sm:w-auto justify-center" data-testid="field-start"
          disabled={busy || badPhoto || !fix || !placeId || (placeId === 'new' && name.trim().length < 2)}
          onClick={() => (placeId ? start.mutate() : toast.error(t('field.visit.need_place')))}>
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />} {t('field.visit.start')}
        </button>
      )}
    </section>
  )
}

function Today({ me }) {
  const { t } = useI18n()
  const day = useQuery({ queryKey: ['field-day', 'me'], queryFn: () => api.get('/api/field/day').then((r) => r.data), refetchInterval: 120_000 })
  const visits = me.visits_today || []
  return (
    <section className="card p-4 space-y-3" aria-labelledby="field-today-h" data-testid="field-today">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="field-today-h" className="font-semibold text-slate-900">{t('field.today.title')}</h2>
        <p className="text-sm text-slate-700 tabular-nums" data-testid="field-km-today">{t('field.today.km', { km: me.km_today ?? 0 })}</p>
      </div>
      {visits.length ? (
        <ol className="space-y-1.5 text-sm">
          {visits.map((v) => (
            <li key={v.id} className="flex gap-3">
              <span className="w-24 tabular-nums text-slate-500" dir="ltr">{v.start}–{v.end || ''}</span>
              <span className="flex-1 min-w-0 text-slate-800 [overflow-wrap:anywhere]">{v.place}{v.status === 'open' && <span className="text-emerald-700"> · {t('field.today.open')}</span>}</span>
            </li>
          ))}
        </ol>
      ) : <EmptyState icon={MapPinned} title={t('field.today.none')} compact />}
      <p className="text-xs font-medium text-slate-600">{t('field.today.map')}</p>
      <FieldMap points={day.data?.points || []} visits={day.data?.visits || []} tileUrl={me.settings.tile_url}
        attribution={me.settings.tile_attribution} className="h-64" testId="field-my-map" />
    </section>
  )
}

function Mileage({ me }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [day, setDay] = useState(me.today)
  const [km, setKm] = useState('')
  const [vehicle, setVehicle] = useState('')
  const [errs, setErrs] = useState({})
  const q = useQuery({ queryKey: ['field-mileage', day], queryFn: () => api.get('/api/field/mileage', { params: { day } }).then((r) => r.data), enabled: !!day })
  const m = q.data
  const kmValue = km !== '' ? km : (m ? String(m.suggest_km || '') : '')
  const veh = vehicle || m?.vehicle || 'car'
  const claim = useMutation({
    mutationFn: () => api.post('/api/field/mileage', { day, km: Number(kmValue), vehicle: veh }).then((r) => r.data),
    onSuccess: (r) => {
      toast.success(t('field.km.added', { title: r.title }), { duration: 6000 })
      setKm('')
      setErrs({})
      qc.invalidateQueries({ queryKey: ['field-mileage'] })
      qc.invalidateQueries({ queryKey: ['expense-claims'] })
    },
    onError: (e) => {
      // a limit the server checks (the GPS trail's unclaimed km, the day) shows under its field
      const r = splitErrors(e, ['km', 'day'], 'Could not add the distance')
      setErrs(r.fields)
      if (r.fields.km || r.fields.day) document.getElementById(r.fields.km ? 'fk-km' : 'fk-day')?.focus()
      else toast.error(r.toast, { duration: 6000 })
    },
  })
  if (m && m.enabled === false) return null
  return (
    <section className="card p-4 space-y-3" aria-labelledby="field-km-h" data-testid="field-mileage">
      <h2 id="field-km-h" className="font-semibold text-slate-900 flex items-center gap-2"><Receipt size={16} className="text-brand-600" aria-hidden="true" /> {t('field.km.title')}</h2>
      {m && <p className="text-sm text-slate-700">{t('field.km.text', { km: m.km, claimed: m.claimed_km })}</p>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 items-end">
        <div><label htmlFor="fk-day" className="label">{t('field.km.day')}</label>
          <input id="fk-day" type="date" className="input" value={day} max={me.today} aria-invalid={day > me.today || errs.day ? true : undefined}
            aria-describedby={errs.day ? 'fk-day-error' : undefined} onChange={(e) => { setDay(e.target.value); setKm(''); setErrs({}) }} />
          {errs.day && <p id="fk-day-error" className="field-error" role="alert">{errs.day}</p>}</div>
        <div><label htmlFor="fk-km" className="label">{t('field.km.km')}</label>
          <input id="fk-km" type="number" inputMode="decimal" min={0.1} max={5000} step="any" dir="ltr" className="input" value={kmValue}
            aria-invalid={errs.km ? true : undefined} aria-describedby={errs.km ? 'fk-km-error' : undefined}
            onChange={(e) => { setKm(e.target.value); setErrs((x) => ({ ...x, km: undefined })) }} />
          {errs.km && <p id="fk-km-error" className="field-error" role="alert">{errs.km}</p>}</div>
        <div><label htmlFor="fk-vehicle" className="label">{t('field.km.vehicle')}</label>
          <select id="fk-vehicle" className="input" value={veh} onChange={(e) => setVehicle(e.target.value)}>
            <option value="car">{t('field.km.car')}</option>
            <option value="two_wheeler">{t('field.km.two_wheeler')}</option>
          </select></div>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" data-testid="field-claim-km"
          disabled={claim.isPending || !(Number(kmValue) >= 0.1)} onClick={() => claim.mutate()}>
          {claim.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {t('field.km.claim')}
        </button>
      </div>
    </section>
  )
}

export default function Field() {
  const { t } = useI18n()
  const q = useFieldMe()
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback={t('field.error')} />
  const me = q.data
  return (
    <div className="mx-auto w-full max-w-2xl space-y-4" data-testid="field-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-[14rem]">
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2"><MapPinned size={22} className="text-brand-600" aria-hidden="true" /> {t('field.title')}</h1>
          <p className="text-sm text-slate-600">{t('field.subtitle')}</p>
        </div>
        {me.is_lead && <Link to="/field/team" className="btn-secondary min-h-11 sm:min-h-0"><Users size={15} aria-hidden="true" /> {t('field.team')}</Link>}
      </div>
      {!me.enabled ? (
        <p className="card p-4 text-sm text-slate-700" data-testid="field-off">{t('field.off')}</p>
      ) : !me.consent ? (
        <Consent me={me} />
      ) : (
        <>
          <Status me={me} />
          <Visit me={me} />
          <Today me={me} />
          <Mileage me={me} />
        </>
      )}
    </div>
  )
}
