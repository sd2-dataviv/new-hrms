import { useEffect, useState } from 'react'
import api from './api'

/* Profile photos: fetched with the session (an <img> can't send it) and kept for the page's life.
 * The key has the photo's version, so a new photo is a new key. */
const cache = new Map()

export function photoUrl(id, v) {
  const key = `${id}:${v}`
  if (!cache.has(key)) {
    cache.set(key, api.get(`/api/profile/photo/${id}`, { params: { v }, responseType: 'blob' })
      .then((r) => URL.createObjectURL(r.data)).catch(() => null))
  }
  return cache.get(key)
}

// the photo just saved: no need to fetch it back
export function seedPhoto(id, v, blob) {
  cache.set(`${id}:${v}`, Promise.resolve(URL.createObjectURL(blob)))
}

export function usePhoto(id, v) {
  const [url, setUrl] = useState(null)
  useEffect(() => {
    if (!id || !v) { setUrl(null); return undefined }
    let live = true
    photoUrl(id, v).then((u) => { if (live) setUrl(u) })
    return () => { live = false }
  }, [id, v])
  return url
}
