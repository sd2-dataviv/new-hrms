import { useEffect, useState } from 'react'
import api from './api'

// A signed-in file for <img>: null while loading, '' when it could not be had; freed when no longer shown
export default function useBlobUrl(path, enabled = true) {
  const [url, setUrl] = useState(null)
  useEffect(() => {
    if (!enabled || !path) return undefined
    let made = null
    let live = true
    setUrl(null)
    api.get(path, { responseType: 'blob' })
      .then((r) => { if (!live) return; made = URL.createObjectURL(r.data); setUrl(made) })
      .catch(() => { if (live) setUrl('') })
    return () => { live = false; if (made) URL.revokeObjectURL(made) }
  }, [path, enabled])
  return url
}
