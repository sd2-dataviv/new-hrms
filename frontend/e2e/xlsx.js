// A tiny .xlsx reader for the tests (Phase 8 A): an .xlsx is a ZIP of XML files.
// Reads the first sheet into rows of cell text, using node's zlib (no package).
import { readFileSync } from 'node:fs'
import { inflateRawSync } from 'node:zlib'

function entries(buf) {
  let eocd = buf.length - 22
  while (eocd >= 0 && buf.readUInt32LE(eocd) !== 0x06054b50) eocd--
  const count = buf.readUInt16LE(eocd + 10)
  let p = buf.readUInt32LE(eocd + 16)
  const out = {}
  for (let i = 0; i < count; i++) {
    const method = buf.readUInt16LE(p + 10)
    const size = buf.readUInt32LE(p + 20)
    const nameLen = buf.readUInt16LE(p + 28)
    const extraLen = buf.readUInt16LE(p + 30)
    const commentLen = buf.readUInt16LE(p + 32)
    const local = buf.readUInt32LE(p + 42)
    const name = buf.toString('utf8', p + 46, p + 46 + nameLen)
    const start = local + 30 + buf.readUInt16LE(local + 26) + buf.readUInt16LE(local + 28)
    const raw = buf.subarray(start, start + size)
    out[name] = method === 8 ? inflateRawSync(raw).toString('utf8') : raw.toString('utf8')
    p += 46 + nameLen + extraLen + commentLen
  }
  return out
}

const unxml = (s) => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&')

/** [[cell text, ...], ...] of the first sheet; row index = sheet row - 1. */
export function readXlsx(path) {
  const files = entries(readFileSync(path))
  const shared = [...(files['xl/sharedStrings.xml'] || '').matchAll(/<si>([\s\S]*?)<\/si>/g)]
    .map((m) => unxml([...m[1].matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)].map((t) => t[1]).join('')))
  const sheet = files['xl/worksheets/sheet1.xml'] || ''
  const rows = []
  for (const row of sheet.matchAll(/<row[^>]*r="(\d+)"[^>]*>([\s\S]*?)<\/row>/g)) {
    const cells = []
    for (const c of row[2].matchAll(/<c r="([A-Z]+)\d+"([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
      const col = [...c[1]].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1
      const type = (c[2].match(/t="(\w+)"/) || [])[1]
      const v = ((c[3] || '').match(/<v>([\s\S]*?)<\/v>/) || [])[1]
      const inline = ((c[3] || '').match(/<t[^>]*>([\s\S]*?)<\/t>/) || [])[1]
      cells[col] = type === 's' ? shared[Number(v)] : type === 'inlineStr' ? unxml(inline || '') : (v != null ? unxml(v) : '')
    }
    rows[Number(row[1]) - 1] = cells
  }
  return rows
}
