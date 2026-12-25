// Notes what is around the ship in the resource log, at most twice a minute.
const EVERY_MS = 30_000
let lastAt = 0
let busy = false

export interface Around { read: boolean; system: string | null; contacts: { type_id?: number; type_name?: string; group?: string; distance_m?: number }[] }

export async function readAround(): Promise<Around> {
  const reply = await fetch('/api/around', { signal: AbortSignal.timeout(15000) })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}

export async function record(): Promise<void> {
  if (busy || Date.now() - lastAt < EVERY_MS) return
  busy = true
  try {
    const { read, system, contacts } = await readAround()
    if (!read || !system || !contacts.length) return
    const rows = contacts.map(c => ({ ...c, system, location: system, source: 'overview-auto' }))
    const saved = await fetch('/api/location-log/auto', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'location-log' },
      body: JSON.stringify({ rows }),
      signal: AbortSignal.timeout(8000),
    })
    if (saved.ok) lastAt = Date.now()
  } catch { /* the next turn tries again */ } finally {
    busy = false
  }
}
