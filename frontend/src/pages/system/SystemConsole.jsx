import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Building2, Factory, UserCog, ShieldCheck, ScrollText, KeyRound, LogOut, LayoutDashboard, Settings as Gear } from 'lucide-react'
import sys, { clearSystemSession, systemToken } from '../../services/systemApi'
import LoadError from '../../components/LoadError'
import Overview from './Overview'
import Companies from './Companies'
import CompanySetup from './CompanySetup'
import Sites from './Sites'
import Admins from './Admins'
import Roots from './Roots'
import Audit from './Audit'
import Settings from './Settings'
import Account from './Account'

/* Roadmap 20: the system console (/system). The root runs the installation: its overview (55), companies (legal
 * entities) and their setup (53), sites, the Admins (HR Heads) of those companies, other roots, the audit of what
 * roots did, and the servers and keys every company uses (57). No employee data here. English only, left to right. */

const TABS = [
  ['overview', 'Overview', LayoutDashboard], ['companies', 'Companies', Building2], ['factories', 'Sites', Factory], ['admins', 'Admins', UserCog],
  ['roots', 'System Roots', ShieldCheck], ['audit', 'Audit', ScrollText], ['settings', 'Settings', Gear], ['account', 'My Account', KeyRound],
]

export default function SystemConsole() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'overview'
  const setup = tab === 'companies' ? params.get('setup') : null
  const signedIn = !!systemToken()
  const meQ = useQuery({ queryKey: ['sys', 'me'], queryFn: () => sys.get('/api/system/me').then((r) => r.data), enabled: signedIn })
  const me = meQ.data
  if (!signedIn) return <Navigate to="/system/login" replace />

  const signOut = async () => {
    try { await sys.post('/api/system/auth/logout') } catch { /* signing out anyway */ }
    clearSystemSession()
    navigate('/system/login', { replace: true })
  }
  const openSetup = (c) => setParams({ tab: 'companies', setup: String(c.id) })
  const closeSetup = () => setParams({ tab: 'companies' })

  return (
    <div className="min-h-screen bg-slate-50" dir="ltr" lang="en">
      <header className="bg-ink-950 text-white">
        <div className="mx-auto max-w-6xl px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="h-8 w-8 shrink-0 rounded-lg bg-brand-600 flex items-center justify-center"><ShieldCheck size={16} aria-hidden="true" /></div>
            <div className="min-w-0"><p className="font-semibold leading-tight">System Console</p><p className="truncate text-xs text-slate-300" title={me?.name || ''}>{me?.name || ''}</p></div>
          </div>
          <button type="button" onClick={signOut} className="flex items-center gap-1.5 rounded-lg text-sm text-slate-300 hover:text-white min-h-11 px-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400" data-testid="sys-signout">
            <LogOut size={15} aria-hidden="true" /> Sign Out</button>
        </div>
        <nav className="mx-auto max-w-6xl px-2 flex gap-1 overflow-x-auto scroll-thin" aria-label="System console">
          {TABS.map(([k, label, Icon]) => (
            <button key={k} type="button" onClick={() => setParams({ tab: k })} aria-current={tab === k ? 'page' : undefined}
              className={`flex min-h-11 items-center gap-1.5 whitespace-nowrap px-3 text-sm border-b-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-400 ${tab === k ? 'border-brand-400 text-white' : 'border-transparent text-slate-300 hover:text-white'}`}
              data-testid={`sys-tab-${k}`}>
              <Icon size={15} aria-hidden="true" /> {label}</button>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {tab === 'overview' && <Overview tabs={TABS} />}
        {tab === 'companies' && (setup ? <CompanySetup companyId={setup} onClose={closeSetup} /> : <Companies onSetup={openSetup} />)}
        {tab === 'factories' && <Sites />}
        {tab === 'admins' && <Admins />}
        {tab === 'roots' && <Roots />}
        {tab === 'audit' && <Audit />}
        {tab === 'settings' && <Settings />}
        {tab === 'account' && (meQ.isError
          ? <LoadError error={meQ.error} onRetry={meQ.refetch} retrying={meQ.isFetching} fallback="Could not load your account" />
          : me && <Account me={me} />)}
      </main>
    </div>
  )
}
