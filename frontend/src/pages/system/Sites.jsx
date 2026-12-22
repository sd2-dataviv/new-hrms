import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Factory, Loader2, Pencil, Plus, Power } from 'lucide-react'
import sys from '../../services/systemApi'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import { Field, IconBtn, OffConfirm, SkeletonRows, Status, SysModal, msg, split, useCompanies } from '../../components/system/sysCommon'

// 50 E: a new site of a factory company starts as a Factory, of an office or IT company as an Office
const SITE_KIND = { factory: true, construction: true, office: false, it: false, firm: false }
const siteKindOf = (company) => {
  const fac = SITE_KIND[company?.kind] ?? null
  return { is_factory: fac, punch_method: fac === null ? '' : fac ? 'face' : 'button' }
}

function FactoryForm({ initial, companies, onClose }) {
  const qc = useQueryClient()
  const edit = !!initial
  const first = companies.find((c) => c.is_active)
  const [f, setF] = useState(initial ? { name: initial.name, timezone: initial.timezone, state: initial.state || '',
    is_factory: !!initial.is_factory, punch_method: initial.punch_method || 'face' }
    : { company_id: first?.id || '', name: '', timezone: '', state: '', ...siteKindOf(first) })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const [kindPicked, setKindPicked] = useState(false)    // the root chose Office / Factory by hand
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const pickCompany = (id) => {
    set('company_id', id)
    if (!kindPicked) setF((x) => ({ ...x, ...siteKindOf(companies.find((c) => String(c.id) === String(id))) }))
  }
  const fromCompany = !edit && !kindPicked && f.is_factory !== null
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), state: f.state.trim() || null, ...(f.timezone.trim() ? { timezone: f.timezone.trim() } : {}),
        is_factory: !!f.is_factory, punch_method: f.punch_method || (f.is_factory ? 'face' : 'button') }
      return edit ? sys.put(`/api/system/factories/${initial.id}`, body)
        : sys.post('/api/system/factories', { ...body, company_id: Number(f.company_id) })
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); toast.success(edit ? 'Site saved' : 'Site added'); onClose() },
    onError: (e) => {
      const x = split(e, ['company_id', 'name', 'timezone', 'state', 'is_factory', 'punch_method'], 'Could not save the site')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the site')); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      ...(edit ? {} : { company_id: { required: true, requiredText: 'Choose an active company' } }),
      name: { required: true, requiredText: 'Write the name', max: 100 }, state: { max: 40 },
    })
    if (f.is_factory === null) errs.is_factory = 'Choose an office or a factory'   // 45 C
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <SysModal title={edit ? 'Edit Site' : 'Add Site'} onClose={close} testid="sys-fa-dialog">
      <form className="space-y-3" onSubmit={submit} noValidate>
        {!edit && (
          <Field id="fa-co" label="Company" req err={errors.company_id}>
            <select id="fa-co" className="input" value={f.company_id} onChange={(e) => pickCompany(e.target.value)} data-testid="sys-fa-company" {...invalidProps('fa-co', errors.company_id)}>
              {companies.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </Field>
        )}
        <Field id="fa-name" label="Name" req err={errors.name}>
          <input id="fa-name" className="input" maxLength={100} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. Bengaluru Office or Pune Plant" data-testid="sys-fa-name" {...invalidProps('fa-name', errors.name)} />
        </Field>
        <Field id="fa-tz" label="Timezone" err={errors.timezone}>
          <input id="fa-tz" className="input" dir="ltr" value={f.timezone} onChange={(e) => set('timezone', e.target.value)} placeholder="Empty: the company's (e.g. Asia/Kolkata)" {...invalidProps('fa-tz', errors.timezone)} />
        </Field>
        <Field id="fa-state" label="State / Province" err={errors.state}>
          <input id="fa-state" className="input" maxLength={40} value={f.state} onChange={(e) => set('state', e.target.value)} placeholder="India: sets minimum wage, PT and LWF" {...invalidProps('fa-state', errors.state)} />
        </Field>
        <fieldset id="fa-kind" tabIndex={-1} className="space-y-1" {...invalidProps('fa-kind', errors.is_factory)}>
          <legend className="label label-req">Kind of Site</legend>
          {[[false, 'Office', 'Staff punch with a button on the Punch page'], [true, 'Factory', 'Face photo, cameras or machines; Factories Act rules']].map(([fac, label, hint]) => (
            <label key={label} className="flex min-h-11 items-start gap-2 text-sm">
              <input type="radio" name="fa-kind" className="mt-1 h-4 w-4" checked={f.is_factory === fac} data-testid={`sys-fa-kind-${fac ? 'factory' : 'office'}`}
                onChange={() => { set('is_factory', fac); setKindPicked(true); setF((x) => ({ ...x, is_factory: fac, punch_method: fac ? 'face' : 'button' })) }} />
              <span><b className="font-medium">{label}</b><span className="block text-xs text-slate-500">{hint}</span></span>
            </label>
          ))}
          {fromCompany && <p className="text-xs text-slate-500" data-testid="sys-fa-kind-from-company">Chosen from the company's kind; change it if this site differs.</p>}
          {errors.is_factory && <p id="fa-kind-error" className="field-error" role="alert">{errors.is_factory}</p>}
        </fieldset>
        {f.is_factory !== null && (
          <Field id="fa-method" label="Punch Page" err={errors.punch_method}>
            <select id="fa-method" className="input" value={f.punch_method} onChange={(e) => set('punch_method', e.target.value)} data-testid="sys-fa-method">
              <option value="face">Face Photo</option><option value="button">Button</option><option value="both">Button or Face</option>
            </select>
          </Field>
        )}
        <p className="text-xs text-slate-500">The company's HR sets the map area (geofence), office network, cameras and kiosks.</p>
        <FormError text={formErr} testid="sys-fa-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-fa-save">{save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </SysModal>
  )
}

export default function Sites() {
  const qc = useQueryClient()
  const [company, setCompany] = useState('')
  const { data: companies = [] } = useCompanies()
  const q = useQuery({
    queryKey: ['sys', 'factories', company],
    queryFn: () => sys.get('/api/system/factories', { params: company ? { company_id: company } : {} }).then((r) => r.data),
  })
  const rows = q.data || []
  const [form, setForm] = useState(null)
  const [asking, setAsking] = useState(null)
  const toggle = useMutation({
    mutationFn: (x) => sys.put(`/api/system/factories/${x.id}`, { is_active: !x.is_active }).then(() => x),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['sys'] }); setAsking(null); toast.success(`${x.is_active ? 'Turned off' : 'Turned on'}: ${x.name}`) },
    onError: (e) => { setAsking(null); toast.error(msg(e, 'Could not change the site')) },
  })
  const power = (x) => (x.is_active ? setAsking(x) : toggle.mutate(x))
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-slate-600">Company
          <select className="input w-56 max-w-full" value={company} onChange={(e) => setCompany(e.target.value)} data-testid="sys-fa-filter">
            <option value="">All</option>
            {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <button type="button" className="btn-primary min-h-11" onClick={() => setForm('new')} disabled={!companies.some((c) => c.is_active)} data-testid="sys-add-factory"><Plus size={15} aria-hidden="true" /> Add Site</button>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the sites" testId="sys-factories-error" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[560px]">
            <thead className="table-head"><tr>
              <th className="px-3 py-2 text-start">Site</th><th className="px-3 py-2 text-start">Company</th><th className="px-3 py-2 text-start">Timezone</th><th className="px-3 py-2 text-start">Status</th><th className="px-3 py-2"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.isLoading && <SkeletonRows cols={5} />}
              {!q.isLoading && !rows.length && <tr><td colSpan={5}><EmptyState icon={Factory} title="No Sites Yet" text="Add an office, factory or other site to a company." compact testid="sys-factories-empty" /></td></tr>}
              {rows.map((x) => (
                <tr key={x.id}>
                  <td className="px-3 py-2 font-medium text-slate-900 max-w-[16rem] [overflow-wrap:anywhere]"><bdi>{x.name}</bdi>{x.state && <span className="ms-2 text-xs text-slate-500">{x.state}</span>}</td>
                  <td className="px-3 py-2">{x.company || '—'}</td><td className="px-3 py-2 font-mono text-xs" dir="ltr">{x.timezone}</td>
                  <td className="px-3 py-2"><Status s={x.is_active ? 'active' : 'inactive'} /></td>
                  <td className="px-3 py-2 text-end whitespace-nowrap">
                    <IconBtn label={`Edit ${x.name}`} title="Edit" onClick={() => setForm(x)}><Pencil size={16} aria-hidden="true" /></IconBtn>
                    {!x.is_default && <IconBtn label={`${x.is_active ? 'Turn off' : 'Turn on'} ${x.name}`} title={x.is_active ? 'Turn Off' : 'Turn On'}
                      onClick={() => power(x)} testid={`sys-fa-power-${x.id}`}><Power size={16} aria-hidden="true" /></IconBtn>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {form && <FactoryForm initial={form === 'new' ? null : form} companies={companies} onClose={() => setForm(null)} />}
      {asking && (
        <OffConfirm title={`Turn Off ${asking.name}?`} busy={toggle.isPending} onConfirm={() => toggle.mutate(asking)} onClose={() => setAsking(null)}>
          <p><b className="font-medium"><bdi>{asking.name}</bdi></b>{asking.company ? <> of <bdi>{asking.company}</bdi></> : null} leaves the lists of active sites.</p>
          <p>Nothing is deleted. You can turn it on again here.</p>
        </OffConfirm>
      )}
    </section>
  )
}
