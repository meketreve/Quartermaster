<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'

  type Row = Record<string, any>
  type Id = string | number
  let tr = $derived((pt: string, en: string) => $lang === 'en' ? en : pt)

  let targets = $state.raw<Row>({})
  let nearby = $state.raw<Row[]>([])
  let weapons = $state.raw<Row[]>([])
  let reports = $state.raw<Row[]>([])
  let kind = $state<'kills' | 'losses'>('kills')
  let showReports = $state(false)
  // Balls seen once keep their name even after leaving the nearby list.
  let names = $state.raw<Record<string, string>>({})
  let message = $state('')
  let problem = $state('')
  let busy = $state(false)
  let alive = true
  let loading = false
  let timer: ReturnType<typeof setTimeout> | undefined

  const list = (value: unknown): Row[] => Array.isArray(value) ? value as Row[] : []
  const ids = (value: unknown): Id[] => (Array.isArray(value) ? value : [])
    .map((v: any) => typeof v === 'object' && v ? v.ball_id : v).filter(v => v != null)
  const num = (value: unknown) => typeof value === 'number' ? value.toLocaleString($lang === 'en' ? 'en-US' : 'pt-BR', { maximumFractionDigits: 0 }) : '?'
  const why = (error: unknown) => typeof error === 'string' ? error : JSON.stringify(error)
  const nameOf = (id: Id) => names[String(id)] ?? `#${id}`
  const has = (set: Id[], id: Id) => set.some(v => String(v) === String(id))

  let locked = $derived(ids(targets.locked))
  let locking = $derived(ids(targets.locking))
  let active = $derived(targets.active ?? targets.active_target ?? null)
  let lockedMe = $derived(ids(targets.locked_me ?? targets.locked_by ?? targets.targeted_by))
  let attacking = $derived(ids(targets.attacking))

  function health(id: Id): string {
    const all = targets.health
    const h = Array.isArray(all) ? all.find((x: Row) => String(x.ball_id) === String(id)) : all?.[String(id)]
    if (!h) return ''
    const layer = (label: string, v: unknown) => typeof v === 'number' ? `${label} ${Math.round(v * 100)}%` : ''
    return [layer(tr('esc', 'shd'), h.shield), layer(tr('blind', 'arm'), h.armor), layer(tr('casco', 'hull'), h.hull)].filter(Boolean).join(' · ')
  }

  async function query(command: string, args: Row = {}): Promise<Row | null> {
    try {
      const reply = await read<Row>(command, args)
      if (reply.ok) return reply.result ?? {}
      problem = `${command}: ${why(reply.error)}`
    } catch (error) { problem = `${command}: ${String(error)}` }
    return null
  }

  async function load() {
    if (loading) return
    loading = true
    clearTimeout(timer)
    problem = ''
    try {
      const t = await query('list_targets'); if (!alive) return; if (t) targets = t
      // Ships and NPC entities only; rocks and scenery are not listed here.
      const n = await query('list_nearby', { distance: 100000, category_ids: [6, 11] }); if (!alive) return
      if (n) {
        nearby = list(n.objects)
        names = { ...names, ...Object.fromEntries(nearby.map(o => [String(o.ball_id), `${o.type_name ?? '?'}${o.name ? ` · ${o.name}` : ''}`])) }
      }
      const a = await query('list_abilities'); if (!alive) return
      if (a) weapons = list(a.modules).filter(m => list(m.abilities).some(x => (x.commands ?? []).includes('fire_weapon')))
      if (showReports) {
        const r = await query('list_kill_reports', { kind }); if (!alive) return
        if (r) reports = list(r.reports ?? r.kills ?? r.losses)
      }
    } finally {
      loading = false
      if (alive) timer = setTimeout(load, 5000)
    }
  }

  async function run(command: string, args: Row) {
    message = tr('Enviando…', 'Sending…')
    try {
      const reply = await act(command, args)
      message = reply.ok ? `${command}: ok` : `${command}: ${why(reply.error)}`
    } catch (error) { message = `${command}: ${String(error)}` }
  }

  async function send(command: string, args: Row, question?: string) {
    if (busy || (question && !confirm(question))) return
    busy = true
    await run(command, args)
    busy = false
    void load()
  }

  // Fire or re-aim along the current direction of the active target.
  async function shoot(command: 'fire_weapon' | 'aim_weapon', weapon: Row) {
    if (busy || active == null) return
    const target = active as Id
    const question = command === 'fire_weapon'
      ? `${tr('DISPARAR', 'FIRE')} ${weapon.name} ${tr('em', 'at')} ${nameOf(target)}?`
      : `${tr('Mover a mira de', 'Move the aim of')} ${weapon.name} ${tr('para', 'to')} ${nameOf(target)}?`
    if (!confirm(question)) return
    busy = true
    // Read after the confirmation so the direction is current.
    const found = await query('get_direction', { ball_id: target })
    const d = found?.direction ?? found?.world
    const [x, y, z] = Array.isArray(d) ? d : [d?.x, d?.y, d?.z]
    if ([x, y, z].every(v => typeof v === 'number')) await run(command, { module_id: weapon.module_id, x, y, z })
    else message = tr('Sem direção para o alvo; nada foi enviado.', 'No direction to the target; nothing was sent.')
    busy = false
    void load()
  }

  onMount(() => {
    void load()
    return () => { alive = false; clearTimeout(timer) }
  })
</script>

<p class="status" aria-live="polite">{message}</p>
{#if problem}<p class="warn">{problem}</p>{/if}
{#if attacking.length}<p class="warn">{tr('Atacando você', 'Attacking you')}: {attacking.map(nameOf).join(', ')}</p>{/if}
{#if lockedMe.length}<p class="warn">{tr('Travaram em você', 'Locked on you')}: {lockedMe.map(nameOf).join(', ')}</p>{/if}

<h3>{tr('Alvos', 'Targets')}</h3>
{#each locked as id (id)}
  <div class="item">
    <span><b>{nameOf(id)}</b>{#if String(active) === String(id)} <small class="on">{tr('ativo', 'active')}</small>{/if}<br><small class="muted">{health(id)}</small></span>
    <div class="buttons">
      <button disabled={busy || String(active) === String(id)} onclick={() => send('select_target', { ball_id: id })}>{tr('Selecionar', 'Select')}</button>
      <button disabled={busy} onclick={() => send('unlock_target', { ball_id: id })}>{tr('Destravar', 'Unlock')}</button>
    </div>
  </div>
{:else}
  <p class="muted">{tr('Nada travado.', 'Nothing locked.')}</p>
{/each}
{#each locking as id (id)}
  <div class="item">
    <span>{nameOf(id)} <small class="muted">{tr('travando…', 'locking…')}</small></span>
    <div class="buttons"><button disabled={busy} onclick={() => send('cancel_lock', { ball_id: id })}>{tr('Cancelar', 'Cancel')}</button></div>
  </div>
{/each}

<h3>{tr('Armas', 'Weapons')}</h3>
{#each weapons as weapon (weapon.module_id)}
  <div class="item">
    <span><b>{weapon.name}</b> <small class="muted">{weapon.online ? 'online' : 'offline'}{weapon.cooldown ? ' · cooldown' : ''}</small></span>
    <div class="buttons">
      <button disabled={busy || active == null || !weapon.online || weapon.cooldown} onclick={() => shoot('fire_weapon', weapon)}>{tr('Disparar', 'Fire')}</button>
      <button disabled={busy || active == null || !weapon.online} onclick={() => shoot('aim_weapon', weapon)}>{tr('Mirar', 'Aim')}</button>
      <button disabled={busy} onclick={() => send('stop_weapon', { module_id: weapon.module_id })}>{tr('Parar', 'Stop')}</button>
    </div>
  </div>
{:else}
  <p class="muted">{tr('Nenhuma arma.', 'No weapons.')}</p>
{/each}
{#if weapons.length && active == null}<small class="muted">{tr('Trave um alvo para disparar ou mirar.', 'Lock a target to fire or aim.')}</small>{/if}

<h3>{tr('Por perto', 'Nearby')}</h3>
{#each nearby.filter(o => !has(locked, o.ball_id) && !has(locking, o.ball_id)).slice(0, 30) as o (o.ball_id)}
  <div class="item line">
    <span>{nameOf(o.ball_id)}<br><small class="muted">{o.group_name} · {num(o.distance)} m</small></span>
    <button disabled={busy} onclick={() => send('lock_target', { ball_id: o.ball_id })}>{tr('Travar', 'Lock')}</button>
  </div>
{:else}
  <p class="muted">{tr('Nenhuma nave ou entidade.', 'No ships or entities.')}</p>
{/each}

<button aria-expanded={showReports} onclick={() => { showReports = !showReports; if (showReports) void load() }}>{tr('Relatórios de abate', 'Kill reports')}</button>
{#if showReports}
  <div class="buttons">
    {#each ['kills', 'losses'] as const as option}
      <button aria-pressed={kind === option} onclick={() => { kind = option; reports = []; void load() }}>{option === 'kills' ? tr('Abates', 'Kills') : tr('Perdas', 'Losses')}</button>
    {/each}
  </div>
  {#each reports as report, i (i)}
    {@const victim = report.victim}
    <details>
      <summary>
        {report.kill_time ? new Date(report.kill_time * 1000).toLocaleString($lang === 'en' ? 'en-US' : 'pt-BR') : ''}
        · {typeof victim === 'string' ? victim : victim?.name ?? victim?.character_name ?? report.victim_name ?? '?'}
        · {report.victim_ship ?? victim?.ship_name ?? victim?.ship ?? ''}
      </summary>
      <small>{tr('Dano', 'Damage')}: {num(report.damage_taken)}</small>
      {#each list(report.attackers) as x, j (j)}
        <small>{x.character_name ?? x.character ?? x.name ?? '?'} · {x.ship_name ?? x.ship ?? ''} · {x.weapon_name ?? x.weapon ?? ''} · {num(x.damage ?? x.damage_done)}{x.final_blow ? tr(' · golpe final', ' · final blow') : ''}</small>
      {/each}
      {#each list(report.items) as item, j (j)}
        <small>{item.type_name ?? item.name ?? item.type_id}: {tr('caiu', 'dropped')} {num(item.dropped)}, {tr('destruído', 'destroyed')} {num(item.destroyed)}</small>
      {/each}
    </details>
  {:else}
    <p class="muted">{tr('Nenhum relatório.', 'No reports.')}</p>
  {/each}
{/if}

<style>
  h3 { margin:6px 0 0; font-size:12px; text-transform:uppercase; color:var(--muted) }
  p { margin:0 }
  .status { color:var(--signal); overflow-wrap:anywhere }
  .warn { color:var(--warning); overflow-wrap:anywhere }
  .muted { color:var(--muted) }
  .on { color:var(--signal) }
  .item { display:flex; flex-direction:column; gap:6px; border-top:1px solid var(--rule); padding-top:8px; overflow-wrap:anywhere }
  .line { flex-direction:row; align-items:center; justify-content:space-between }
  .line span { min-width:0 }
  .buttons { display:flex; gap:6px; flex-wrap:wrap }
  button[aria-pressed=true] { border-color:var(--signal); background:var(--active) }
  details small { display:block; overflow-wrap:anywhere }
</style>
