// 51: saved chats and chat files on the real stack, without the model: a file is checked by its content, read,
// opened by its owner only, and what cannot be is refused before any answer starts.
// Plan G: who may use the assistant, the app's pages and a person's own payslips.
import { test, expect, apiAs } from './fixtures'

const file = (name, text, mimeType = 'text/plain') => ({ multipart: { file: { name, mimeType, buffer: Buffer.from(text) } } })

test('the assistant page is told what is switched on', async () => {
  const hr = await apiAs('admin')
  const model = await (await hr.get('/api/ai/model')).json()
  expect(Object.keys(model.features).sort()).toEqual(['everyone', 'files', 'history', 'voice'])
  expect(model.allowed).toBe(true)
  expect(model.attach).toMatchObject({ max_mb: 8, max_files: 3 })
  expect(model.attach.accept).toContain('.pdf')
  const view = await (await hr.get('/api/ai/settings')).json()
  expect(view.features).toEqual(model.features)
})

test('a chat file is read, opened by its owner only, and removed', async () => {
  const hr = await apiAs('admin')
  const other = await apiAs('alice')
  const up = await hr.post('/api/llm/attachments', file('rule.txt', 'Notice period: 60 days'))
  expect(up.status()).toBe(201)
  const f = await up.json()
  expect(f).toMatchObject({ name: 'rule.txt', kind: 'txt', size: 22 })
  expect(['ready', 'held']).toContain(f.status)                       // held: the stack's virus scanner is down
  if (f.status === 'ready') {
    expect(await (await hr.get(`/api/llm/attachments/${f.id}/file`)).text()).toBe('Notice period: 60 days')
  }
  expect((await other.get(`/api/llm/attachments/${f.id}/file`)).status()).toBe(404)
  expect((await other.delete(`/api/llm/attachments/${f.id}`)).status()).toBe(404)
  expect((await other.post('/api/llm/query/stream', { data: { question: 'hi', save: true, attachment_ids: [f.id] } })).status()).toBe(422)
  expect((await hr.delete(`/api/llm/attachments/${f.id}`)).status()).toBe(204)
  expect((await hr.get(`/api/llm/attachments/${f.id}/file`)).status()).toBe(404)
})

test('a file is judged by what is in it, and a wrong chat or file id stops the question', async () => {
  const hr = await apiAs('admin')
  expect((await hr.post('/api/llm/attachments', file('tool.pdf', 'MZ\u0090\u0000 a program', 'application/pdf'))).status()).toBe(415)
  expect((await hr.post('/api/llm/attachments', file('empty.txt', ''))).status()).toBe(422)
  expect((await hr.post('/api/llm/query/stream', { data: { question: 'hi', conversation_id: '0'.repeat(32) } })).status()).toBe(404)
  expect((await hr.post('/api/llm/query/stream', { data: { question: 'hi', save: true, attachment_ids: ['nope'] } })).status()).toBe(422)
  expect((await hr.get(`/api/llm/conversations/${'0'.repeat(32)}`)).status()).toBe(404)
  expect((await hr.patch(`/api/llm/conversations/${'0'.repeat(32)}`, { data: { title: 'x' } })).status()).toBe(404)
  const list = await (await hr.get('/api/llm/conversations?q=zzzz-nothing')).json()
  expect(list).toEqual({ items: [], total: 0 })
})

test('everyone may use the assistant until HR keeps it to HR', async () => {
  const hr = await apiAs('admin')
  const emp = await apiAs('alice')
  try {
    const mine = await (await emp.get('/api/ai/model')).json()
    expect(mine.allowed).toBe(true)
    // which model, or why it is down (the server's address), is HR's to know
    for (const key of ['model', 'auto', 'error']) expect(mine).not.toHaveProperty(key)
    expect((await emp.get('/api/llm/conversations')).status()).toBe(200)
    const off = await hr.put('/api/ai/settings', { data: { everyone: false } })
    expect(off.status()).toBe(200)
    expect((await off.json()).features.everyone).toBe(false)
    expect((await (await emp.get('/api/ai/model')).json()).allowed).toBe(false)
    const no = await emp.get('/api/llm/conversations')
    expect(no.status()).toBe(403)
    expect((await no.json()).detail).toContain('not switched on for you')
    expect((await emp.post('/api/llm/query/stream', { data: { question: 'hi' } })).status()).toBe(403)
    expect((await hr.get('/api/llm/conversations')).status()).toBe(200)          // HR keeps it
    expect((await emp.put('/api/ai/settings', { data: { everyone: true } })).status()).toBe(403)
  } finally {
    await hr.put('/api/ai/settings', { data: { everyone: true } })
  }
  expect((await (await emp.get('/api/ai/model')).json()).allowed).toBe(true)
})

test('the app map gives a person their own pages, and a wrong page on a question is dropped', async () => {
  const hr = await apiAs('admin')
  const emp = await apiAs('alice')
  const mine = (await (await emp.get('/api/app/pages')).json()).items.map((p) => p.path)
  const all = (await (await hr.get('/api/app/pages')).json()).items.map((p) => p.path)
  expect(mine).toContain('/leaves')
  expect(mine).not.toContain('/audit-logs')
  expect(all).toContain('/audit-logs')
  const found = (await (await hr.get('/api/app/pages?q=update the leave policy&limit=3')).json()).items
  expect(found[0]).toMatchObject({ path: '/hr-policies', label: 'HR Policies' })
  expect((await emp.get('/api/app/pages?q=audit log')).status()).toBe(200)
  // a page that is not a dict, or far too long, never stops the question: it is refused for other reasons only
  const odd = await emp.post('/api/llm/query/stream', { data: { question: 'hi', page: 'x', conversation_id: '0'.repeat(32) } })
  expect(odd.status()).toBe(404)
})

test('a person reads only their own finalised payslips', async () => {
  const emp = await apiAs('alice')
  const r = await emp.get('/api/payroll/me?months=6')
  expect(r.status()).toBe(200)
  const slips = await r.json()
  const me = (await (await emp.get('/api/auth/me')).json()).id
  expect(slips.length).toBeLessThanOrEqual(6)
  for (const s of slips) {
    expect(s.employee_id).toBe(me)
    expect(s.status).toBe('final')
  }
  expect((await emp.get('/api/payroll/me?months=0')).status()).toBe(422)
})
