export const RESOURCES = ['Metallic', 'Volatile', 'Sulfide', 'Silicate', 'Carbonaceous'] as const
export type Resource = (typeof RESOURCES)[number]

export interface Details {
  potential: number | null
  potential_label: string | null
  composition: Partial<Record<string, number>>
  infestation: number | null
  infestation_label: string | null
  facts: { caption: string; text: string }[]
}

export interface System {
  id: number
  name: string
  region?: string
  distance_ly: number
  stargate_jumps: number | null
  via?: string[]
  visited: boolean
  details: Details | null
}

export interface Atlas {
  reading: boolean
  error: string | null
  here: { id: number; name: string } | null
  known: number | null
  read_at: number | null
  systems: System[]
}

export type Order = 'distance' | 'jumps' | 'potential' | Resource

export interface Note { name: string; note: string; favorite: boolean }
export type Notes = Partial<Record<string, Note>>

/** Unknown values always sort last; ties fall back to distance. */
export function ordered(
  systems: System[], order: Order, query: string, notes: Notes = {}, favoritesOnly = false,
): System[] {
  const wanted = query.trim().toLowerCase()
  const value = (system: System): number | null => {
    if (order === 'distance') return -system.distance_ly
    if (order === 'jumps') return system.stargate_jumps === null ? null : -system.stargate_jumps
    if (order === 'potential') return system.details?.potential ?? null
    return system.details?.composition[order] ?? null
  }
  return systems
    .filter(s => !favoritesOnly || notes[s.id]?.favorite)
    .filter(s => `${s.name} ${s.region ?? ''} ${notes[s.id]?.note ?? ''}`.toLowerCase().includes(wanted))
    .sort((a, b) =>
      (value(b) ?? -Infinity) - (value(a) ?? -Infinity) || a.distance_ly - b.distance_ly)
}

type Loose = Record<string, unknown>

/** The game's reply shapes are not pinned down, so take the named list or the first one. */
export function listOf(result: unknown, key: string): Loose[] {
  if (Array.isArray(result)) return result as Loose[]
  const row = (result ?? {}) as Loose
  const found = Array.isArray(row[key]) ? row[key] : Object.values(row).find(Array.isArray)
  return (found ?? []) as Loose[]
}

export interface Route { on: boolean | null; waypoints: string[]; jumps: number | null }

export function readRoute(result: unknown): Route {
  const row = (result ?? {}) as Loose
  const on = [row.enabled, row.on, row.autopilot_on, row.autopilot, row.active].find(v => typeof v === 'boolean')
  const left = [row.jumps_left, row.jumps_remaining, row.remaining_jumps, row.jumps]
    .find(v => typeof v === 'number' || Array.isArray(v))
  const name = (point: unknown) => {
    const p = (typeof point === 'object' && point ? point : { id: point }) as Loose
    return String(p.name ?? p.solar_system_name ?? p.solar_system_id ?? p.id)
  }
  return {
    on: (on as boolean | undefined) ?? null,
    waypoints: Array.isArray(row.waypoints) ? row.waypoints.map(name) : [],
    jumps: Array.isArray(left) ? left.length : (left as number | undefined) ?? null,
  }
}

async function json<T>(url: string, app: string, body?: unknown): Promise<T> {
  const reply = await fetch(url, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json', 'X-Quartermaster': app },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(30000),
  })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}

export interface NotesReply { notes: Notes; broken: boolean }
export const readNotes = () => json<NotesReply>('/api/notes', 'notes')
export const saveNote = (change: { id: number; name?: string; note?: string; favorite?: boolean }) =>
  json<NotesReply>('/api/notes', 'notes', change)

export async function readAtlas(refresh = false): Promise<Atlas> {
  const reply = await fetch('/api/atlas', {
    method: refresh ? 'POST' : 'GET',
    headers: refresh ? { 'X-Quartermaster': 'atlas' } : {},
    signal: AbortSignal.timeout(8000),
  })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}
