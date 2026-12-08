import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Check, Copy } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'

// Roadmap 29 F: bits shared by Channels, the vacancy's posts and Reports

export const MASK = '***'
export const SECRET_KEYS = ['api_key', 'client_secret', 'token', 'password', 'secret', 'webhook_secret']
export const FIELD_LABEL = {
  base_url: 'API base URL', api_key: 'API key', account_id: 'Account ID', token: 'Access token', client_secret: 'Client secret',
  host: 'IMAP host', port: 'Port', user: 'User name', password: 'Password', folder: 'Folder', ssl: 'Use SSL',
  webhook_secret: 'Webhook secret', address: 'Mailbox address (jobs@…)',
}
export const FIELD_HINT = {
  base_url: 'from the portal, https://…', account_id: 'optional', port: 'usually 993', folder: 'INBOX if empty',
  address: 'shown to HR; jobs+V-0003@… routes a mail to that vacancy',
}
export const POST_STATUS = {
  draft: ['Draft', 'slate'], live: ['Live', 'green'], manual: ['Posted by hand', 'blue'], failed: ['Failed', 'red'], closed: ['Closed', 'slate'],
}
export const MAIL_STATUS = {
  new: ['New', 'slate'], made: ['Made an applicant', 'green'], duplicate: ['Already known', 'blue'], skipped: ['Skipped', 'amber'], failed: ['Failed', 'red'],
}

export function useEntities() {
  return useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export function CopyButton({ text, label = 'Copy', testid, className = 'btn-secondary text-xs' }) {
  const [done, setDone] = useState(false)
  const go = async () => {
    if (await copyText(text)) { setDone(true); setTimeout(() => setDone(false), 1500) } else toast.error('Could not copy: select the text and copy it')
  }
  return (
    <button type="button" className={className} onClick={go} data-testid={testid} aria-label={label === 'Copy' ? undefined : label}>
      {done ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />} {done ? 'Copied' : label}
    </button>
  )
}

// A read-only link with a copy button
export function LinkBox({ url, testid, label = 'Link' }) {
  return (
    <div className="flex items-center gap-2 min-w-0">
      <input className="input font-mono text-xs flex-1 min-w-0" readOnly value={url} aria-label={label} dir="ltr" onFocus={(e) => e.target.select()} data-testid={testid} />
      <CopyButton text={url} />
    </div>
  )
}
