// Every message key in English is in each ready language, and no {placeholder} is lost (roadmap 29 A, 34 F).
import { readdirSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { LANGS } from '../src/i18n/langs.js'

const dir = new URL('../src/i18n/messages/', import.meta.url)
let bad = 0
for (const f of readdirSync(dir).filter((x) => x.endsWith('.js'))) {
  const m = (await import(pathToFileURL(new URL(f, dir).pathname.replace(/^\/([A-Za-z]:)/, '$1')).href)).default
  for (const lang of LANGS.map((l) => l.code).filter((c) => c !== 'en')) {
    for (const [k, v] of Object.entries(m.en)) {
      if (!(k in (m[lang] || {}))) { console.log(`${f} ${lang}: missing ${k}`); bad++; continue }
      const want = (String(v).match(/\{\w+\}/g) || []).sort().join()
      const got = (String(m[lang][k]).match(/\{\w+\}/g) || []).sort().join()
      // a *_one key may say "one" in words instead of {n}
      if (want !== got && !(k.endsWith('_one') && got === want.replace(/\{n\},?/, '').replace(/,$/, ''))) { console.log(`${f} ${lang}: ${k} placeholders ${got} (English ${want})`); bad++ }
    }
    for (const k of Object.keys(m[lang] || {})) if (!(k in m.en)) { console.log(`${f} ${lang}: extra ${k}`); bad++ }
  }
}
console.log(bad ? `${bad} problem(s)` : 'all message files complete')
process.exit(bad ? 1 : 0)
