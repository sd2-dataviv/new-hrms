import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { hiddenByPlan, usePlan } from '../../services/plan'
import { readPref } from './common'
import { ASSISTANT } from './pages'

export const AI_MODEL = ['ai-model']
export const MODEL_FRESH = 5 * 60_000
export const loadModel = () => api.get('/api/ai/model').then((r) => r.data)
const parse = (text) => { try { return JSON.parse(text) || null } catch { return null } }

/* Plan G: may this person use the AI Assistant, and what is switched on (GET /api/ai/model).
 * One query for the top bar, the menu and the chat. The last answer is kept in this browser
 * (hr.ai.setup.<id>), so nothing pops in on the next load. Not asked while the AI is off for the company. */
export function useAiAccess() {
  const { user, can, meChecked } = useAuth()
  const signedIn = !!user && !user.alumni && !user.must_change_password
  const plan = usePlan(signedIn)
  const off = hiddenByPlan(plan.data, ASSISTANT)
  const q = useQuery({
    queryKey: AI_MODEL, queryFn: loadModel, staleTime: MODEL_FRESH, retry: false,
    enabled: signedIn && !plan.isPending && !off,
  })
  const [kept] = useState(() => parse(readPref('setup', user?.id)))
  const model = q.data || null
  const failed = q.isError
  // An older server does not say `allowed`: then the permission decides, once it is known
  const byRole = meChecked ? can('ai.query') : null
  const verdict = (m) => (!m ? null : typeof m.allowed === 'boolean' ? m.allowed : byRole)
  const said = model ? verdict(model) : failed ? null : verdict(kept)
  const waiting = !off && !failed && said === null
  const setup = model || kept
  const { refetch } = q

  return useMemo(() => ({
    model,                                        // the answer of this visit, null until it is in
    features: setup?.features || null,
    attach: setup?.attach || null,
    allowed: !off && said === true,               // the icon and the menu item
    denied: !off && said === false,               // "not switched on for you"
    waiting,                                      // nothing is known yet
    available: model ? model.available !== false : true,
    refetch,
  }), [model, setup, off, said, waiting, refetch])
}
