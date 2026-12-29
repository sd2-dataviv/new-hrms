/* §81: the regret letters' signatory (anyone working here, an SVP too) saves their own signature from My Profile. */
import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Loader2, PenLine, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import SignaturePad from './SignaturePad'
import { FieldError } from './journeyCommon'
import { useI18n } from '../i18n'

export default function MySignatureCard() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const pad = useRef(null)
  const [drawing, setDrawing] = useState('')
  const [err, setErr] = useState('')
  const q = useQuery({ queryKey: ['my-regret-signature'], queryFn: () => api.get('/api/recruit/regret-signature/mine').then((r) => r.data),
    staleTime: 60_000 })
  const refresh = () => qc.invalidateQueries({ queryKey: ['my-regret-signature'] })
  const save = useMutation({
    mutationFn: () => api.put('/api/recruit/regret-signature/mine', { drawing }).then((r) => r.data),
    onSuccess: () => { pad.current?.clear(); setDrawing(''); toast.success(t('profile.sign.done')); refresh() },
    onError: (e) => setErr(fieldErrors(e).drawing || errorText(e, t('profile.sign.fail'))),
  })
  const remove = useMutation({
    mutationFn: () => api.delete('/api/recruit/regret-signature/mine').then((r) => r.data),
    onSuccess: () => { toast.success(t('profile.sign.removed')); refresh() },
    onError: (e) => toast.error(errorText(e, t('profile.sign.fail'))),
  })
  const d = q.data
  if (!d?.signatory) return null
  const busy = save.isPending || remove.isPending
  return (
    <section id="my-signature" className="card p-4 sm:p-5 space-y-3 scroll-mt-20" aria-labelledby="my-signature-title" data-testid="p15-my-signature">
      <h2 id="my-signature-title" className="section-title flex items-center gap-2"><PenLine size={18} aria-hidden="true" /> {t('profile.sign.title')}</h2>
      <p className="text-sm text-slate-600">{t('profile.sign.intro')}</p>
      <p className="text-sm text-slate-700" data-testid="p15-my-signature-as"><bdi>{t('profile.sign.as', { name: d.name, title: d.title })}</bdi></p>
      <p className="text-sm text-slate-700" role="status" data-testid="p15-my-signature-state">
        {d.has_signature
          ? <><CheckCircle2 size={14} className="inline me-1 text-emerald-700" aria-hidden="true" />{t('profile.sign.saved', { date: (d.signed_at || '').slice(0, 10) })}</>
          : t('profile.sign.none')}
      </p>
      <SignaturePad ref={pad} id="p15-my-signature-pad" label={t('profile.sign.pad')} testid="p15-my-signature-pad" error={err} disabled={busy}
        describedBy={err ? 'p15-my-signature-pad-error' : undefined} onChange={(v) => { setDrawing(v); setErr('') }} />
      <FieldError id="p15-my-signature-pad-error" text={err} />
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="p15-my-signature-save"
          onClick={() => { if (!drawing) { setErr(t('profile.sign.empty')); return } save.mutate() }}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <PenLine size={15} aria-hidden="true" />}
          {save.isPending ? t('profile.sign.saving') : t('profile.sign.save')}
        </button>
        {d.has_signature && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={busy} onClick={() => remove.mutate()} data-testid="p15-my-signature-remove">
            <Trash2 size={15} aria-hidden="true" /> {t('profile.sign.remove')}
          </button>
        )}
      </div>
    </section>
  )
}
