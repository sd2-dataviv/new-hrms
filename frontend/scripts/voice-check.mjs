// Builds a page that speaks each Hindi text (Chrome TTS), listens back (Chrome ASR) and scores the match.
// Usage: node scripts/voice-check.mjs [out-dir] [lang]   then serve out-dir on localhost and open it in Chrome.
import { readdirSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const out = process.argv[2] || join(tmpdir(), 'hrms-voice-check')
const lang = process.argv[3] || 'hi'
const script = { hi: /[\u0900-\u097F]/, ar: /[\u0600-\u06FF]/ }[lang]
// most-seen screens first
const first = ['worker', 'punch', 'gate', 'common', 'nav', 'kiosk', 'payslip', 'errors', 'notify']

const dir = new URL('../src/i18n/messages/', import.meta.url)
const files = readdirSync(dir).filter((x) => x.endsWith('.js')).map((x) => x.slice(0, -3))
files.sort((a, b) => ((first.indexOf(a) + 1) || 99) - ((first.indexOf(b) + 1) || 99))
const texts = []
for (const f of files) {
  const m = (await import(pathToFileURL(new URL(f + '.js', dir).pathname.replace(/^\/([A-Za-z]:)/, '$1')).href)).default
  for (const [key, text] of Object.entries(m[lang] || {})) {
    const s = String(text)
    // no placeholders or Latin words: the recogniser cannot hear them back as written
    if (!script.test(s) || /[{}A-Za-z]/.test(s) || s.length < 3 || s.length > 90) continue
    texts.push({ file: f, key, text: s })
  }
}

const page = `<!doctype html><html lang="${lang}" dir="${lang === 'ar' ? 'rtl' : 'ltr'}"><head><meta charset="utf-8"><title>Voice check (${lang})</title>
<style>body{font:14px system-ui;margin:20px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:4px 6px;text-align:start}
.ok{background:#e7f7ec}.mid{background:#fff6d6}.bad{background:#fde2e2}#bar>*{margin-inline-end:8px}</style></head><body>
<h2>Voice check: ${lang} (${texts.length} texts)</h2>
<div id="bar">Count <input id="n" type="number" value="50" style="width:60px">
Voice source <select id="src"><option value="tts">Computer speaks</option><option value="me">I read aloud</option></select>
<button id="go">Start</button><button id="stop">Stop</button><button id="dl">Download results</button> <span id="st"></span></div>
<p id="voice"></p><table><thead><tr><th>#</th><th>Key</th><th>Text</th><th>Heard</th><th>Match</th><th></th></tr></thead><tbody id="rows"></tbody></table>
<script>
const LANG = ${JSON.stringify({ hi: 'hi-IN', ar: 'ar-SA' }[lang])}
const TEXTS = ${JSON.stringify(texts)}
const $ = (id) => document.getElementById(id)
let voice = null, stopped = false
window.__voice = { results: [], done: false, running: false }
const pickVoice = () => { voice = speechSynthesis.getVoices().find((v) => v.lang.replace('_', '-').startsWith(LANG.slice(0, 2))) || null
  $('voice').textContent = voice ? 'Voice: ' + voice.name : 'No ' + LANG + ' voice on this computer' }
speechSynthesis.onvoiceschanged = pickVoice; pickVoice()
const norm = (s) => s.normalize('NFC').replace(/\\u093C/g, '').replace(/\\u0901/g, '\\u0902').replace(/[\\u064B-\\u0652\\u0640]/g, '')
  .replace(/[^\\p{L}\\p{M}\\p{N}\\s]/gu, ' ').replace(/\\s+/g, ' ').trim().toLowerCase()
function lev(a, b) { const d = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) { let p = d[0]; d[0] = i
    for (let j = 1; j <= b.length; j++) { const t = d[j]; d[j] = Math.min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] === b[j - 1] ? 0 : 1)); p = t } }
  return d[b.length] }
const score = (a, b) => { a = norm(a); b = norm(b); return a || b ? Math.round(100 * (1 - lev(a, b) / Math.max(a.length, b.length))) : 0 }
const speak = (text) => new Promise((res) => { const u = new SpeechSynthesisUtterance(text); u.lang = LANG; if (voice) u.voice = voice
  u.onend = res; u.onerror = res; speechSynthesis.speak(u) })
function hear(text, src) { return new Promise((res) => {
  const R = window.SpeechRecognition || window.webkitSpeechRecognition; const r = new R()
  r.lang = LANG; r.interimResults = false; r.maxAlternatives = 3; r.continuous = src === 'tts'
  let heard = [], err = '', timer = null
  r.onresult = (e) => { for (const x of e.results) heard.push(...Array.from(x).map((a) => a.transcript)) }
  r.onerror = (e) => { err = e.error }
  r.onend = () => { clearTimeout(timer); res({ heard, err }) }
  r.onstart = async () => { if (src === 'tts') { await speak(text); timer = setTimeout(() => r.stop(), 1500) } else timer = setTimeout(() => r.stop(), 12000) }
  r.start() }) }
function row(i, t) { const tr = document.createElement('tr'); tr.id = 'r' + i
  tr.innerHTML = '<td>' + (i + 1) + '</td><td>' + t.file + ':' + t.key + '</td><td></td><td></td><td></td><td><button>Play</button></td>'
  tr.children[2].textContent = t.text; tr.querySelector('button').onclick = () => speak(t.text); $('rows').append(tr); return tr }
$('go').onclick = async () => { stopped = false; $('rows').innerHTML = ''; window.__voice = { results: [], done: false, running: true }
  const src = $('src').value, list = TEXTS.slice(0, +$('n').value || TEXTS.length)
  for (let i = 0; i < list.length && !stopped; i++) { const t = list[i], tr = row(i, t)
    tr.scrollIntoView({ block: 'nearest' }); $('st').textContent = (i + 1) + ' / ' + list.length + (src === 'me' ? ': read row ' + (i + 1) + ' aloud' : '')
    const { heard, err } = await hear(t.text, src)
    const best = heard.reduce((b, h) => (score(t.text, h) > score(t.text, b) ? h : b), heard.join(' '))
    const s = best ? score(t.text, best) : 0
    tr.children[3].textContent = best || '(' + (err || 'nothing heard') + ')'; tr.children[4].textContent = s + '%'
    tr.className = s >= 85 ? 'ok' : s >= 60 ? 'mid' : 'bad'
    window.__voice.results.push({ ...t, heard: best, err, score: s })
    if (err === 'not-allowed') { $('st').textContent = 'Microphone not allowed'; break } }
  window.__voice.done = true; window.__voice.running = false
  const r = window.__voice.results, avg = r.length ? Math.round(r.reduce((a, x) => a + x.score, 0) / r.length) : 0
  $('st').textContent = 'Done: ' + r.length + ' texts, average ' + avg + '%, below 60%: ' + r.filter((x) => x.score < 60).length }
$('stop').onclick = () => { stopped = true; speechSynthesis.cancel() }
$('dl').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(window.__voice.results, null, 1)], { type: 'application/json' }))
  a.download = 'voice-check-${lang}.json'; a.click() }
</script></body></html>`

mkdirSync(out, { recursive: true })
writeFileSync(join(out, 'index.html'), page)
console.log(`${texts.length} ${lang} texts -> ${join(out, 'index.html')}`)
