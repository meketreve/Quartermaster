<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'

  type Row = Record<string, any>
  let tr = $derived((pt: string, en: string) => $lang === 'en' ? en : pt)

  let modules = $state.raw<Row[]>([])
  let abilities = $state.raw<Row[]>([])
  let cargo = $state.raw<Row[]>([])
  let vitals = $state.raw<Row | null>(null)
  let stats = $state.raw<Row[]>([])
  let open = $state<string | null>(null)
  let charges = $state.raw<Row | null>(null)
  let chargeError = $state('')
  let showStats = $state(false)
  let message = $state('')
  let problem = $state('')
  let busy = $state(false)
  let alive = true
  let timer: ReturnType<typeof setTimeout> | undefined
  let loading = $state(false)

  // Safety notes, after the module profiles of the automation scripts.
  const NOTES: Record<string, { pt: string; en: string; hostileGuard?: boolean }> = {
    'Displacement Shield': { pt: 'Ativo bloqueia o movimento. Tem spool-up e cooldown. Desligar com hostis por perto pode custar a nave.', en: 'Active blocks movement. It has spool-up and cooldown. Turning it off near hostiles can cost the ship.', hostileGuard: true },
    'Anchor': { pt: 'Ativo mantém a nave parada. Desative para mover.', en: 'Active holds the ship still. Deactivate to move.' },
    'Leap': { pt: 'Fica engajado até desativar, com throttle máximo e gastando combustível.', en: 'Stays engaged until deactivated, at full throttle and burning fuel.' },
    'Propulsion Engine R10': { pt: 'Precisa estar online para mover.', en: 'Must be online to move.' },
    'Cutting Laser': { pt: 'Precisa de lente carregada.', en: 'Needs a lens loaded.' },
    'Directional Scanner': { pt: 'Cada varredura gasta capacitor.', en: 'Each scan costs capacitor.' },
  }

  const list = (value: unknown): Row[] => Array.isArray(value) ? value as Row[] : []
  const same = (a: unknown, b: unknown) => String(a) === String(b)
  const num = (value: unknown, digits = 0) => typeof value === 'number' ? value.toLocaleString($lang === 'en' ? 'en-US' : 'pt-BR', { maximumFractionDigits: digits }) : '?'
  const why = (error: unknown) => typeof error === 'string' ? error : JSON.stringify(error)
  const nameOf = (m: Row) => String(m.type_name ?? m.name ?? m.module_id)
  const abilityOf = (m: Row) => abilities.find(a => same(a.module_id, m.module_id))
  const can = (m: Row, command: string) => list(abilityOf(m)?.abilities).some(a => (a.commands ?? []).includes(command))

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
      const v = await query('get_vitals'); if (!alive) return; vitals = v
      const m = await query('list_modules'); if (!alive) return; if (m) modules = list(m.modules)
      const a = await query('list_abilities'); if (!alive) return; if (a) abilities = list(a.modules)
      const c = await query('list_cargo'); if (!alive) return; if (c) cargo = list(c.items)
      if (open !== null) await loadCharges(open)
      if (showStats) {
        const s = await query('get_ship_stats'); if (!alive) return
        if (s) stats = list(s.sections)
      }
    } finally {
      loading = false
      if (alive) timer = setTimeout(load, 7000)
    }
  }

  async function loadCharges(id: string) {
    try {
      const reply = await read<Row>('list_charges', { module_id: modules.find(m => same(m.module_id, id))?.module_id ?? id })
      if (open !== id) return
      charges = reply.ok ? reply.result ?? {} : null
      chargeError = reply.ok ? '' : why(reply.error)
    } catch (error) { chargeError = String(error) }
  }

  async function run(command: string, args: Row, question?: string) {
    if (busy || (question && !confirm(question))) return
    busy = true
    message = tr('Enviando…', 'Sending…')
    try {
      const reply = await act(command, args)
      message = reply.ok ? `${command}: ok` : `${command}: ${why(reply.error)}`
    } catch (error) { message = `${command}: ${String(error)}` }
    busy = false
    void load()
  }

  async function hostiles(): Promise<string> {
    const near = await query('list_nearby', { distance: 200000 })
    if (!near) return tr('Não foi possível checar hostis por perto.', 'Could not check for hostiles nearby.')
    const found = list(near.objects).filter(o => /caird|ostler|conservator|hostile|pirate|drone/i.test(`${o.type_name} ${o.group_name} ${o.name}`))
    return found.length
      ? `${tr('ATENÇÃO, hostis por perto', 'WARNING, hostiles nearby')}: ${found.slice(0, 5).map(o => `${o.type_name} (${num(o.distance)} m)`).join(', ')}`
      : ''
  }

  async function toggle(m: Row, command: 'activate_module' | 'deactivate_module' | 'offline') {
    const name = nameOf(m), note = NOTES[name]
    const lines = [
      command === 'activate_module' ? `${tr('Ativar', 'Activate')} ${name}? ${tr('Uma arma dispara no alvo ativo.', 'A weapon fires at the active target.')}`
        : command === 'deactivate_module' ? `${tr('Desativar', 'Deactivate')} ${name}?`
        : `${tr('Colocar offline', 'Take offline')} ${name}?`,
    ]
    if (note) lines.push(tr(note.pt, note.en))
    if (note?.hostileGuard && command !== 'activate_module') lines.push(await hostiles())
    const args = command === 'offline' ? { module_id: m.module_id, online: false } : { module_id: m.module_id }
    await run(command === 'offline' ? 'set_module_online' : command, args, lines.filter(Boolean).join('\n\n'))
  }

  function show(m: Row) {
    charges = null
    chargeError = ''
    open = open === String(m.module_id) ? null : String(m.module_id)
    if (open !== null) void loadCharges(open)
  }

  let fuels = $derived.by(() => {
    const found = new Map<number, { type_id: number; name: string; quantity: number }>()
    for (const item of cargo) {
      if (!item.is_fuel) continue
      const row = found.get(item.type_id) ?? { type_id: item.type_id, name: String(item.type_name), quantity: 0 }
      row.quantity += Number(item.quantity) || 0
      found.set(item.type_id, row)
    }
    return [...found.values()]
  })

  onMount(() => {
    void load()
    return () => { alive = false; clearTimeout(timer) }
  })
</script>

<p class="status" aria-live="polite">{message}</p>
{#if problem}<p class="warn">{problem}</p>{/if}

<h3>{tr('Sinais vitais', 'Vitals')}</h3>
{#if vitals}
  <dl>
    <dt>{tr('Casco', 'Hull')}</dt><dd>{num((vitals.hull_hp ?? NaN) - (vitals.hull_damage ?? 0))} / {num(vitals.hull_hp)}</dd>
    {#if vitals.shield_max}<dt>{tr('Escudo', 'Shield')}</dt><dd>{num(vitals.shield)} / {num(vitals.shield_max)}</dd>{/if}
    {#if vitals.armor_max}<dt>{tr('Blindagem', 'Armor')}</dt><dd>{num(vitals.armor)} / {num(vitals.armor_max)}</dd>{/if}
    <dt>Capacitor</dt><dd>{num(vitals.capacitor)} / {num(vitals.capacitor_capacity)} GJ</dd>
    <dt>{tr('Combustível', 'Fuel')}</dt><dd>{num(vitals.fuel)} / {num(vitals.fuel_capacity)} kg · {num(vitals.fuel_minutes_left)} min</dd>
    <dt>{tr('Energia', 'Powergrid')}</dt><dd>{num(vitals.power_load, 2)} / {num(vitals.power_output, 2)}</dd>
    <dt>{tr('Carga', 'Cargo')}</dt><dd>{num(vitals.cargo_used, 1)} / {num(vitals.cargo_capacity, 1)} m³</dd>
    {#if vitals.warp_scrambled}<dt>Warp</dt><dd class="warn">{tr('bloqueado', 'scrambled')}</dd>{/if}
  </dl>
{/if}

<h3>{tr('Abastecer (da carga)', 'Refuel (from cargo)')}</h3>
{#each fuels as fuel (fuel.type_id)}
  <div class="row">
    <span>{fuel.name} · {num(fuel.quantity)} kg</span>
    <button disabled={busy} onclick={() => run('refuel', { type_id: fuel.type_id }, `${tr('Abastecer com', 'Refuel with')} ${fuel.name}? ${tr('Coloca no tanque o máximo que couber, tirando da carga.', 'Loads as much as fits into the tank, out of cargo.')}`)}>{tr('Encher', 'Fill')}</button>
  </div>
{:else}
  <p class="muted">{tr('Sem combustível na carga.', 'No fuel in cargo.')}</p>
{/each}

<h3>{tr('Módulos', 'Modules')}</h3>
{#each modules as m (m.module_id)}
  {@const ability = abilityOf(m)}
  {@const note = NOTES[nameOf(m)]}
  <div class="module">
    <div class="row">
      <span><b>{nameOf(m)}</b> <small class={m.online ? 'on' : 'muted'}>{m.online ? 'online' : 'offline'}{m.active ? tr(' · ativo', ' · active') : ''}{ability?.cooldown ? ' · cooldown' : ''}</small></span>
    </div>
    {#if note}<small class="muted">{tr(note.pt, note.en)}</small>{/if}
    <div class="buttons">
      {#if m.power_switch !== false}
        {#if m.online}<button disabled={busy} onclick={() => toggle(m, 'offline')}>Offline</button>
        {:else}<button disabled={busy} onclick={() => run('set_module_online', { module_id: m.module_id, online: true })}>Online</button>{/if}
      {/if}
      {#if m.active}
        <button disabled={busy} onclick={() => toggle(m, 'deactivate_module')}>{tr('Desativar', 'Deactivate')}</button>
      {:else if m.can_activate && (!ability || can(m, 'activate_module'))}
        <button disabled={busy || !m.ready || ability?.cooldown} onclick={() => toggle(m, 'activate_module')}>{tr('Ativar', 'Activate')}</button>
      {/if}
      {#if m.charge || can(m, 'load_charge') || can(m, 'unload_charge')}
        <button aria-expanded={open === String(m.module_id)} onclick={() => show(m)}>{tr('Cargas', 'Charges')}</button>
      {/if}
    </div>
    {#if open === String(m.module_id)}
      <div class="charges">
        {#if chargeError}<p class="warn">{chargeError}</p>
        {:else if !charges}<p class="muted">{tr('Lendo…', 'Reading…')}</p>
        {:else}
          {@const loaded = charges.loaded ?? charges.charge}
          {#if loaded}
            <div class="row">
              <span>{loaded.type_name ?? loaded.name ?? loaded.type_id} × {num(loaded.quantity ?? loaded.count ?? 1)}{typeof loaded.health === 'number' ? ` · ${num(loaded.health * 100)}%` : ''}</span>
              <button disabled={busy} onclick={() => run('unload_charge', { module_id: m.module_id }, `${tr('Descarregar para a carga o que está em', 'Unload to cargo what is in')} ${nameOf(m)}?`)}>{tr('Descarregar', 'Unload')}</button>
            </div>
          {/if}
          {#if charges.rack}
            <small>{tr('Rack', 'Rack')}: {list(charges.rack.units).length} {tr('unidades', 'units')}, {list(charges.rack.units).filter(u => u.spent).length} {tr('gastas', 'spent')}</small>
            <div class="buttons">
              <button disabled={busy} onclick={() => run('unload_charge', { module_id: m.module_id }, `${tr('Descarregar as reservas de', 'Unload the spares of')} ${nameOf(m)}?`)}>{tr('Descarregar', 'Unload')}</button>
              <button disabled={busy} onclick={() => run('clear_spent_charges', { module_id: m.module_id }, `${tr('Limpar unidades gastas para a carga como sucata em', 'Clear spent units to cargo as scrap in')} ${nameOf(m)}?`)}>{tr('Limpar gastas', 'Clear spent')}</button>
              <button disabled={busy || !!charges.rack.swap_worn} title={charges.rack.swap_worn ?? ''} onclick={() => run('swap_worn_charges', { module_id: m.module_id }, `${tr('Trocar unidades gastas por reservas em', 'Swap worn units for spares in')} ${nameOf(m)}?`)}>{tr('Trocar gastas', 'Swap worn')}</button>
            </div>
          {/if}
          {#each list(charges.available) as charge (charge.type_id)}
            <div class="row">
              <span>{charge.type_name ?? charge.name ?? charge.type_id} × {num(charge.quantity ?? charge.count)}</span>
              <button disabled={busy} onclick={() => run('load_charge', { module_id: m.module_id, type_id: charge.type_id }, `${tr('Carregar', 'Load')} ${charge.type_name ?? charge.name ?? charge.type_id} ${tr('em', 'into')} ${nameOf(m)}?`)}>{tr('Carregar', 'Load')}</button>
            </div>
          {:else}
            <p class="muted">{tr('Nenhuma carga compatível no porão.', 'No compatible charge in cargo.')}</p>
          {/each}
        {/if}
      </div>
    {/if}
  </div>
{:else}
  <p class="muted">{loading ? tr('Lendo…', 'Reading…') : tr('Sem módulos.', 'No modules.')}</p>
{/each}

<button aria-expanded={showStats} onclick={() => { showStats = !showStats; if (showStats) void load() }}>{tr('Atributos da nave', 'Ship stats')}</button>
{#if showStats}
  {#each stats as section, i (i)}
    <h3>{section.title ?? section.name ?? section.label}</h3>
    <dl>
      {#each list(section.rows) as row, j (j)}
        <dt>{row.label}</dt><dd>{row.text ?? row.value}</dd>
      {/each}
    </dl>
  {/each}
{/if}

<style>
  h3 { margin:6px 0 0; font-size:12px; text-transform:uppercase; color:var(--muted) }
  p { margin:0 }
  .status { color:var(--signal); overflow-wrap:anywhere }
  .warn { color:var(--warning); overflow-wrap:anywhere }
  .muted { color:var(--muted) }
  .on { color:var(--signal) }
  dl { display:grid; grid-template-columns:auto 1fr; gap:2px 10px; margin:0 }
  dt { color:var(--muted) }
  dd { margin:0; text-align:right }
  .row { display:flex; gap:8px; align-items:center; justify-content:space-between }
  .row span { min-width:0; overflow-wrap:anywhere }
  .buttons { display:flex; gap:6px; flex-wrap:wrap }
  .module, .charges { display:flex; flex-direction:column; gap:6px }
  .module { border-top:1px solid var(--rule); padding-top:8px }
  .charges { padding-left:10px; border-left:2px solid var(--rule) }
</style>
