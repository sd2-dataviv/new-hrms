// The app map: the menu as data for the AI Assistant (backend/app/ai/app_map.json), read by
// backend/app/services/app_map.py. Its source is the menu itself: navItems and SPACE_GROUPS in
// src/components/Sidebar.jsx, the English names in src/i18n/messages, MODULE_PATHS in src/services/plan.js.
//
//   node scripts/build-app-map.mjs           write the map
//   node scripts/build-app-map.mjs --check   exit 1 when the map is out of date, or a page has no note
//   node scripts/build-app-map.mjs --cases   the real menu for sample people (backend/tests/test_app_map.py)
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const at = (rel) => new URL(rel, import.meta.url)
const SIDEBAR = at('../src/components/Sidebar.jsx')
const PLAN = at('../src/services/plan.js')
const MAP = at('../../backend/app/ai/app_map.json')
const NOTES = at('../../backend/app/ai/app_notes.json')
const ME = 'frontend/scripts/build-app-map.mjs'

// Every field a menu item may carry. A new one stops the build: decide what it means for the map first.
const SHOWN_ONLY = ['icon', 'badge', 'key', 'testid']                       // looks and names: not in the map
const TEXT = ['to', 'label', 'me', 'manage', 'manageNeeds', 'permission', 'without', 'area', 'when']
const FLAGS = ['cloud', 'profile']
// The rules of WHEN in backend/app/services/app_map.py: a `when` of the menu needs one of the same name
const WHEN_RULES = ['cases', 'ai']

function fail(message) {
  console.error(`build-app-map: ${message}`)
  process.exit(1)
}

const read = (url) => readFileSync(url, 'utf8').replace(/\r\n/g, '\n')

// The index of the bracket that closes the one at `open` (strings and comments are skipped)
function closing(src, open, file) {
  const pairs = { '(': ')', '[': ']', '{': '}' }
  const stack = []
  for (let i = open; i < src.length; i++) {
    const c = src[i]
    if (c === "'" || c === '"' || c === '`') {
      for (i++; i < src.length && src[i] !== c; i++) if (src[i] === '\\') i++
    } else if (c === '/' && src[i + 1] === '/') {
      i = src.indexOf('\n', i)
      if (i < 0) break
    } else if (c === '/' && src[i + 1] === '*') {
      i = src.indexOf('*/', i) + 1
      if (i < 1) break
    } else if (pairs[c]) {
      stack.push(pairs[c])
    } else if (c === ')' || c === ']' || c === '}') {
      if (stack.pop() !== c) break
      if (!stack.length) return i
    }
  }
  return fail(`${file}: the brackets after position ${open} do not close`)
}

// `export const NAME = [ ... ]` or `{ ... }`: the literal's text
function literal(src, name, file) {
  const m = new RegExp(`^export const ${name} = ([\\[{])`, 'm').exec(src)
  if (!m) fail(`${file}: "export const ${name} =" not found. Has it moved? Then update ${ME}.`)
  const open = m.index + m[0].length - 1
  return src.slice(open, closing(src, open, file) + 1)
}

// `function NAME(...) { ... }`: its whole text
function fn(src, name, file) {
  const m = new RegExp(`^(?:export )?function ${name}\\(`, 'm').exec(src)
  if (!m) fail(`${file}: function ${name} not found. Has the menu's rule moved? Then update ${ME}.`)
  const params = closing(src, m.index + m[0].length - 1, file)
  const body = src.indexOf('{', params)
  return src.slice(m.index, closing(src, body, file) + 1).replace(/^export /, '')
}

// `const NAME = <one line>`: its text
function oneLine(src, name, file) {
  const m = new RegExp(`^const ${name} = .+$`, 'm').exec(src)
  if (!m) fail(`${file}: "const ${name} =" not found. Then update ${ME}.`)
  return m[0]
}

function run(names, values, body, what) {
  try {
    return new Function(...names, `"use strict"; ${body}`)(...values)
  } catch (err) {
    return fail(`${what} could not be read: ${err.message}. The generator knows only plain values, the icons and `
      + `the text constants above navItems.`)
  }
}

// ─────────────────────────────────────────────────────────────── the menu's own code

function menu() {
  const src = read(SIDEBAR)
  const file = 'Sidebar.jsx'
  const head = src.slice(0, src.search(/^export const navItems = \[/m))
  // what navItems may name: the icons, and text constants such as TEAM
  const icons = (/import \{([^}]*)\} from 'lucide-react'/.exec(head)?.[1] || '')
    .split(',').map((s) => s.trim().split(/\s+as\s+/).pop()).filter(Boolean)
  if (!icons.length) fail(`${file}: the lucide-react import was not found`)
  const consts = [...head.matchAll(/^const ([A-Z][A-Z0-9_]*) = '([^']*)'/gm)].map((m) => [m[1], m[2]])
  const text = literal(src, 'navItems', file)
  const items = run([...icons, ...consts.map((c) => c[0])], [...icons, ...consts.map((c) => c[1])],
    `return ${text}`, `${file}: navItems`)
  const lines = (text.match(/^\s*\{ to: /gm) || []).length
  if (!Array.isArray(items) || items.length !== lines) {
    fail(`${file}: navItems has ${lines} lines that start an item but ${items?.length} items were read. `
      + `Keep one item a line, starting with "{ to:".`)
  }
  const groups = run([], [], `return ${literal(src, 'SPACE_GROUPS', file)}`, `${file}: SPACE_GROUPS`)
  const shown = /shown: \{([^}]*)\}/.exec(fn(src, 'useMenuShown', file))?.[1] || ''
  const whenKeys = [...shown.matchAll(/(\w+)\s*:/g)].map((m) => m[1])

  const plan = read(PLAN)
  const modulePaths = run([], [], `return ${literal(plan, 'MODULE_PATHS', 'plan.js')}`, 'plan.js: MODULE_PATHS')
  // the menu's real rule, run as it is written
  const rule = run(['navItems', 'SPACE_GROUPS', 'MODULE_PATHS'], [items, groups, modulePaths], [
    oneLine(src, 'pathOf', file), oneLine(plan, 'under', 'plan.js'), fn(plan, 'hiddenByPlan', 'plan.js'),
    fn(src, 'allowed', file), fn(src, 'visibleMenu', file), 'return { visibleMenu, pathOf, under }',
  ].join('\n'), 'The menu rule (allowed, visibleMenu, hiddenByPlan)')
  return { items, groups, whenKeys, modulePaths, ...rule }
}

async function english() {
  const areas = (await import(at('../src/i18n/areas.js'))).default
  const en = {}
  for (const area of areas) Object.assign(en, (await import(at(`../src/i18n/messages/${area}.js`))).default.en || {})
  return en
}

// ─────────────────────────────────────────────────────────────── the map

function check(items, groups, whenKeys) {
  const known = new Set([...SHOWN_ONLY, ...TEXT, ...FLAGS])
  const seen = new Set()
  items.forEach((i, n) => {
    const name = `Sidebar.jsx navItems[${n}] (${typeof i?.to === 'string' ? i.to : '?'})`
    if (!i || typeof i !== 'object') fail(`${name} is not an item`)
    for (const [k, v] of Object.entries(i)) {
      if (!known.has(k)) fail(`${name} has a field the app map does not know: "${k}". Add it to ${ME} and to pages_for in backend/app/services/app_map.py.`)
      if (typeof v === 'function' && k !== 'icon') fail(`${name}: "${k}" is a function. Give the condition a name (when: 'name', set in useMenuShown) so the map can carry it.`)
      if (TEXT.includes(k) && (typeof v !== 'string' || !v)) fail(`${name}: "${k}" must be text`)
      if (FLAGS.includes(k) && typeof v !== 'boolean') fail(`${name}: "${k}" must be true or false`)
    }
    if (typeof i.to !== 'string' || !i.to.startsWith('/')) fail(`${name}: "to" must be an address that starts with /`)
    if (!i.label) fail(`${name} has no label`)
    if (seen.has(i.to)) fail(`${name}: the address is in navItems twice`)
    seen.add(i.to)
    if (!i.me && !i.manage && !i.profile) fail(`${name} is in no space (me, manage or profile): nobody would see it`)
    if (i.profile && (i.me || i.manage)) fail(`${name} is in the profile menu and in a space: the map takes one`)
    if (i.me && !groups.me.includes(i.me)) fail(`${name}: "${i.me}" is not a My Space group (SPACE_GROUPS.me)`)
    if (i.manage && !groups.manage.includes(i.manage)) fail(`${name}: "${i.manage}" is not a Manage group (SPACE_GROUPS.manage)`)
    if (i.manageNeeds && !i.manage) fail(`${name}: manageNeeds without manage`)
    if (i.when && !whenKeys.includes(i.when)) fail(`${name}: when: '${i.when}' is not set in useMenuShown's "shown"`)
    if (i.when && !WHEN_RULES.includes(i.when)) fail(`${name}: when: '${i.when}' has no rule in the app map. Add it to WHEN in backend/app/services/app_map.py, then to WHEN_RULES in ${ME}.`)
  })
}

function build(m, en) {
  const label = (key) => en[key] ?? fail(`i18n: the English text of ${key} is missing (src/i18n/messages/nav.js)`)
  const pages = m.items.map((i) => {
    const path = m.pathOf(i.to)
    const p = { path: i.to, label: en[`nav.${i.key || path.slice(1)}`] ?? i.label }
    if (p.label !== i.label) p.code_label = i.label
    if (i.me) p.me = i.me
    if (i.manage) p.manage = i.manage
    if (i.manageNeeds) p.manage_needs = i.manageNeeds
    if (i.profile) p.profile = true
    if (i.permission) p.permission = i.permission
    if (i.without) p.without = i.without
    if (i.area) p.area = i.area
    if (i.cloud) p.cloud = true
    if (i.when) p.when = i.when
    const modules = Object.keys(m.modulePaths).filter((mod) => m.under(path, mod))
    if (modules.length) p.modules = modules
    return p
  })
  const head = {
    source: `Made by ${ME} from the menu (Sidebar.jsx). Do not edit: run it again.`,
    spaces: { me: label('nav.space.me'), manage: label('nav.space.manage') },
    profile: label('nav.group.Profile'),
    groups: Object.fromEntries(['me', 'manage'].map((s) => [s, m.groups[s].map((g) => [g, label(`nav.group.${g}`)])])),
    when: WHEN_RULES.filter((w) => m.items.some((i) => i.when === w)),      // the ones the menu uses
    modules: Object.keys(m.modulePaths),
  }
  const lines = Object.entries(head).map(([k, v]) => `  ${JSON.stringify(k)}: ${JSON.stringify(v)}`)
  lines.push(`  "pages": [\n${pages.map((p) => `    ${JSON.stringify(p)}`).join(',\n')}\n  ]`)
  return { pages, text: `{\n${lines.join(',\n')}\n}\n` }
}

// ─────────────────────────────────────────────────────────────── sample people, through the real rule

function cases(m) {
  const all = [...new Set(m.items.flatMap((i) => [i.permission, i.manageNeeds, i.without]).filter(Boolean))].sort()
  const areas = [...new Set(m.items.map((i) => i.area).filter(Boolean))].sort()
  const mods = Object.keys(m.modulePaths)
  const whens = [...new Set(m.items.map((i) => i.when).filter(Boolean))]
  const every = Object.fromEntries(whens.map((w) => [w, true]))
  const list = [
    { name: 'nothing', perms: [] },
    ...whens.map((w) => ({ name: `nothing, when ${w}`, perms: [], shown: { [w]: true } })),
    { name: 'everything', perms: all },
    { name: 'everything, every when, on the cloud', perms: all, shown: every, plan: { cloud: true, company_off: [], modules_off: [] } },
    ...all.map((p) => ({ name: `only ${p}`, perms: [p] })),
    { name: 'custom role, no area', perms: [...all, 'hr.custom'] },
    { name: 'custom role, every area', perms: [...all, 'hr.custom', ...areas.map((a) => `area.${a}.view`)] },
    ...areas.map((a) => ({ name: `custom role, ${a}`, perms: [...all, 'hr.custom', `area.${a}.view`] })),
    ...mods.map((x) => ({ name: `company without ${x}`, perms: all, plan: { cloud: false, company_off: [x] } })),
    ...mods.map((x) => ({ name: `plan without ${x}`, perms: all, plan: { cloud: true, company_off: [], modules_off: [x] } })),
    { name: 'a plan that is not the cloud', perms: all, plan: { cloud: false, company_off: [], modules_off: mods } },
    { name: 'nothing, company without gate and hiring', perms: [], plan: { cloud: false, company_off: ['gate', 'hiring'] } },
  ]
  return list.map((c) => {
    const can = (p) => c.perms.includes(p)
    const v = m.visibleMenu(can, c.plan || null, c.shown || {})
    const space = (s) => v[s].map((g) => [g.group, g.items.map((i) => i.to)])
    return { name: c.name, perms: c.perms, plan: c.plan || null, shown: c.shown || {},
      menu: { me: space('me'), manage: space('manage'), profile: v.profile.map((i) => i.to) } }
  })
}

// ─────────────────────────────────────────────────────────────── run

const mode = process.argv[2] || ''
if (!['', '--check', '--cases'].includes(mode)) fail(`unknown option ${mode}: use --check, --cases or nothing`)
const m = menu()
check(m.items, m.groups, m.whenKeys)

if (mode === '--cases') {
  process.stdout.write(`${JSON.stringify(cases(m))}\n`)
} else {
  const { pages, text } = build(m, await english())
  const problems = []
  if (mode === '--check') {
    const have = existsSync(MAP) ? read(MAP) : null
    if (have !== text) problems.push(`${fileURLToPath(MAP)} is ${have === null ? 'missing' : 'out of date'}: the menu changed. Run: node scripts/build-app-map.mjs`)
  } else {
    writeFileSync(MAP, text)
    console.log(`${pages.length} pages written to ${fileURLToPath(MAP)}`)
  }
  // the hand-written notes: one for every page, none for a page that is gone
  let notes = null
  try {
    notes = existsSync(NOTES) ? JSON.parse(read(NOTES)).pages : null
  } catch (err) {
    problems.push(`${fileURLToPath(NOTES)} is not valid JSON: ${err.message}`)
  }
  if (notes) {
    const paths = new Set(pages.map((p) => p.path))
    for (const p of pages) if (!notes[p.path]?.what) problems.push(`No note for ${p.path} (${p.label}): add "what" and "words" to backend/app/ai/app_notes.json`)
    for (const k of Object.keys(notes)) if (!paths.has(k)) problems.push(`A note for ${k}, which is not in the menu: remove it from backend/app/ai/app_notes.json`)
  } else if (!problems.length || mode === '--check') {
    problems.push(`${fileURLToPath(NOTES)} is missing: the pages have no notes`)
  }
  for (const p of problems) console.error(`build-app-map: ${p}`)
  if (mode === '--check') {
    if (problems.length) process.exit(1)
    console.log(`app map up to date: ${pages.length} pages, each with a note`)
  }
}
