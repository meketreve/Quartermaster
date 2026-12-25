// The protocol reference gives no result schemas, so these read replies leniently
// and show whatever else came back as plain text.
export type Obj = Record<string, any>

export const obj = (v: unknown): Obj => (v && typeof v === 'object' && !Array.isArray(v) ? v as Obj : {})

export const pick = (o: unknown, ...keys: string[]): any => {
  for (const key of keys) {
    const value = obj(o)[key]
    if (value !== undefined && value !== null && value !== '') return value
  }
  return undefined
}

/** The list under one of `keys`; a bare array; else the only list in the reply. */
export function rows(v: unknown, ...keys: string[]): Obj[] {
  if (Array.isArray(v)) return v.map(obj)
  for (const key of keys) {
    const list = obj(v)[key]
    if (Array.isArray(list)) return list.map(obj)
  }
  const lists = Object.entries(obj(v)).filter(([k, x]) => k !== 'untrusted' && Array.isArray(x))
  return lists.length === 1 ? (lists[0][1] as unknown[]).map(obj) : []
}

const flat = (v: unknown): string =>
  Array.isArray(v) ? v.map(flat).join(', ')
  : v && typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k} ${flat(x)}`).join(', ')
  : String(v)

/** "key: value" text for every field not already shown. */
export const rest = (o: unknown, ...skip: string[]): string =>
  Object.entries(obj(o))
    .filter(([k, v]) => k !== 'untrusted' && !skip.includes(k) && v !== null && v !== '' && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k.replaceAll('_', ' ')}: ${flat(v)}`)
    .join(' · ')
