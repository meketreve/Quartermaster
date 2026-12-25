<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'

  type Row = Record<string, any>
  type View = 'cargo' | 'space' | 'dock'
  let tr = $derived((pt: string, en: string) => $lang === 'en' ? en : pt)

  let view = $state<View>('cargo')
  let cargo = $state.raw<Row[]>([])
  let containers = $state.raw<Row[]>([])
  // A full hold has hundreds of stacks: filter them, and show one stack's actions at a time.
  let search = $state('')
  let picked = $state<unknown>(null)
  let nearby = $state.raw<Row[]>([])
  let ball = $state('')
  let contents = $state.raw<Row | null>(null)
  let contentsError = $state('')
  let services = $state.raw<Row | null>(null)
  let hold = $state.raw<Row[]>([])
  // Per-row quantity; empty or zero means the whole stack.
  let amounts = $state<Record<string, number | null>>({})
  let message = $state('')
  let problem = $state('')
  let busy = $state(false)
  let alive = true
  let loading = false
  let again = false
  let timer: ReturnType<typeof setTimeout> | undefined

  const list = (value: unknown): Row[] => Array.isArray(value) ? value as Row[] : []
  const num = (value: unknown, digits = 1) => typeof value === 'number' ? value.toLocaleString($lang === 'en' ? 'en-US' : 'pt-BR', { maximumFractionDigits: digits }) : '?'
  const why = (error: unknown) => typeof error === 'string' ? error : JSON.stringify(error)
  const nameOf = (item: Row) => String(item.type_name ?? item.name ?? item.type_id)
  const amount = (key: string) => Math.max(0, Number(amounts[key]) || 0)
  const howMuch = (quantity: number) => quantity ? num(quantity, 4) : tr('tudo de', 'all of')

  // Guesses what each nearby object is; the game refuses the wrong kind.
  const kindOf = (o: Row) => {
    const text = `${o.type_name} ${o.group_name}`
    if (/storage/i.test(text)) return 'storage'
    if (/wreck|container|cargo ?can|jettison/i.test(text) && !/debris/i.test(text)) return 'can'
    if (/debris|clone|salvage|ore|heat trap/i.test(text) || o.category_id === 8) return 'loose'
    return ''
  }
  let spaceObjects = $derived(nearby.filter(o => ['storage', 'can', 'loose'].includes(kindOf(o)) && !o.emptied).slice(0, 40))
  let selected = $derived(nearby.find(o => String(o.ball_id) === ball))
  let selectedKind = $derived(selected ? kindOf(selected) : '')

  async function query(command: string, args: Row = {}): Promise<Row | null> {
    try {
      const reply = await read<Row>(command, args)
      if (reply.ok) return reply.result ?? {}
      problem = `${command}: ${why(reply.error)}`
    } catch (error) { problem = `${command}: ${String(error)}` }
    return null
  }

  async function detail() {
    const target = selected, kind = selectedKind
    const command = kind === 'storage' ? 'list_storage' : kind === 'can' ? 'list_container' : ''
    if (!target || !command) { contents = null; contentsError = ''; return }
    try {
      const reply = await read<Row>(command, { ball_id: target.ball_id })
      if (String(target.ball_id) !== ball) return
      contents = reply.ok ? reply.result ?? {} : null
      contentsError = reply.ok ? '' : why(reply.error)
    } catch (error) { contentsError = String(error) }
  }

  async function load() {
    if (loading) { again = true; return }
    loading = true
    clearTimeout(timer)
    problem = ''
    const current = view
    try {
      const c = await query('list_cargo'); if (!alive) return
      if (c) { cargo = list(c.items); containers = list(c.containers) }
      if (current === 'space') {
        const n = await query('list_nearby', { distance: 100000, skip_category_ids: [25] }); if (!alive) return
        if (n) nearby = list(n.objects)
        await detail()
      } else if (current === 'dock') {
        // Both refuse when not docked; that is a state, not a failure.
        try {
          const s = await read<Row>('get_dock_services')
          services = s.ok ? s.result ?? {} : null
          if (!alive) return
          const h = services ? await read<Row>('list_dock_hold') : null
          hold = h?.ok ? list(h.result?.items) : []
        } catch (error) { problem = String(error) }
      }
    } finally {
      loading = false
      if (alive) {
        const soon = again
        again = false
        timer = setTimeout(load, soon ? 0 : 7000)
      }
    }
  }

  async function run(command: string, args: Row, question: string) {
    if (busy || !confirm(question)) return
    busy = true
    message = tr('Enviando…', 'Sending…')
    try {
      const reply = await act(command, args)
      message = reply.ok ? `${command}: ok` : `${command}: ${why(reply.error)}`
    } catch (error) { message = `${command}: ${String(error)}` }
    busy = false
    void load()
  }

  function open(next: View) {
    view = next
    pick('')
  }

  function pick(id: string) {
    ball = id
    contents = null
    contentsError = ''
    amounts = {}
    void load()
  }

  onMount(() => {
    void load()
    return () => { alive = false; clearTimeout(timer) }
  })

  const VIEWS: [View, string, string][] = [['cargo', 'Carga', 'Cargo'], ['space', 'Espaço', 'Space'], ['dock', 'Doca', 'Dock']]
</script>

{#snippet quantity(key: string, label: string)}
  <input type="number" min="0" step="any" bind:value={amounts[key]} placeholder={tr('tudo', 'all')} aria-label={`${tr('Quantidade de', 'Amount of')} ${label}`} />
{/snippet}

<div class="buttons">
  {#each VIEWS as [id, pt, en]}
    <button aria-pressed={view === id} onclick={() => open(id)}>{tr(pt, en)}</button>
  {/each}
</div>
<p class="status" aria-live="polite">{message}</p>
{#if problem}<p class="warn">{problem}</p>{/if}

{#if view === 'cargo'}
  <details>
    <summary>{tr('Porões', 'Holds')} ({containers.length})</summary>
    {#each containers as box (box.container_id)}
      <small class="muted">{box.name}: {num(box.used)} / {num(box.capacity)} m³{box.dedicated ? tr(' · dedicado', ' · dedicated') : ''}</small><br>
    {/each}
  </details>
  <input type="search" style="width:100%" bind:value={search} placeholder={tr('Filtrar itens', 'Filter items')} aria-label={tr('Filtrar itens', 'Filter items')} />
  <button disabled={busy} onclick={() => run('stack_all', {}, tr('Empilhar tudo na carga? Pilhas do mesmo tipo são juntadas.', 'Stack all cargo? Stacks of one type are merged.'))}>{tr('Empilhar tudo', 'Stack all')}</button>
  {@const found = cargo.filter(i => String(nameOf(i)).toLowerCase().includes(search.trim().toLowerCase()))}
  {#each found.slice(0, 40) as item (item.item_id)}
    {@const key = `c${item.item_id}`}
    <div class="item">
      <span><b>{nameOf(item)}</b> × {num(item.quantity, 4)}{item.unit === 'kg' ? ' kg' : ''}<br><small class="muted">{containers.find(c => c.container_id === item.container_id)?.name ?? ''} · {num(item.volume, 2)} m³</small></span>
      <button aria-expanded={picked === item.item_id} onclick={() => picked = picked === item.item_id ? null : item.item_id}>{tr('Ações', 'Actions')}</button>
      {#if picked === item.item_id}
      <div class="buttons">
        {@render quantity(key, nameOf(item))}
        <button disabled={busy || !amount(key)} onclick={() => run('split_stack', { item_id: item.item_id, quantity: amount(key) }, `${tr('Separar', 'Split off')} ${num(amount(key), 4)} ${tr('da pilha de', 'from the stack of')} ${nameOf(item)}?`)}>{tr('Separar', 'Split')}</button>
        {#each containers.filter(c => c.container_id !== item.container_id) as box (box.container_id)}
          <button disabled={busy} onclick={() => run('move_to_container', { item_id: item.item_id, container_id: box.container_id, quantity: amount(key) }, `${tr('Mover', 'Move')} ${howMuch(amount(key))} ${nameOf(item)} ${tr('para', 'to')} ${box.name}?`)}>→ {box.name}</button>
        {/each}
      </div>
      {/if}
    </div>
  {:else}
    <p class="muted">{tr('Nenhum item.', 'No items.')}</p>
  {/each}
  {#if found.length > 40}<p class="muted">{tr('Mostrando 40 de', 'Showing 40 of')} {found.length}. {tr('Use o filtro.', 'Use the filter.')}</p>{/if}

{:else if view === 'space'}
  <div class="buttons">
    {#each spaceObjects as o (o.ball_id)}
      <button aria-pressed={ball === String(o.ball_id)} onclick={() => pick(String(o.ball_id))}>{o.type_name}{o.name ? ` · ${o.name}` : ''} · {num(o.distance, 0)} m</button>
    {:else}
      <p class="muted">{tr('Nenhum armazém, contêiner ou item solto por perto.', 'No storage, container or loose item nearby.')}</p>
    {/each}
  </div>
  {#if contentsError}<p class="warn">{contentsError}</p>{/if}

  {#if selected}
    {@const at = selected.ball_id}
    {@const label = selected.name || selected.type_name}
    {#if selectedKind === 'loose'}
      <button disabled={busy} onclick={() => run('take', { ball_id: at }, `${tr('Recolher', 'Take')} ${label} ${tr('para a carga?', 'into cargo?')}`)}>{tr('Recolher', 'Take')}</button>
    {:else if selectedKind === 'can'}
      <button disabled={busy} onclick={() => run('loot', { ball_id: at }, `${tr('Pegar TUDO de', 'Take ALL from')} ${label}?`)}>{tr('Pegar tudo', 'Take all')}</button>
      {#each list(contents?.items) as item (item.item_id)}
        {@const key = `x${item.item_id}`}
        <div class="item">
          <span>{nameOf(item)} × {num(item.quantity, 4)}</span>
          <div class="buttons">
            {@render quantity(key, nameOf(item))}
            <button disabled={busy} onclick={() => run('take_from_container', { ball_id: at, item_id: item.item_id, quantity: Math.floor(amount(key)) }, `${tr('Pegar', 'Take')} ${howMuch(Math.floor(amount(key)))} ${nameOf(item)}?`)}>{tr('Pegar', 'Take')}</button>
          </div>
        </div>
      {/each}
    {:else if contents}
      {#if contents.kind !== 'smart_storage'}
        <button disabled={busy} onclick={() => run('stack_all', { ball_id: at }, `${tr('Empilhar tudo em', 'Stack all in')} ${label}?`)}>{tr('Empilhar armazém', 'Stack storage')}</button>
      {/if}
      <h3>{tr('No armazém', 'Stored')}</h3>
      {#each list(contents.items) as item, i (i)}
        {@const key = `s${item.item_id || item.type_id}`}
        <div class="item">
          <span>{nameOf(item)} × {num(item.quantity, 4)}</span>
        </div>
      {:else}
        <p class="muted">{tr('Vazio.', 'Empty.')}</p>
      {/each}
    {/if}

  {/if}

{:else if view === 'dock'}
  {#if !services}
    <p class="muted">{tr('Você não está atracado.', 'You are not docked.')}</p>
  {:else}
    {#each list(services.fuel_types) as fuel (fuel.type_id ?? fuel)}
      {@const id = fuel.type_id ?? fuel}
      <button disabled={busy} onclick={() => run('refuel_at_dock', { type_id: id }, `${tr('Encher o tanque na doca com', 'Fill the tank at the dock with')} ${fuel.type_name ?? fuel.name ?? id}?`)}>{tr('Abastecer na doca', 'Refuel at dock')}: {fuel.type_name ?? fuel.name ?? id}</button>
    {:else}
      <p class="muted">{tr('Este porto não oferece combustível para sua nave.', 'This port offers no fuel for your ship.')}</p>
    {/each}
    <h3>{tr('Porão da doca', 'Dock hold')}</h3>
    {#if hold.length}
      <button disabled={busy} onclick={() => run('take_from_dock', {}, tr('Pegar TUDO do porão da doca?', 'Take ALL from the dock hold?'))}>{tr('Pegar tudo', 'Take all')}</button>
    {/if}
    {#each hold as item (item.item_id)}
      <div class="item line">
        <span>{nameOf(item)} × {num(item.quantity, 4)}</span>
        <button disabled={busy} onclick={() => run('take_from_dock', { item_id: item.item_id }, `${tr('Pegar', 'Take')} ${nameOf(item)} ${tr('do porão da doca?', 'from the dock hold?')}`)}>{tr('Pegar', 'Take')}</button>
      </div>
    {:else}
      <p class="muted">{tr('Nada no porão da doca.', 'Nothing in the dock hold.')}</p>
    {/each}
  {/if}
{/if}

<style>
  h3 { margin:6px 0 0; font-size:12px; text-transform:uppercase; color:var(--muted) }
  p { margin:0 }
  .status { color:var(--signal); overflow-wrap:anywhere }
  .warn { color:var(--warning); overflow-wrap:anywhere }
  .muted { color:var(--muted) }
  .item { display:flex; flex-direction:column; gap:6px; border-top:1px solid var(--rule); padding-top:8px; overflow-wrap:anywhere }
  .line { flex-direction:row; align-items:center; justify-content:space-between }
  .line span { min-width:0 }
  .buttons { display:flex; gap:6px; flex-wrap:wrap }
  button[aria-pressed=true] { border-color:var(--signal); background:var(--active) }
  input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px 8px; width:96px; min-width:0 }
</style>
