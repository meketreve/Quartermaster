export interface CommandResult<T = unknown> {
  ok: boolean
  result?: T
  error?: string
}

export interface IndustryResponse {
  available: boolean
  reason: string | null
  commands: Record<string, CommandResult>
}

export interface IndustryJob {
  recipe?: string
  name?: string
  state?: string
  seconds_left?: number
  progress?: number
  runs?: number
  runs_done?: number
}

export interface IndustryModule {
  module_id?: string | number
  name?: string
  type?: string
  job?: IndustryJob | null
  state?: string
  online?: boolean
}

export interface CargoItem {
  name?: string
  type?: string
  quantity?: number
  amount?: number
  count?: number
}

export interface RecipeLine {
  name?: string
  type_id?: number
  per_run?: number
  unit?: string
  you_have?: number
  runs_covered?: number
}

export interface Recipe {
  inputs_per_run?: RecipeLine[]
  outputs_per_run?: RecipeLine[]
  recipe_id?: number
  name?: string
  kind?: string
  run_seconds?: number
  max_runs?: number
  runs_covered?: number
  inputs?: RecipeLine[]
  outputs?: RecipeLine[]
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function text(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value : undefined
}

function num(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

export function modulesOf(result?: CommandResult): IndustryModule[] {
  const row = asRecord(result?.result)
  const list = asArray(row?.modules ?? row?.industry ?? row?.items ?? result?.result)
  return list.map(item => {
    const m = asRecord(item)
    if (!m) return {}
    const job = asRecord(m.job ?? m.current_job ?? m.active_job)
    const moduleId = text(m.module_id) ?? text(m.id) ?? (typeof m.module_id === 'number' ? m.module_id : undefined)
    return {
      module_id: moduleId,
      name: text(m.name) ?? text(m.module_name) ?? text(m.type_name) ?? text(m.type),
      type: text(m.type) ?? text(m.module_type),
      state: text(m.state) ?? text(m.status),
      online: typeof m.online === 'boolean' ? m.online : undefined,
      job: job ? {
        recipe: text(job.recipe) ?? text(job.recipe_name) ?? text(job.name),
        name: text(job.name) ?? text(job.recipe),
        state: text(job.state) ?? text(job.status),
        seconds_left: num(job.seconds_left) ?? num(job.remaining_s) ?? num(job.time_left_s),
        progress: num(job.progress) ?? num(job.completion),
        runs: num(job.runs),
        runs_done: num(job.runs_done),
      } : null,
    }
  })
}

export function cargoSummary(result?: CommandResult): { count: number | null; items: CargoItem[]; note?: string } {
  if (!result) return { count: null, items: [] }
  if (!result.ok) return { count: null, items: [], note: result.error ?? 'Unavailable' }
  const row = asRecord(result.result)
  const list = asArray(row?.items ?? row?.cargo ?? row?.contents ?? result?.result)
  const items: CargoItem[] = list.map(item => {
    const c = asRecord(item)
    if (!c) return {}
    return {
      name: text(c.name) ?? text(c.type_name) ?? text(c.item) ?? text(c.type),
      type: text(c.type),
      quantity: num(c.quantity) ?? num(c.amount) ?? num(c.count) ?? num(c.units),
      amount: num(c.amount),
      count: num(c.count),
    }
  })
  const count = num(row?.count) ?? num(row?.total) ?? (list.length ? list.length : null)
  return { count, items }
}

function linesOf(value: unknown): RecipeLine[] {
  return asArray(value).map(item => {
    const l = asRecord(item)
    if (!l) return {}
    return {
      name: text(l.name) ?? text(l.type_name),
      type_id: num(l.type_id),
      per_run: num(l.per_run),
      unit: text(l.unit),
      you_have: num(l.you_have),
      runs_covered: num(l.runs_covered),
    }
  })
}

export function recipesOf(result?: CommandResult): Recipe[] {
  const row = asRecord(result?.result)
  const list = asArray(row?.recipes ?? row?.items ?? result?.result)
  return list.map(item => {
    const r = asRecord(item)
    if (!r) return {}
    return {
      recipe_id: num(r.recipe_id),
      name: text(r.name) ?? text(r.recipe_name),
      kind: text(r.kind),
      run_seconds: num(r.run_seconds),
      max_runs: num(r.max_runs),
      runs_covered: num(r.runs_covered),
      inputs: linesOf(r.inputs_per_run ?? r.inputs),
      outputs: linesOf(r.outputs_per_run ?? r.outputs),
    }
  })
}

export function lineText(line: RecipeLine): string {
  const qty = line.per_run != null ? `${line.per_run}${line.unit ? ' ' + line.unit : ''}` : '?'
  const have = line.you_have != null ? ` · have ${line.you_have}${line.unit ? ' ' + line.unit : ''}` : ''
  return `${line.name ?? 'input'} ${qty}${have}`
}
