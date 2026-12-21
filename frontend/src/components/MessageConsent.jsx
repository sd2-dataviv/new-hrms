import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { MessageCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useI18n } from '../i18n'

/* The employee's own yes / no to WhatsApp / SMS messages (Phase 7 B). WhatsApp
 * requires the person's consent; HR can see when it was given. */
export default function MessageConsent() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const { data: me } = useQuery({ queryKey: ['me-consent'], queryFn: () => api.get('/api/auth/me').then((r) => r.data) })
  const [yes, setYes] = useState(false)
  useEffect(() => { if (me) setYes(!!me.whatsapp_opt_in) }, [me])
  const save = useMutation({
    mutationFn: (v) => api.put(`/api/employees/${me.id}`, { whatsapp_opt_in: v }).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['me-consent'] }); toast.success(r.whatsapp_opt_in ? t('msg.on') : t('msg.off')) },
    onError: () => { setYes(!!me?.whatsapp_opt_in); toast.error(t('common.error')) },
  })
  if (!me) return null
  return (
    <div className="card p-4 flex flex-wrap items-center gap-3" data-testid="message-consent">
      <MessageCircle size={18} className="text-emerald-600" />
      <div className="flex-1 min-w-[200px]">
        <p className="text-sm font-medium text-slate-900">{t('msg.title')}</p>
        <p className="text-xs text-slate-500">{me.phone ? t('msg.hint', { phone: me.phone }) : t('msg.no_phone')}</p>
      </div>
      <label className="flex min-h-10 items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" aria-label={t('msg.title')} disabled={!me.phone || save.isPending} checked={yes}
          onChange={(e) => { setYes(e.target.checked); save.mutate(e.target.checked) }} />
        {t('msg.yes')}
      </label>
    </div>
  )
}
