import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CreditCard, ExternalLink, Loader2, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { usePlan } from '../services/plan'

/* 34 D: the cloud account's plan, usage, invoices and a plan change (Admin). /billing
 * India pays by Razorpay (a payment link); the Gulf by bank transfer (an invoice). */

const STATE = {
  trial: ['Trial', 'bg-blue-100 text-blue-800'], active: ['Active', 'bg-emerald-100 text-emerald-800'],
  past_due: ['Payment Due', 'bg-amber-100 text-amber-800'], grace: ['Overdue', 'bg-amber-100 text-amber-800'],
  read_only: ['Read-only', 'bg-red-100 text-red-700'], suspended: ['Suspended', 'bg-red-100 text-red-700'],
  cancelled: ['Cancelled', 'bg-slate-100 text-slate-600'],
}
const INV = { paid: 'bg-emerald-100 text-emerald-800', issued: 'bg-amber-100 text-amber-800', void: 'bg-slate-100 text-slate-500' }

const money = (amount, currency) => {
  try {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency: currency || 'INR' }).format(amount || 0)
  } catch {
    return `${currency || ''} ${amount}`
  }
}
const day = (s) => (s ? new Date(s).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

function Pill({ tone, children, testid }) {
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${tone}`} data-testid={testid}>{children}</span>
}

function Bank({ bank }) {
  if (!bank) return null
  return (
    <dl className="mt-2 grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-sm" data-testid="billing-bank">
      {Object.entries(bank).filter(([, v]) => v).map(([k, v]) => (
        <div key={k} className="contents"><dt className="text-slate-500 capitalize">{k.replace(/_/g, ' ')}</dt><dd className="font-medium min-w-0 [overflow-wrap:anywhere]">{v}</dd></div>
      ))}
    </dl>
  )
}

export default function Billing() {
  // A standalone install has no billing (the server answers 404): ask only on a cloud account
  const pl = usePlan()
  const cloud = !!pl.data?.cloud
  const q = useQuery({ queryKey: ['billing'], queryFn: () => api.get('/api/billing').then((r) => r.data), retry: false, enabled: cloud })
  const [period, setPeriod] = useState('monthly')
  const [result, setResult] = useState(null)
  const upgrade = useMutation({
    mutationFn: (plan) => api.post('/api/billing/upgrade', { plan, period }).then((r) => r.data),
    onSuccess: (data) => {
      setResult(data)
      if (data.url) window.open(data.url, '_blank', 'noopener')
      else toast.success('Invoice ready: pay by bank transfer')
      q.refetch()
    },
    onError: (err) => toast.error(errorText(err, 'Could not change the plan')),
  })

  if (pl.isLoading || (cloud && q.isLoading)) return <LoadingSpinner />
  if (!cloud && !pl.error) {
    return (
      <div className="card" data-testid="billing-page">
        <EmptyState icon={CreditCard} title="No Billing on This Install" text="This HRMS runs on your own server, so there is no plan or invoice here. Billing shows for cloud accounts." testid="billing-standalone" />
      </div>
    )
  }
  if (pl.error && !q.data) return <LoadError error={pl.error} onRetry={pl.refetch} fallback="Could not load billing" />
  if (q.error) return <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load billing" />
  const b = q.data || {}
  const plan = b.plan || {}
  const [stateLabel, stateTone] = STATE[b.state] || [b.state, 'bg-slate-100 text-slate-700']
  const used = b.usage?.employees ?? 0
  const max = plan.max_employees

  return (
    <div className="space-y-6" data-testid="billing-page">
      <section className="card p-5 space-y-3" aria-labelledby="billing-plan-h">
        <div className="flex flex-wrap items-center gap-3">
          <CreditCard size={20} className="text-brand-600" aria-hidden="true" />
          <h2 id="billing-plan-h" className="text-lg font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{plan.label || 'Your Plan'}</h2>
          <Pill tone={stateTone} testid="billing-state">{stateLabel}</Pill>
        </div>
        {b.state === 'trial' && b.trial_ends && <p className="text-sm text-slate-600">The trial ends on {day(b.trial_ends)}.</p>}
        {b.period_end && b.state !== 'trial' && <p className="text-sm text-slate-600">Paid until {day(b.period_end)}.</p>}
        {b.notice && <p className="text-sm text-amber-800">{b.notice}</p>}
        <p className="flex items-center gap-2 text-sm text-slate-700" data-testid="billing-usage">
          <Users size={16} aria-hidden="true" /> {used} active employee{used === 1 ? '' : 's'}{max ? ` of ${max}` : ''}
        </p>
        {max ? (
          <div className="h-2 w-full max-w-md rounded-full bg-slate-100" aria-hidden="true">
            <div className={`h-2 rounded-full ${used >= max ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${Math.min(100, (used / max) * 100)}%` }} />
          </div>
        ) : null}
        {plan.modules && (
          <p className="text-sm text-slate-600">
            Modules: {Object.entries(plan.modules).map(([m, on]) => `${m}${on ? '' : ' (off)'}`).join(', ')}
          </p>
        )}
      </section>

      <section className="card p-5 space-y-3" aria-labelledby="billing-upgrade-h">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="billing-upgrade-h" className="text-base font-semibold text-slate-900">Change Plan</h2>
          <div className="ms-auto inline-flex rounded-lg border border-slate-200 p-0.5" role="group" aria-label="Billing period">
            {['monthly', 'yearly'].map((p) => (
              <button key={p} type="button" onClick={() => setPeriod(p)} aria-pressed={period === p}
                className={`rounded-md px-3 py-1.5 text-sm ${period === p ? 'bg-slate-900 text-white' : 'text-slate-600'}`}>
                {p === 'monthly' ? 'Monthly' : 'Yearly'}
              </button>
            ))}
          </div>
        </div>
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
          {(b.plans || []).map((p) => (
            <div key={p.code} className="rounded-lg border border-slate-200 p-4 space-y-2" data-testid={`billing-plan-${p.code}`}>
              <p className="font-semibold text-slate-900">{p.label}</p>
              <p className="text-sm text-slate-600">{money(period === 'yearly' ? p.yearly : p.monthly, p.currency)} / {period === 'yearly' ? 'year' : 'month'} + tax</p>
              <p className="text-xs text-slate-500">Up to {p.max_employees} employees</p>
              <button type="button" className="btn-primary w-full justify-center" disabled={upgrade.isPending || p.code === plan.code && b.state === 'active'}
                onClick={() => upgrade.mutate(p.code)}>
                {upgrade.isPending && upgrade.variables === p.code ? <Loader2 size={14} className="animate-spin" /> : null}
                {p.code === plan.code ? (b.state === 'active' ? 'Current Plan' : 'Pay for This Plan') : 'Choose'}
              </button>
            </div>
          ))}
        </div>
        {result?.url && (
          <p className="text-sm">
            <a href={result.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-brand-700 underline">
              Open the Payment Page <ExternalLink size={14} aria-hidden="true" />
            </a>
          </p>
        )}
        {result?.invoice && (
          <div className="rounded-lg bg-slate-50 p-3 text-sm" data-testid="billing-transfer">
            <p>Invoice {result.invoice.number}: {money(result.invoice.total, result.invoice.currency)}, due {day(result.invoice.due)}. Pay by bank transfer, quoting the invoice number:</p>
            <Bank bank={result.bank} />
          </div>
        )}
      </section>

      <section className="card p-5" aria-labelledby="billing-inv-h">
        <h2 id="billing-inv-h" className="text-base font-semibold text-slate-900 mb-3">Invoices</h2>
        {(b.invoices || []).length === 0 ? <EmptyState compact icon={CreditCard} title="No Invoices Yet" text="Invoices show here once a plan is paid for." /> : (
          <div className="overflow-x-auto">
            <table className="min-w-full w-full text-sm whitespace-nowrap" data-testid="billing-invoices">
              <thead><tr className="text-start text-slate-500">
                <th className="py-2 pe-3 text-start font-medium">Invoice</th><th className="py-2 pe-3 text-start font-medium">Date</th>
                <th className="py-2 pe-3 text-start font-medium">Amount</th><th className="py-2 pe-3 text-start font-medium">Tax</th>
                <th className="py-2 pe-3 text-start font-medium">Status</th>
              </tr></thead>
              <tbody>
                {b.invoices.map((i) => (
                  <tr key={i.number} className="border-t border-slate-100">
                    <td className="py-2 pe-3 font-medium">{i.number}</td>
                    <td className="py-2 pe-3">{day(i.issued)}</td>
                    <td className="py-2 pe-3">{money(i.total, i.currency)}</td>
                    <td className="py-2 pe-3">{i.tax_label} {money(i.tax, i.currency)}</td>
                    <td className="py-2 pe-3"><Pill tone={INV[i.status] || 'bg-slate-100 text-slate-700'}>{i.status}</Pill></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {b.bank && <div className="mt-4 text-sm"><p className="text-slate-600">Bank transfer details:</p><Bank bank={b.bank} /></div>}
      </section>
    </div>
  )
}
