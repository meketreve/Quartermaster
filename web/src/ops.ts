// Buttons only: the host accepts a fixed list of commands (src/quartermaster/ops.py).
export interface Reply<T = unknown> { ok: boolean; error?: string; result?: T }

export async function read<T = unknown>(command: string, args: Record<string, unknown> = {}): Promise<Reply<T>> {
  const query = new URLSearchParams({ command, args: JSON.stringify(args) })
  const response = await fetch(`/api/ops/read?${query}`, { signal: AbortSignal.timeout(20000) })
  if (!response.ok) return { ok: false, error: `HTTP ${response.status}` }
  const body = await response.json()
  return body.commands?.[command] ?? { ok: false, error: body.reason ?? 'unavailable' }
}

export async function act<T = unknown>(command: string, args: Record<string, unknown> = {}): Promise<Reply<T>> {
  const response = await fetch('/api/ops/action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'ops' },
    body: JSON.stringify({ command, arguments: args }),
    signal: AbortSignal.timeout(30000),
  })
  if (!response.ok) return { ok: false, error: `HTTP ${response.status}` }
  const body = await response.json()
  // The game can refuse inside an accepted call.
  const inner = body.result as { ok?: boolean; error?: string; result?: T } | undefined
  if (!body.ok || inner?.ok === false) return { ok: false, error: inner?.error ?? body.error ?? 'failed' }
  return { ok: true, result: inner?.result ?? (body.result as T) }
}
