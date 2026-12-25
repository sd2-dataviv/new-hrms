import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Lock, LockOpen } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { splitErrors, FormError } from './expenseCommon'
import { ConfirmDialog } from './hiringCommon'
import { useVaultRefresh } from './vaultCommon'

// Phase 5: Mark / Remove Restricted (the server says who may); not in vaultCommon, which is in the first bundle
export default function RestrictToggle({ doc, testid, className = '' }) {
  const refresh = useVaultRefresh()
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  const on = !!doc.restricted
  const save = useMutation({
    mutationFn: () => api.put(`/api/vault/documents/${doc.id}/restricted`, { restricted: !on }).then((r) => r.data),
    onSuccess: (d) => { toast.success(d?.restricted ? `${doc.label} marked restricted` : `${doc.label} no longer restricted`); setOpen(false); refresh() },
    onError: (e) => setError(splitErrors(e, [], 'Could not change it').toast),
  })
  const Icon = on ? LockOpen : Lock
  const label = on ? 'Remove Restricted' : 'Mark Restricted'
  return (
    <>
      <button type="button" className={`btn-secondary text-xs min-h-11 sm:min-h-0 justify-center ${className}`} onClick={() => { setError(''); setOpen(true) }}
        data-testid={testid} aria-label={`${label}: ${doc.label}`}>
        <Icon size={14} aria-hidden="true" /> {label}
      </button>
      {open && (
        <ConfirmDialog title={on ? 'Remove the Restriction?' : 'Mark as Restricted?'} confirmLabel={label} busy={save.isPending}
          onConfirm={() => { setError(''); save.mutate() }} onClose={() => { if (!save.isPending) setOpen(false) }} testid={testid && `${testid}-dialog`}>
          {on ? <p>Every HR person who sees documents can open the {doc.label} again.</p> : (
            <>
              <p>Only HR who see restricted documents (for example a medical report or a police record) can open the {doc.label}.</p>
              <p>Other HR people see it listed, without its number or file, and it is no longer shared with any manager.</p>
            </>
          )}
          <FormError text={error} testid={testid && `${testid}-error`} />
        </ConfirmDialog>
      )}
    </>
  )
}
