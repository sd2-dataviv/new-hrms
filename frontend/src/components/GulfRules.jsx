import { Plus, X } from 'lucide-react'

// Phase 6 C (UAE, Saudi Arabia) and 6 D (Qatar, Kuwait, Oman, Bahrain): the keys an
// entity's Country rules edit. All data; confirm with the client's advisor.
export const GULF_COUNTRIES = ['AE', 'SA', 'QA', 'KW', 'OM', 'BH']
export const COUNTRY_NAMES = { AE: 'UAE', SA: 'Saudi Arabia', QA: 'Qatar', KW: 'Kuwait', OM: 'Oman', BH: 'Bahrain' }
export const NATIONALS = { AE: 'Emirati', SA: 'Saudi', QA: 'Qatari', KW: 'Kuwaiti', OM: 'Omani', BH: 'Bahraini' }
const TIERED = ['QA', 'KW', 'OM', 'BH']               // end-of-service by tiers, social insurance as a table
const PAYER = ['QA', 'OM']                            // WPS files with the paying employer's details

const COMMON_KEYS = ['ot_multiplier', 'ot_night_multiplier', 'ot_rest_day_multiplier', 'ot_max_daily_hours',
  'ot_max_yearly_hours', 'ramadan_periods', 'ramadan_reduce_hours', 'ramadan_daily_hours', 'ramadan_applies',
  'midday_ban', 'midday_ban_mode', 'eosb_includes_housing', 'hijri', 'nationals_target_percent', 'nationals_scope',
  'annual_leave_days', 'annual_leave_days_after_5y']
const UAE_KEYS = ['wps_employer_id', 'wps_bank_routing_code']
const TIERED_KEYS = ['ot_night_start', 'ot_night_end', 'eosb_tiers', 'eosb_day_divisor', 'eosb_min_years',
  'eosb_cap_months', 'eosb_resignation', 'eosb_nationals', 'eosb_via_insurance', 'si_items']
const PAYER_KEYS = ['wps_payer_id', 'wps_payer_bank', 'wps_payer_iban']
export const GULF_KEYS = [...COMMON_KEYS, ...UAE_KEYS, ...TIERED_KEYS, ...PAYER_KEYS]
const NUMBERS = ['ot_multiplier', 'ot_night_multiplier', 'ot_rest_day_multiplier', 'ot_max_daily_hours', 'ot_max_yearly_hours',
  'ramadan_reduce_hours', 'ramadan_daily_hours', 'nationals_target_percent', 'annual_leave_days', 'annual_leave_days_after_5y',
  'eosb_day_divisor', 'eosb_min_years', 'eosb_cap_months']
const num = (v, d = 0) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? d : Number(v))

/** The body's rules for this country's keys, typed. */
export function gulfRulesBody(rules, country = 'AE') {
  const keys = [...COMMON_KEYS, ...(country === 'AE' ? UAE_KEYS : []), ...(TIERED.includes(country) ? TIERED_KEYS : []),
    ...(PAYER.includes(country) ? PAYER_KEYS : [])]
  const out = {}
  for (const k of keys) {
    if (rules[k] === undefined) continue
    out[k] = NUMBERS.includes(k) ? Number(rules[k]) : rules[k]
  }
  out.ramadan_periods = (rules.ramadan_periods || []).filter((p) => p.start && p.end)
  if (TIERED.includes(country)) {
    const tiers = rules.eosb_tiers || []
    out.eosb_tiers = tiers.map((t, i) => ({ years: i === tiers.length - 1 ? null : num(t.years), days: num(t.days) }))
    out.eosb_resignation = (rules.eosb_resignation || []).filter((t) => t.under_years !== '')
      .map((t) => ({ under_years: num(t.under_years), share: num(t.share) }))
    out.si_items = (rules.si_items || []).filter((t) => String(t.label || '').trim()).map((t) => {
      const row = { label: t.label, applies: t.applies || 'all', wage: t.wage || 'basic_housing',
        employee_percent: num(t.employee_percent), employer_percent: num(t.employer_percent), min: num(t.min), cap: num(t.cap) }
      if (t.from_years !== undefined && t.from_years !== null && t.from_years !== '') row.from_years = num(t.from_years)
      if (t.to_years !== undefined && t.to_years !== null && t.to_years !== '') row.to_years = num(t.to_years)
      return row
    })
  }
  return out
}

const Num = ({ k, label, rules, set, step = 0.25, max }) => (
  <div className="min-w-0"><label className="label text-xs" htmlFor={`gr-${k}`}>{label}</label>
    <input id={`gr-${k}`} type="number" min="0" max={max} step={step} inputMode="decimal" className="input py-1" value={rules[k] ?? ''} onChange={(e) => set(k, e.target.value)} /></div>
)

/* Overtime, Ramadan, the midday ban, end-of-service, social insurance, WPS,
 * nationals target, annual leave and Hijri dates for a Gulf entity. */
export default function GulfRules({ country, rules, set }) {
  const uae = country === 'AE'
  const ksa = country === 'SA'
  const tiered = TIERED.includes(country)
  const ban = rules.midday_ban || { from: '06-15', to: '09-15', start: '12:30', end: '15:00' }
  const periods = rules.ramadan_periods || []
  const tiers = rules.eosb_tiers || []
  const resign = rules.eosb_resignation || []
  const si = rules.si_items || []
  const setBan = (k, v) => set('midday_ban', { ...ban, [k]: v })
  const setPeriod = (i, k, v) => set('ramadan_periods', periods.map((p, j) => (j === i ? { ...p, [k]: v } : p)))
  const setRow = (key, list, i, k, v) => set(key, list.map((p, j) => (j === i ? { ...p, [k]: v } : p)))
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid="gulf-rules">
      <legend className="px-1 text-xs font-semibold text-slate-600">Country Rules ({COUNTRY_NAMES[country] || country})</legend>
      <div>
        <p className="text-xs font-semibold text-slate-500 mb-1">Overtime</p>
        {ksa ? (
          <div className="grid grid-cols-2 gap-2">
            <p className="text-xs text-slate-500 col-span-2">Saudi formula: the hourly wage plus 50 % of the basic hourly rate.</p>
            <Num k="ot_max_yearly_hours" label="At most h a year" rules={rules} set={set} step={10} />
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <Num k="ot_multiplier" label="Normal (×)" rules={rules} set={set} />
            <Num k="ot_night_multiplier" label={`${rules.ot_night_start || '22:00'}–${rules.ot_night_end || '04:00'} (×)`} rules={rules} set={set} />
            <Num k="ot_rest_day_multiplier" label="Rest day (×)" rules={rules} set={set} />
            <Num k="ot_max_daily_hours" label="At most h a day" rules={rules} set={set} step={0.5} />
            {tiered && <Num k="ot_max_yearly_hours" label="At most h a year" rules={rules} set={set} step={10} />}
            {tiered && (
              <div className="grid grid-cols-2 gap-1">
                <div><label className="label text-xs" htmlFor="gr-ot_night_start">Night from</label>
                  <input id="gr-ot_night_start" className="input py-1" maxLength={5} placeholder="22:00" value={rules.ot_night_start || ''} onChange={(e) => set('ot_night_start', e.target.value)} /></div>
                <div><label className="label text-xs" htmlFor="gr-ot_night_end">to</label>
                  <input id="gr-ot_night_end" className="input py-1" maxLength={5} placeholder="04:00" value={rules.ot_night_end || ''} onChange={(e) => set('ot_night_end', e.target.value)} /></div>
              </div>
            )}
          </div>
        )}
      </div>
      <div>
        <p className="text-xs font-semibold text-slate-500 mb-1">Ramadan</p>
        <div className="grid grid-cols-2 gap-2">
          {uae ? <Num k="ramadan_reduce_hours" label="Hours shorter a day" rules={rules} set={set} step={0.5} />
            : <Num k="ramadan_daily_hours" label="Hours a day at most" rules={rules} set={set} step={0.5} />}
          <div><label className="label text-xs" htmlFor="gr-ramadan_applies">Applies to</label>
            <select id="gr-ramadan_applies" className="input py-1" value={rules.ramadan_applies} onChange={(e) => set('ramadan_applies', e.target.value)}>
              <option value="all">Everyone</option><option value="marked">Staff marked "Ramadan hours"</option></select></div>
        </div>
        {periods.map((p, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 mt-2">
            <input aria-label={`Ramadan ${i + 1} from`} type="date" className="input py-1" value={p.start} onChange={(e) => setPeriod(i, 'start', e.target.value)} />
            <input aria-label={`Ramadan ${i + 1} to`} type="date" className="input py-1" value={p.end} onChange={(e) => setPeriod(i, 'end', e.target.value)} />
            <button type="button" className="p-1 text-slate-400" aria-label={`Remove Ramadan ${i + 1}`} onClick={() => set('ramadan_periods', periods.filter((_, j) => j !== i))}><X size={14} /></button>
          </div>
        ))}
        <button type="button" className="btn-secondary text-xs mt-2" onClick={() => set('ramadan_periods', [...periods, { start: '', end: '' }])}><Plus size={13} /> Ramadan Dates</button>
      </div>
      <div>
        <p className="text-xs font-semibold text-slate-500 mb-1">Midday Ban (Outdoor Work)</p>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {[['from', 'From (MM-DD)'], ['to', 'To (MM-DD)'], ['start', 'Start'], ['end', 'End']].map(([k, l]) => (
            <div key={k}><label className="label text-xs" htmlFor={`gr-ban-${k}`}>{l}</label>
              <input id={`gr-ban-${k}`} className="input py-1" maxLength={5} value={ban[k]} onChange={(e) => setBan(k, e.target.value)} /></div>
          ))}
        </div>
        <select aria-label="Midday ban roster rule" className="input py-1 mt-2" value={rules.midday_ban_mode} onChange={(e) => set('midday_ban_mode', e.target.value)}>
          <option value="refuse">Refuse rostering outdoor staff in those hours</option><option value="warn">Warn only</option><option value="off">Off</option>
        </select>
      </div>

      {tiered && (
        <div data-testid="eosb-rules">
          <p className="text-xs font-semibold text-slate-500 mb-1">End-of-service Benefit</p>
          <div className="space-y-1">
            {tiers.map((t, i) => {
              const last = i === tiers.length - 1
              return (
                <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 items-end">
                  <div><label className="label text-xs" htmlFor={`gr-tier-${i}-years`}>{last ? 'After that' : `Up to year (tier ${i + 1})`}</label>
                    <input id={`gr-tier-${i}-years`} type="number" min="0" step="1" className="input py-1" disabled={last} placeholder={last ? 'every later year' : ''} value={last ? '' : (t.years ?? '')} onChange={(e) => setRow('eosb_tiers', tiers, i, 'years', e.target.value)} /></div>
                  <div><label className="label text-xs" htmlFor={`gr-tier-${i}-days`}>Days' pay a year</label>
                    <input id={`gr-tier-${i}-days`} type="number" min="0" step="1" className="input py-1" value={t.days ?? ''} onChange={(e) => setRow('eosb_tiers', tiers, i, 'days', e.target.value)} /></div>
                  <button type="button" className="p-1 text-slate-400" aria-label={`Remove tier ${i + 1}`} disabled={tiers.length < 2} onClick={() => set('eosb_tiers', tiers.filter((_, j) => j !== i))}><X size={14} /></button>
                </div>
              )
            })}
            <button type="button" className="btn-secondary text-xs" onClick={() => set('eosb_tiers', [...tiers.slice(0, -1), { years: '', days: '' }, ...(tiers.length ? tiers.slice(-1) : [{ years: null, days: 30 }])])}><Plus size={13} /> Tier</button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mt-2">
            <Num k="eosb_day_divisor" label="A day = wage ÷" rules={rules} set={set} step="any" />
            <Num k="eosb_min_years" label="Needs years of service" rules={rules} set={set} step={0.5} />
            <Num k="eosb_cap_months" label="Cap (months' wage, 0 = none)" rules={rules} set={set} step={1} />
          </div>
          <p className="text-xs text-slate-500 mt-2">On resignation, the share paid:</p>
          {resign.map((t, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 mt-1">
              <input aria-label={`Resigned under years ${i + 1}`} type="number" min="0" step="1" className="input py-1" placeholder="under years" value={t.under_years ?? ''} onChange={(e) => setRow('eosb_resignation', resign, i, 'under_years', e.target.value)} />
              <input aria-label={`Share paid ${i + 1}`} type="number" min="0" max="1" step="any" className="input py-1" placeholder="share 0-1" value={t.share ?? ''} onChange={(e) => setRow('eosb_resignation', resign, i, 'share', e.target.value)} />
              <button type="button" className="p-1 text-slate-400" aria-label={`Remove resignation rule ${i + 1}`} onClick={() => set('eosb_resignation', resign.filter((_, j) => j !== i))}><X size={14} /></button>
            </div>
          ))}
          <button type="button" className="btn-secondary text-xs mt-1" onClick={() => set('eosb_resignation', [...resign, { under_years: '', share: '' }])}><Plus size={13} /> Resignation Rule</button>
          <div className="space-y-1 mt-2">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!rules.eosb_includes_housing} onChange={(e) => set('eosb_includes_housing', e.target.checked)} /> On basic + housing</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!rules.eosb_nationals} onChange={(e) => set('eosb_nationals', e.target.checked)} /> {NATIONALS[country]} staff get it too (otherwise their pension covers it)</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!rules.eosb_via_insurance} onChange={(e) => set('eosb_via_insurance', e.target.checked)} /> Paid by the social insurer from monthly contributions (nothing due at exit)</label>
          </div>
        </div>
      )}

      {tiered && (
        <div data-testid="si-rules">
          <p className="text-xs font-semibold text-slate-500 mb-1">Social Insurance (% a Month)</p>
          <div className="space-y-2">
            {si.map((t, i) => (
              <div key={i} className="rounded border border-slate-100 p-2 grid grid-cols-2 sm:grid-cols-4 gap-2">
                <input aria-label={`Insurance ${i + 1} name`} className="input py-1 col-span-2" value={t.label || ''} onChange={(e) => setRow('si_items', si, i, 'label', e.target.value)} />
                <select aria-label={`Insurance ${i + 1} applies to`} className="input py-1" value={t.applies || 'all'} onChange={(e) => setRow('si_items', si, i, 'applies', e.target.value)}>
                  <option value="nationals">{NATIONALS[country]} staff</option><option value="others">Expats</option><option value="all">Everyone</option></select>
                <button type="button" className="p-1 text-slate-400 justify-self-end" aria-label={`Remove insurance ${i + 1}`} onClick={() => set('si_items', si.filter((_, j) => j !== i))}><X size={14} /></button>
                <input aria-label={`Insurance ${i + 1} employee %`} type="number" min="0" max="100" step="any" inputMode="decimal" className="input py-1" placeholder="employee %" value={t.employee_percent ?? ''} onChange={(e) => setRow('si_items', si, i, 'employee_percent', e.target.value)} />
                <input aria-label={`Insurance ${i + 1} employer %`} type="number" min="0" max="100" step="any" inputMode="decimal" className="input py-1" placeholder="employer %" value={t.employer_percent ?? ''} onChange={(e) => setRow('si_items', si, i, 'employer_percent', e.target.value)} />
                <select aria-label={`Insurance ${i + 1} wage`} className="input py-1" value={t.wage || 'basic_housing'} onChange={(e) => setRow('si_items', si, i, 'wage', e.target.value)}>
                  <option value="basic_housing">on basic + housing</option><option value="basic">on basic</option></select>
                <input aria-label={`Insurance ${i + 1} cap`} type="number" min="0" step="1" className="input py-1" placeholder="cap (0 none)" value={t.cap ?? ''} onChange={(e) => setRow('si_items', si, i, 'cap', e.target.value)} />
                <input aria-label={`Insurance ${i + 1} from years`} type="number" min="0" step="1" className="input py-1" placeholder="from year" value={t.from_years ?? ''} onChange={(e) => setRow('si_items', si, i, 'from_years', e.target.value)} />
                <input aria-label={`Insurance ${i + 1} to years`} type="number" min="0" step="1" className="input py-1" placeholder="before year" value={t.to_years ?? ''} onChange={(e) => setRow('si_items', si, i, 'to_years', e.target.value)} />
              </div>
            ))}
            <button type="button" className="btn-secondary text-xs" onClick={() => set('si_items', [...si, { label: '', applies: 'nationals', employee_percent: '', employer_percent: '', wage: 'basic_housing', min: 0, cap: 0 }])}><Plus size={13} /> Insurance Line</button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2">
        {!ksa ? <Num k="nationals_target_percent" label={uae ? 'Emiratisation target %' : `${NATIONALS[country]} staff target %`} rules={rules} set={set} step={0.5} max={100} /> : <div />}
        <div><label className="label text-xs" htmlFor="gr-nationals_scope">Nationals share of</label>
          <select id="gr-nationals_scope" className="input py-1" value={rules.nationals_scope} onChange={(e) => set('nationals_scope', e.target.value)}>
            <option value="all">All staff</option><option value="skilled">Skilled staff</option></select></div>
        <Num k="annual_leave_days" label="Annual leave (days)" rules={rules} set={set} step={1} />
        <Num k="annual_leave_days_after_5y" label="After 5 years (days)" rules={rules} set={set} step={1} />
      </div>
      {uae && (
        <div className="grid grid-cols-2 gap-2">
          <div><label className="label text-xs" htmlFor="gr-wps_employer_id">WPS: MOHRE establishment id</label>
            <input id="gr-wps_employer_id" className="input py-1 font-mono" maxLength={13} value={rules.wps_employer_id || ''} onChange={(e) => set('wps_employer_id', e.target.value)} /></div>
          <div><label className="label text-xs" htmlFor="gr-wps_bank_routing_code">WPS: bank routing code</label>
            <input id="gr-wps_bank_routing_code" className="input py-1 font-mono" maxLength={9} value={rules.wps_bank_routing_code || ''} onChange={(e) => set('wps_bank_routing_code', e.target.value)} /></div>
        </div>
      )}
      {PAYER.includes(country) && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <div><label className="label text-xs" htmlFor="gr-wps_payer_id">WPS: {country === 'QA' ? 'establishment id' : 'CR number'}</label>
            <input id="gr-wps_payer_id" className="input py-1 font-mono" maxLength={30} value={rules.wps_payer_id || ''} onChange={(e) => set('wps_payer_id', e.target.value)} /></div>
          <div><label className="label text-xs" htmlFor="gr-wps_payer_bank">WPS: payer bank</label>
            <input id="gr-wps_payer_bank" className="input py-1 font-mono" maxLength={30} value={rules.wps_payer_bank || ''} onChange={(e) => set('wps_payer_bank', e.target.value)} /></div>
          <div><label className="label text-xs" htmlFor="gr-wps_payer_iban">WPS: payer {country === 'QA' ? 'IBAN' : 'account'}</label>
            <input id="gr-wps_payer_iban" className="input py-1 font-mono" maxLength={40} value={rules.wps_payer_iban || ''} onChange={(e) => set('wps_payer_iban', e.target.value)} /></div>
        </div>
      )}
      {ksa && (
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!rules.eosb_includes_housing} onChange={(e) => set('eosb_includes_housing', e.target.checked)} />
          End-of-service on basic + housing</label>
      )}
      <label className="flex items-center gap-2 text-sm"><input id="gr-hijri" type="checkbox" checked={!!rules.hijri} onChange={(e) => set('hijri', e.target.checked)} /> Show Hijri dates</label>
      <p className="text-xs text-slate-400">The figures are data: check them with your compliance advisor.</p>
    </fieldset>
  )
}
