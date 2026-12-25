// Schemas: what the game tracks, what it takes and what is on board.
export interface Need {
  name: string
  unit: string
  need: number
  have: number
  short: number
  state: 'have' | 'make' | 'missing'
}

export interface Step {
  name: string
  facility: string | null
  runs: number
  makes: number
  seconds: number
}

export interface Schema {
  recipe_id: number
  state: 'now' | 'chain' | 'missing' | 'unknown'
  name?: string
  facility?: string | null
  quantity?: number
  on_board?: number
  inputs?: Need[]
  steps?: Step[]
  seconds?: number | null
  missing?: { name: string; unit: string; short: number; seen?: string }[]
}

export interface Tracked {
  available: boolean
  reason: string | null
  saved_at: string | null
  blueprints: number
  reading?: boolean
  error?: string | null
  makes: string[]
  schemas: Schema[]
}

async function json<T>(url: string): Promise<T> {
  const reply = await fetch(url, { signal: AbortSignal.timeout(20000) })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}

export function readTracked(amounts: Record<number, number>, fresh = false) {
  const list = Object.entries(amounts).map(([id, amount]) => `${id}:${amount}`).join(',')
  return json<Tracked>(`/api/tracked?amounts=${list}${fresh ? '&fresh=1' : ''}`)
}

export function readPlan(item: string, amount: number) {
  return json<{ available: boolean; reading?: boolean; schema: Schema | null }>(
    `/api/craft/plan?${new URLSearchParams({ item, amount: String(amount) })}`)
}

/** 627000 kg reads as 627 t. */
export function amount(value: number, unit = '', locale = 'pt'): string {
  const tonnes = unit === 'kg' && value >= 10_000
  const shown = tonnes ? value / 1000 : value
  const text = shown.toLocaleString(locale === 'en' ? 'en' : 'pt-BR', { maximumFractionDigits: shown < 100 && unit === 'kg' ? 1 : 0 })
  return unit === 'kg' ? `${text} ${tonnes ? 't' : 'kg'}` : text
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.ceil(seconds)} s`
  const minutes = Math.round(seconds / 60)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

export function whole(value: number): number {
  return Number.isFinite(value) ? Math.min(1_000_000, Math.max(1, Math.round(value))) : 1
}

/** Tracked Schemas to queue together: not queued yet, what is ready to make first. */
export function toQueue(
  schemas: Schema[], jobs: { item: string; done: boolean }[], amounts: Record<number, number>,
): { item: string; quantity: number }[] {
  const waiting = jobs.filter(job => !job.done)
  const queued = new Set(waiting.map(job => job.item.toLowerCase()))
  const order = ['now', 'chain', 'missing']
  return schemas
    .filter(s => s.name && order.includes(s.state) && !queued.has(s.name.toLowerCase()))
    .sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
    .slice(0, Math.max(0, MAX_QUEUE - waiting.length))
    .map(s => ({ item: s.name!, quantity: amounts[s.recipe_id] ?? 1 }))
}

const MAX_QUEUE = 20
