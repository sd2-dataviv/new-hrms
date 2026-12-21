// WCAG 2.1 contrast of the app's colour pairs from :root in src/index.css (exit 1 on a miss), then light-text warnings
import { readFileSync, readdirSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const cssName = process.argv[2] || 'src/index.css'          // another file: try a palette before it lands
const css = readFileSync(process.argv[2] || join(ROOT, cssName), 'utf8')

// --name: r g b;  in the plain :root blocks (the first value of a name wins)
const tokens = {}
for (const [, body] of css.matchAll(/:root\s*\{([^}]*)\}/g)) {
  for (const [, name, r, g, b] of body.matchAll(/--([\w-]+)\s*:\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})\s*;/g)) {
    tokens[name] ??= [r, g, b].map(Number)
  }
}
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
const FIXED = { white: [255, 255, 255], 'red-600': hex('#dc2626') }   // Tailwind's own red-600 (badges)
const missing = new Set()
const colour = (name) => FIXED[name] || tokens[name] || (missing.add(name), [0, 0, 0])

const lin = (c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05) }
const over = (fg, bg, a) => fg.map((c, i) => Math.round(c * a + bg[i] * (1 - a)))

const TEXT = 4.5    // normal text
const LARGE = 3     // large text (18.66px bold / 24px), icons and borders that carry meaning
const SURFACES = ['white', 'slate-50', 'slate-100']
// [text or mark, background, minimum, where it is used]
const REQUIRED = [
  ...['400', '500', '600', '700', '800', '900'].flatMap((s) => SURFACES.map((bg) => [`slate-${s}`, bg, TEXT, 'text'])),
  ['slate-700', 'white', TEXT, 'menu items'],
  ['slate-500', 'white', TEXT, 'menu group headers and counts'],
  ['slate-500', 'white', LARGE, 'menu icons'],
  ['slate-500', 'slate-50', TEXT, 'table head (12px)'],
  ['brand-700', 'slate-100', TEXT, 'space switch track'],
  ['brand-600', 'white', TEXT, 'links, brand text'],
  ['brand-600', 'slate-50', TEXT, 'links on the page background'],
  ['brand-600', 'brand-50', TEXT, 'brand text on a tint'],
  ['brand-700', 'white', TEXT, 'space switch pick'],
  ['brand-700', 'brand-50', TEXT, 'active menu item'],
  ['white', 'brand-600', TEXT, 'primary button'],
  ['white', 'brand-700', TEXT, 'primary button (hover)'],
  ['white', 'red-600', TEXT, 'inbox badge'],
  ['slate-100', 'ink-900', TEXT, 'code blocks'],
]
// Input borders (WCAG 1.4.11, 3:1): today's borders are light too, so a miss is reported, not failed.
const INFO = [['slate-300', 'white', LARGE, 'input border']]

// one row per pair, with every use of it
const rows = new Map()
for (const [fg, bg, min, use] of REQUIRED) {
  const k = `${fg}|${bg}|${min}`
  if (rows.has(k)) rows.get(k).use.push(use)
  else rows.set(k, { fg, bg, min, use: [use] })
}
const check = (r) => ({ ...r, ratio: ratio(colour(r.fg), colour(r.bg)) })
const required = [...rows.values()].map(check)
const info = INFO.map(([fg, bg, min, use]) => check({ fg, bg, min, use: [use] }))

if (missing.size) {
  console.error(`${cssName} :root has no value for: ${[...missing].map((n) => `--${n}`).join(', ')}`)
  console.error('Expected channel triples such as "--slate-500: 86 86 97;" (step F tokens). Nothing was checked.')
  process.exit(1)
}

const line = (r, mark) => `  ${r.ratio.toFixed(2).padStart(5)}  ${String(r.min).padEnd(4)} ${mark.padEnd(5)} ${`${r.fg} on ${r.bg}`.padEnd(24)} ${r.use.join(', ')}`
console.log(`Contrast (WCAG 2.1), tokens from ${cssName}`)
console.log('  ratio  need result pair                     used for')
const failed = required.filter((r) => r.ratio < r.min)
for (const r of required) console.log(line(r, r.ratio < r.min ? 'FAIL' : 'ok'))
console.log('Information only:')
for (const r of info) console.log(line(r, r.ratio < r.min ? 'low' : 'ok'))

// ---- className scan: slate / brand text too light for the background of its line or the elements around it ----
const SCALE = /^(slate|brand|ink)$/
const tokenColour = (name, shade) => tokens[`${name}-${shade}`]
const UTIL = /(?<![\w:/[-])(text|bg)-([a-z]+|\[[^\]]+\])(?:-(\d{2,3}))?(?:\/(\d{1,3}|\[[^\]]*\]))?(?![\w-])/g
const utils = (src) => [...src.matchAll(UTIL)].map(([, kind, name, shade, a]) =>
  ({ kind, name, shade, alpha: a == null ? null : /^\d+$/.test(a) ? Number(a) : 0 }))
const isColour = (u) => u.kind === 'bg' && (u.shade || ['white', 'black'].includes(u.name) || u.name.startsWith('['))
// a solid light background gives its colour; dark, see-through or unknown ones give null
function background(bgs) {
  let bg = FIXED.white
  for (const { name, shade, alpha } of bgs) {
    if (name.startsWith('[') || name === 'black') return null
    if (name === 'white') { if (alpha != null && alpha < 70) return null; continue }
    if (alpha != null) return null
    const c = SCALE.test(name) ? tokenColour(name, shade) : null
    if (c) { if (lum(c) < 0.2) return null; bg = c; continue }
    if (Number(shade) >= 500) return null                      // another dark colour
  }
  return bg
}
const indent = (s) => s.match(/^\s*/)[0].length
// the opening tags of the elements around line i (JSX is indented: an outer element starts further left)
function* outer(lines, i) {
  let min = indent(lines[i])
  for (let j = i - 1; j >= 0 && min > 0; j--) {
    if (!lines[j].trim() || /^\s*\/?>\s*$/.test(lines[j]) || indent(lines[j]) >= min) continue   // a lone > ends a tag
    min = indent(lines[j])
    if (!/^\s*<[A-Za-z]/.test(lines[j])) continue
    let tag = lines[j]
    for (let k = j + 1; k < i && !/>\s*$/.test(tag); k++) tag += ` ${lines[k]}`   // attributes on the next lines
    yield tag
  }
}
// the background behind line i: its own, else the nearest outer element's, else white
function behind(lines, i) {
  for (const src of [lines[i], ...outer(lines, i)]) {
    if (/\b(bg-gradient|from)-/.test(src)) return null
    const bgs = utils(src).filter(isColour)
    if (bgs.length) return background(bgs)
  }
  return FIXED.white
}
function* files(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name)
    if (e.isDirectory()) yield* files(p)
    else if (e.name.endsWith('.jsx')) yield p
  }
}
const warnings = []
for (const file of files(join(ROOT, 'src'))) {
  const lines = readFileSync(file, 'utf8').split('\n')
  lines.forEach((src, i) => {
    if (!/text-(slate|brand)-/.test(src)) return
    const texts = utils(src).filter((u) => u.kind === 'text' && /^(slate|brand)$/.test(u.name) && u.shade && tokenColour(u.name, u.shade))
    if (!texts.length) return
    const bg = behind(lines, i)
    if (!bg) return
    const need = /\bsize=\{/.test(src) ? LARGE : TEXT          // lucide icons: 3:1 is enough
    for (const u of texts) {
      const c = tokenColour(u.name, u.shade)
      const r = ratio(u.alpha == null ? c : over(c, bg, u.alpha / 100), bg)
      if (r < need) warnings.push(`${relative(ROOT, file).replace(/\\/g, '/')}:${i + 1}  text-${u.name}-${u.shade}${u.alpha == null ? '' : `/${u.alpha}`} ${r.toFixed(2)}:1 (needs ${need}${need === LARGE ? ', icon' : ''}${/aria-hidden="true"/.test(src) ? ', decorative' : ''})`)
    }
  })
}
console.log(warnings.length
  ? `Warnings: ${warnings.length} className line(s) with text too light for its background (not failures):`
  : 'Warnings: none in src/**/*.jsx')
for (const w of warnings) console.log(`  ${w}`)

console.log(failed.length ? `${failed.length} required pair(s) below the minimum` : 'all required pairs pass')
process.exit(failed.length ? 1 : 0)
