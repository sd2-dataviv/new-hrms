import { useState } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { Star, Loader2, Copy, CheckCheck, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import EmployeePick from '../components/EmployeePick'

const PERIODS = ['Q1', 'Q2', 'Q3', 'Q4', 'Annual']

const TONES = [
  { value: 'positive',     label: 'Positive',     desc: 'Focus on strengths & achievements' },
  { value: 'constructive', label: 'Constructive',  desc: 'Balanced with areas for improvement' },
  { value: 'neutral',      label: 'Neutral',       desc: 'Objective & data-driven' },
]

const PERIOD_LABELS = {
  Q1: 'Jan – Mar', Q2: 'Apr – Jun', Q3: 'Jul – Sep', Q4: 'Oct – Dec', Annual: 'Full Year',
}

export default function Reviews() {
  const { user } = useAuth()
  const now = new Date()
  const [form, setForm] = useState({
    employee_id:   user?.role === 'admin' ? '' : String(user?.id),
    review_period: 'Q1',
    year:          String(now.getFullYear()),
    tone:          'constructive',
  })
  const [result, setResult] = useState(null)
  const [copied, setCopied]  = useState(false)


  const mutation = useMutation({
    mutationFn: (body) => api.post('/api/reviews/generate', body).then((r) => r.data),
    onSuccess: (data) => { setResult(data); toast.success('Review generated!') },
    onError:   (e)    => toast.error(e.response?.data?.detail || 'Error generating review'),
  })

  const handleGenerate = (e) => {
    e.preventDefault()
    if (!form.employee_id) { toast.error('Select an employee'); return }
    setResult(null)
    mutation.mutate({
      employee_id:   parseInt(form.employee_id),
      review_period: form.review_period,
      year:          parseInt(form.year),
      tone:          form.tone,
    })
  }

  const handleCopy = () => {
    if (!result?.review_text) return
    navigator.clipboard.writeText(result.review_text)
    setCopied(true)
    toast.success('Copied to clipboard!')
    setTimeout(() => setCopied(false), 2000)
  }


  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="page-title flex items-center gap-2">
          <Star size={24} className="text-brand-600" />
          Performance Reviews
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">AI-generated reviews based on attendance & payroll data</p>
      </div>

      <div className="card p-6">
        <h2 className="text-base font-semibold text-slate-800 mb-5">Generate Review</h2>
        <form onSubmit={handleGenerate} className="space-y-4">

          {user?.role === 'admin' && (
            <div>
              <label className="label">Employee</label>
              <EmployeePick
                value={form.employee_id}
                onChange={(e) => setForm({ ...form, employee_id: e.target.value })}
                required
                placeholder="Select employee..."
                optionLabel={(e) => `${e.name} — ${e.department}`}
              />
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label">Year</label>
              <input
                type="number"
                value={form.year}
                onChange={(e) => setForm({ ...form, year: e.target.value })}
                className="input"
              />
            </div>
            <div>
              <label className="label">Review Period</label>
              <div className="flex gap-1.5 flex-wrap">
                {PERIODS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setForm({ ...form, review_period: p })}
                    className={`px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                      form.review_period === p
                        ? 'bg-brand-600 text-white border-brand-600'
                        : 'border-slate-300 text-slate-600 hover:border-brand-400'
                    }`}
                  >
                    {p}
                    <span className="hidden sm:inline ml-1 opacity-70">({PERIOD_LABELS[p]})</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-2">Tone</label>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {TONES.map(({ value, label, desc }) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setForm({ ...form, tone: value })}
                  className={`border rounded-xl p-3 text-left transition-colors ${
                    form.tone === value
                      ? 'border-brand-500 bg-brand-50'
                      : 'border-slate-200 hover:border-slate-300'
                  }`}
                >
                  <p className={`text-sm font-medium ${form.tone === value ? 'text-brand-700' : 'text-slate-700'}`}>{label}</p>
                  <p className="text-xs text-slate-400 mt-0.5">{desc}</p>
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-400 bg-slate-50 rounded-lg px-4 py-2.5">
            <Info size={13} className="shrink-0" />
            Review is generated from real attendance and payroll data — no fabricated details
          </div>

          <button
            type="submit"
            disabled={mutation.isPending}
            className="flex items-center gap-2 bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white font-medium px-6 py-2.5 rounded-lg text-sm"
          >
            {mutation.isPending ? <Loader2 size={16} className="animate-spin" /> : <Star size={16} />}
            {mutation.isPending ? 'Generating review...' : 'Generate Review'}
          </button>
        </form>
      </div>

      {result && (
        <div className="card p-6 space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                {result.review_period} {result.year} Review — {result.employee_name}
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">{result.designation} · {result.department}</p>
            </div>
            <button
              onClick={handleCopy}
              className="flex items-center gap-1.5 text-xs text-slate-500 hover:text-brand-600 border border-slate-200 rounded-lg px-3 py-1.5 hover:border-brand-300 transition-colors shrink-0"
            >
              {copied ? <CheckCheck size={13} className="text-green-500" /> : <Copy size={13} />}
              {copied ? 'Copied!' : 'Copy'}
            </button>
          </div>

          {/* Stats strip */}
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {[
              ['Attendance Days', result.attendance_days],
              ['Late Arrivals',   result.late_days],
              ['Avg Utilization', `${result.avg_utilization}%`],
            ].map(([label, val]) => (
              <div key={label} className="bg-slate-50 rounded-lg p-3 text-center">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="text-lg font-bold text-slate-900 mt-0.5">{val}</p>
              </div>
            ))}
          </div>

          {/* Review text */}
          <div className="bg-slate-50 rounded-xl p-5">
            <pre className="whitespace-pre-wrap text-sm text-slate-700 font-sans leading-relaxed">
              {result.review_text}
            </pre>
          </div>

          <p className="text-xs text-slate-400 flex items-center gap-1">
            <Info size={11} />
            Tone: <span className="capitalize font-medium text-slate-500">{result.tone}</span>
            &nbsp;· Generated by AI — review before sharing
          </p>
        </div>
      )}
    </div>
  )
}
