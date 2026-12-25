<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'
  import { obj, pick, rows, rest, type Obj } from './loose'

  const t = (pt: string, en: string) => ($lang === 'en' ? en : pt)

  let busy = $state(false)
  let errors = $state<string[]>([])
  let mine = $state<Obj[]>([])
  let nearby = $state<Obj[]>([])
  let visible = $state<Obj[]>([])
  let cargo = $state<Obj[]>([])
  let options = $state<Obj[]>([])
  let checks = $state<Record<string, string>>({})
  // Details of whatever was opened, keyed by kind + id.
  let opened = $state<Record<string, Obj>>({})
  let form = $state<Record<string, string>>({})

  const gates = $derived(nearby.filter(o => /gate|slingshot/i.test(String(o.type_name)) && !/stargate/i.test(String(o.type_name))))
  const turrets = $derived(nearby.filter(o => /turret/i.test(String(o.type_name))))
  const offset = { x: 0, y: 0, z: 1000 }

  async function get(command: string, args: Obj = {}) {
    const reply = await read(command, args)
    if (!reply.ok) errors.push(`${command}: ${reply.error}`)
    return reply.ok ? reply.result : undefined
  }

  async function load() {
    busy = true
    errors = []
    opened = {}
    try {
      mine = rows(await get('list_my_structures'), 'structures', 'assemblies')
      nearby = rows(await get('list_nearby'), 'objects')
      visible = rows(await get('list_visible_structures'), 'structures', 'objects').filter(s => s.mine)
      cargo = rows(obj(await get('list_cargo')).items)
    } catch (e) { errors.push(String(e)) }
    busy = false
  }

  async function run(text: string, command: string, args: Obj = {}) {
    if (!confirm(`${text}?`)) return
    busy = true
    try {
      const reply = await act(command, args)
      await load()
      if (!reply.ok) errors.push(`${command}: ${reply.error}`)
    } catch (e) { errors.push(String(e)); busy = false }
  }

  async function open(key: string, command: string, args: Obj) {
    errors = []
    const result = await get(command, args)
    if (result !== undefined) opened[key] = obj(result)
    return obj(result)
  }

  async function buildOptions() {
    errors = []
    options = rows(await get('list_build_options'), 'options', 'structures')
  }

  async function check(type: unknown) {
    const reply = await read<Obj>('check_placement', { type_id: type, ...offset })
    checks[String(type)] = !reply.ok ? String(reply.error)
      : reply.result?.ok ? t('Posição livre', 'Placement is clear') : rest(reply.result)
  }

  const label = (o: Obj) => String(pick(o, 'name', 'type_name', 'ball_id', 'item_id') ?? '?')
  const stack = (i: Obj) => `${pick(i, 'name', 'type_name', 'type_id')} × ${pick(i, 'quantity', 'amount', 'count') ?? '?'}`
  const units = (key: string) => Math.floor(Number(form[key]))
  const stackId = (key: string) => cargo.find(i => String(i.item_id) === form[key])?.item_id

  onMount(load)
</script>

<header><b>{t('Construção', 'Build')}</b><button disabled={busy} onclick={load}>{t('Atualizar', 'Refresh')}</button></header>
{#each errors as error}<p class="warning">{error}</p>{/each}

<fieldset disabled={busy}>
  <details open>
    <summary>{t('Minhas estruturas', 'My structures')} ({mine.length})</summary>
    {#each mine as s}
      {@const id = s.item_id}
      {@const node = !!pick(s, 'network_node', 'is_network_node', 'is_node')}
      <div class="item">
        <b>{label(s)}</b>
        <p>{rest(s, 'name', 'item_id', 'type_id')}</p>
        <div class="buttons">
        </div>
        {#if opened[`f${id}`]}
          <p>{rest(opened[`f${id}`])}</p>
        {/if}
      </div>
    {/each}
  </details>

  <details>
    <summary>Gates ({gates.length})</summary>
    {#each gates as g}
      {@const id = g.ball_id}
      {@const d = opened[`g${id}`]}
      <div class="item">
        <b>{label(g)}</b> <button onclick={() => open(`g${id}`, 'get_gate', { ball_id: id })}>{t('Abrir', 'Open')}</button>
        {#if d}
          <p>{rest(d, 'link_candidates', 'destination_choices')}</p>
          <div class="buttons">
            {#each (Array.isArray(d.destination_choices) ? d.destination_choices : []) as c}
              {@const system = typeof c === 'object' ? pick(c, 'solar_system_id', 'id') : c}
              <button onclick={() => run(`${t('Definir destino', 'Set destination')} ${pick(c, 'name', 'solar_system_name') ?? system}`, 'set_gate_destination', { ball_id: id, solar_system_id: system })}>{pick(c, 'name', 'solar_system_name') ?? system}</button>
            {/each}
            <button onclick={() => run(t('Limpar destino', 'Clear destination'), 'set_gate_destination', { ball_id: id, solar_system_id: 0 })}>{t('Limpar destino', 'Clear destination')}</button>
          </div>
        {/if}
      </div>
    {/each}
  </details>

  <details>
    <summary>{t('Torretas', 'Turrets')} ({turrets.length})</summary>
    {#each turrets as x}
      {@const id = x.ball_id}
      <div class="item">
        <b>{label(x)}</b> <button onclick={() => open(`t${id}`, 'get_turret', { ball_id: id })}>{t('Abrir', 'Open')}</button>
        {#if opened[`t${id}`]}
          <p>{rest(opened[`t${id}`])}</p>
          <div class="buttons">
            <select aria-label={t('Item da carga', 'Cargo item')} bind:value={form[`a${id}`]}>
              <option value={undefined}>{t('Item da carga…', 'Cargo item…')}</option>
              {#each cargo as i}<option value={String(i.item_id)}>{stack(i)}</option>{/each}
            </select>
            <button disabled={!form[`a${id}`]} onclick={() => run(t('Instalar módulo na torreta', 'Fit turret module'), 'load_turret', { ball_id: id, item_id: stackId(`a${id}`), slot: 'module' })}>{t('Módulo', 'Module')}</button>
            <button disabled={!form[`a${id}`]} onclick={() => run(t('Carregar munição (pilha inteira)', 'Load ammo (whole stack)'), 'load_turret', { ball_id: id, item_id: stackId(`a${id}`), slot: 'ammo' })}>{t('Munição', 'Ammo')}</button>
          </div>
        {/if}
      </div>
    {/each}
  </details>

  <details>
    <summary>{t('Objetos próximos: nome, localização, obra', 'Nearby objects: name, location, site')}</summary>
    <select aria-label={t('Objeto', 'Object')} bind:value={form.ball}>
      <option value={undefined}>—</option>
      {#each nearby as o}<option value={String(o.ball_id)}>{label(o)} · {o.type_name ?? ''}</option>{/each}
    </select>
    {#if nearby.some(o => String(o.ball_id) === form.ball)}
      {@const id = nearby.find(o => String(o.ball_id) === form.ball)?.ball_id}
      <div class="buttons">
        <input aria-label={t('Novo nome', 'New name')} placeholder={t('Novo nome', 'New name')} maxlength="100" bind:value={form.rename} />
        <button disabled={!form.rename?.trim()} onclick={() => run(`${t('Renomear para', 'Rename to')} ${form.rename}`, 'rename_structure', { ball_id: id, name: form.rename.trim() })}>{t('Renomear', 'Rename')}</button>
        <button onclick={() => run(t('Publicar localização na chain (todos verão)', 'Publish location on chain (everyone sees it)'), 'publish_location', { ball_id: id })}>{t('Publicar local', 'Publish location')}</button>
        <button onclick={() => open(`p${id}`, 'get_deposit', { ball_id: id })}>{t('Depósito…', 'Deposit…')}</button>
        <button onclick={() => run(t('CANCELAR a obra (parte do material se perde)', 'CANCEL the construction site (some materials are lost)'), 'cancel_construction', { ball_id: id })}>{t('Cancelar obra', 'Cancel site')}</button>
        <button onclick={() => run(t('DESMONTAR a estrutura (conteúdo vai para o espaço)', 'DISMANTLE the structure (contents are jettisoned)'), 'dismantle_structure', { ball_id: id })}>{t('Desmontar', 'Dismantle')}</button>
      </div>
      {#if opened[`p${id}`]}
        {#each rows(opened[`p${id}`].items ?? opened[`p${id}`].materials ?? opened[`p${id}`].required) as need}
          <div class="buttons">
            <span>{rest(need)}</span>
            <button onclick={() => run(`${t('Depositar o que falta de', 'Deposit the remaining')} ${pick(need, 'type_name', 'name', 'type_id')}`, 'deposit_items',
              { ball_id: id, type_id: need.type_id, quantity: pick(need, 'remaining', 'required') })}>{t('Depositar', 'Deposit')}</button>
          </div>
        {:else}<p>{rest(opened[`p${id}`])}</p>{/each}
      {/if}
    {/if}
  </details>

  <details>
    <summary>Transponder ({visible.length})</summary>
    {#each visible as s}
      {@const id = s.item_id}
      <div class="item">
        <b>{label(s)}</b>
        <div class="buttons">
          <button onclick={() => run(t('Transponder desligado', 'Transponder off'), 'set_structure_transponder', { item_id: id, channel: 'off' })}>Off</button>
          <button onclick={() => run(t('Transponder: tribo', 'Transponder: tribe'), 'set_structure_transponder', { item_id: id, channel: 'tribe' })}>{t('Tribo', 'Tribe')}</button>
          <input aria-label={t('Código', 'Code')} placeholder={t('Código', 'Code')} bind:value={form[`c${id}`]} />
          <button disabled={!form[`c${id}`]?.trim()} onclick={() => run(t('Transponder: código', 'Transponder: code'), 'set_structure_transponder', { item_id: id, channel: 'code', code: form[`c${id}`].trim() })}>{t('Usar código', 'Set code')}</button>
        </div>
      </div>
    {/each}
  </details>

  <details ontoggle={e => { if (e.currentTarget.open && !options.length) void buildOptions() }}>
    <summary>{t('Construir (1 km à frente, eixo z)', 'Build (1 km along z)')}</summary>
    {#each options as o}
      <div class="item">
        <b>{pick(o, 'type_name', 'name', 'type_id')}</b>
        <p>{rest(o, 'type_name', 'name', 'type_id')}</p>
        <div class="buttons">
          <button onclick={() => check(o.type_id)}>{t('Testar posição', 'Check placement')}</button>
          <button disabled={o.buildable === false} onclick={() => run(`${t('Construir', 'Build')} ${pick(o, 'type_name', 'name', 'type_id')}`, 'build_structure', { type_id: o.type_id, ...offset })}>{t('Construir', 'Build')}</button>
        </div>
        {#if checks[String(o.type_id)]}<p>{checks[String(o.type_id)]}</p>{/if}
      </div>
    {/each}
  </details>
</fieldset>

<style>
  header, .buttons { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:4px 0 }
  header { justify-content:space-between }
  fieldset { border:0; padding:0; margin:0; min-width:0 }
  .item { border-bottom:1px solid var(--rule); padding:6px 0; overflow-wrap:anywhere }
  p { margin:4px 0; color:var(--muted); overflow-wrap:anywhere }
  p.warning { color:var(--warning) }
  input, select { min-width:0; max-width:100%; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px }
</style>
