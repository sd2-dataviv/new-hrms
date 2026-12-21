import { useSyncExternalStore } from 'react'

/* The space the Sidebar shows ('me' or 'manage'), for what sits outside it. null: this person has one space. */
let space = null
const heard = new Set()

export function setNavSpace(next) {
  if (next === space) return
  space = next
  heard.forEach((tell) => tell())
}

const listen = (tell) => {
  heard.add(tell)
  return () => heard.delete(tell)
}

export const useNavSpace = () => useSyncExternalStore(listen, () => space, () => null)
