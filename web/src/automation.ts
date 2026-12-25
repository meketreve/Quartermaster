export type Switch = 'refine' | 'stock' | 'queue' | 'mine' | 'collect' | 'alarm' | 'stop_on_alarm' | 'cycle' | 'care' | 'refuel' | 'repair'

export type Limited = 'refine' | 'stock' | 'queue' | 'mine' | 'collect'

export interface Threat {
  name: string
  why: 'near' | 'attacking_me' | 'targeted_by'
  distance_m: number | null
}

export interface Job {
  id: number
  item: string
  quantity: number
  ordered: number
  paused: boolean
  done: boolean
  status: string
}

export interface Automation {
  enabled: Record<Switch, boolean>
  refine_filter: string
  mine_filter: string
  mine_material: string
  hull_min: number
  hull: number | null
  held: string
  jobs: Job[]
  alarm_radius_m: number
  alarm_lines: boolean
  overlay_opacity: number
  cycle_minutes: number
  care_keep: number
  refuel_min: number
  refuel_filter: string
  repair_min: number
  fuel: number | null
  phase: 'off' | 'mining' | 'shielded'
  rules: { item: string; keep: number }[]
  cargo_limit: Record<Limited, number>
  cargo_fill: number | null
  messages: Partial<Record<string, string>>
  stock_status: Partial<Record<string, string>>
  alarm: { state: 'off' | 'clear' | 'alert' | 'unknown'; threats: Threat[] }
  mining: boolean
}

export async function readAutomation(): Promise<Automation> {
  const reply = await fetch('/api/automation', { signal: AbortSignal.timeout(8000) })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}

export async function setAutomation(change: Record<string, unknown>): Promise<Automation> {
  const reply = await fetch('/api/automation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'automation' },
    body: JSON.stringify(change),
    signal: AbortSignal.timeout(20000),
  })
  if (!reply.ok) throw Error(`HTTP ${reply.status}`)
  return reply.json()
}
