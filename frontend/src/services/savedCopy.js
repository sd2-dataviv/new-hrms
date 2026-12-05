/* Roadmap 34 E1: the last payslip and the leave balance kept on this device, so they can be
 * read offline ("Saved copy from <date>"). One person's copies only; cleared at sign-out. */
const KEY = 'hrms-saved-copies'

const readAll = () => {
  try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {} } catch { return {} }
}

function save(name, owner, data) {
  try {
    const all = Object.fromEntries(Object.entries(readAll()).filter(([, v]) => v?.owner === owner))
    all[name] = { owner, at: new Date().toISOString(), data }
    localStorage.setItem(KEY, JSON.stringify(all))
  } catch { /* storage full or private mode */ }
}

// { data, savedAt }: savedAt is set when the network failed and the saved copy is shown
export async function withSavedCopy(name, owner, load, keep = (d) => d) {
  try {
    const data = await load()
    if (owner) save(name, owner, keep(data))
    return { data, savedAt: null }
  } catch (e) {
    const s = readAll()[name]
    if (!e?.response && e?.code !== 'ERR_CANCELED' && owner && s?.owner === owner) return { data: s.data, savedAt: s.at }
    throw e
  }
}

export function clearSavedCopies() {
  try { localStorage.removeItem(KEY) } catch { /* ignore */ }
}
