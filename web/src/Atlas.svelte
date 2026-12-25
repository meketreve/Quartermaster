<script lang="ts">
  import {
    listOf, ordered, readAtlas, readNotes, readRoute, RESOURCES, saveNote,
    type Atlas, type Notes, type Order, type Route, type System,
  } from './atlas'
  import { lang } from './i18n'
  import { act, read } from './ops'
  import { visible } from './core'
  import Sites from './Sites.svelte'

  const text = {
    pt: {
      title: 'Atlas de sistemas', refresh: 'Atualizar', reading: 'Lendo o mapa…',
      here: 'Você está em', listed: 'sistemas listados', read: 'lido às',
      search: 'Buscar sistema ou região', order: 'Ordenar por', distance: 'Distância',
      jumps: 'Saltos', potential: 'Potencial', system: 'Sistema', infestation: 'Infestação',
      visit: 'Visite para ver os recursos', unavailable: 'Atlas indisponível. Reinicie o host.',
      empty: 'Nada lido ainda.', none: 'Sem rota',
      footnote: 'Distâncias e saltos contam a partir do sistema da última leitura. O jogo só mostra recursos de sistemas visitados.',
      Metallic: 'Metálicos', Volatile: 'Voláteis', Sulfide: 'Sulfetos',
      Silicate: 'Silicatos', Carbonaceous: 'Carbonáceos',
      favorites: 'Só favoritos', favorite: 'Favorito', note: 'Nota', save: 'Salvar', cancel: 'Cancelar',
      noteSearch: 'Buscar sistema, região ou nota', go: 'Ir', actions: 'Ações',
      notesFailed: 'Notas indisponíveis. Reinicie o host.', notesBroken: 'O arquivo de notas está ilegível e não será alterado.',
      route: 'Rota', routeOn: 'piloto automático ligado', routeOff: 'piloto automático desligado',
      routeUnknown: 'estado desconhecido', jumpsLeft: 'saltos restantes', stopRoute: 'Parar rota',
      noRoute: 'Sem rota de stargate. Marque como waypoint e use o cast abaixo.', waypoint: 'Marcar waypoint',
      confirmRoute: 'Viajar para {name}? O piloto automático assume a nave.',
      overview: 'Listar alvos', sites: 'Listar sítios', jump: 'Saltar', dock: 'Atracar',
      confirmJump: 'Saltar por {name}?', confirmDock: 'Atracar em {name}? A nave vai se mover.',
      cast: 'Cast', castTargets: 'Listar destinos', plot: 'Mirar', commit: 'Lançar', abort: 'Abortar cast',
      confirmPlot: 'Mirar cast para {name}? A nave vai girar.', confirmCommit: 'Lançar o cast? A nave vai partir.',
      aligned: 'alinhada', aligning: 'alinhando', charging: 'carregando', plotted: 'mira traçada', noCast: 'nenhum cast',
      sent: 'Enviado.',
    },
    en: {
      title: 'System atlas', refresh: 'Refresh', reading: 'Reading the map…',
      here: 'You are in', listed: 'systems listed', read: 'read at',
      search: 'Search system or region', order: 'Sort by', distance: 'Distance',
      jumps: 'Jumps', potential: 'Potential', system: 'System', infestation: 'Infestation',
      visit: 'Visit to see resources', unavailable: 'Atlas unavailable. Restart the host.',
      empty: 'Nothing read yet.', none: 'No route',
      footnote: 'Distance and jumps count from the system of the last read. The game shows resources only for visited systems.',
      Metallic: 'Metallic', Volatile: 'Volatile', Sulfide: 'Sulfide',
      Silicate: 'Silicate', Carbonaceous: 'Carbonaceous',
      favorites: 'Favorites only', favorite: 'Favorite', note: 'Note', save: 'Save', cancel: 'Cancel',
      noteSearch: 'Search system, region or note', go: 'Go', actions: 'Actions',
      notesFailed: 'Notes unavailable. Restart the host.', notesBroken: 'The notes file is unreadable and will not be changed.',
      route: 'Route', routeOn: 'autopilot on', routeOff: 'autopilot off',
      routeUnknown: 'state unknown', jumpsLeft: 'jumps left', stopRoute: 'Stop route',
      noRoute: 'No stargate route. Add it as a waypoint and use the cast below.', waypoint: 'Add waypoint',
      confirmRoute: 'Travel to {name}? The autopilot takes the ship over.',
      overview: 'List targets', sites: 'List sites', jump: 'Jump', dock: 'Dock',
      confirmJump: 'Jump through {name}?', confirmDock: 'Dock at {name}? The ship will move.',
      cast: 'Cast', castTargets: 'List destinations', plot: 'Plot', commit: 'Cast now', abort: 'Abort cast',
      confirmPlot: 'Plot a cast to {name}? The ship will turn.', confirmCommit: 'Commit the cast? The ship will leave.',
      aligned: 'aligned', aligning: 'aligning', charging: 'charging', plotted: 'plotted', noCast: 'no cast',
      sent: 'Sent.',
    },
  }
  let t = $derived(text[$lang === 'en' ? 'en' : 'pt'])

  let atlas = $state.raw<Atlas | null>(null)
  let failed = $state(false)
  let order = $state<Order>('distance')
  let query = $state('')
  let notes = $state.raw<Notes>({})
  let notesProblem = $state<'' | 'notesFailed' | 'notesBroken'>('')
  let favoritesOnly = $state(false)
  let editing = $state<number | null>(null)
  let draft = $state('')
  let rows = $derived(ordered(atlas?.systems ?? [], order, query, notes, favoritesOnly))

  type Loose = Record<string, unknown>
  let route = $state.raw<Route | null>(null)
  let message = $state('')
  let unroutable = $state.raw<System | null>(null)
  let targets = $state.raw<Loose[]>([])
  let sites = $state.raw<Loose[]>([])
  let castTargets = $state.raw<Loose[]>([])
  let cast = $state.raw<Loose | null>(null)
  let castOpen = $state(false)
  let busy = $state(false)

  const ask = (question: string, name = '') => confirm(question.replace('{name}', name))
  const km = (value: unknown) =>
    typeof value !== 'number' ? '—' : value < 10000 ? `${Math.round(value)} m` : `${Math.round(value / 1000).toLocaleString()} km`
  const label = (row: Loose) => String(row.name || row.type_name || row.kind || row.group_name || row.ball_id || row.target_id)

  async function run(work: () => Promise<void>) {
    busy = true
    message = ''
    try {
      await work()
    } catch (error) {
      message = error instanceof Error ? error.message : String(error)
    }
    busy = false
  }

  async function command(name: string, args: Record<string, unknown> = {}) {
    const reply = await act(name, args)
    message = reply.ok ? t.sent : reply.error ?? 'failed'
    return reply.ok
  }

  async function list(name: string, key: string, args: Record<string, unknown> = {}) {
    const reply = await read(name, args)
    if (!reply.ok) throw Error(reply.error)
    return listOf(reply.result, key)
  }

  async function refreshRoute() {
    const reply = await read('get_route')
    route = reply.ok ? readRoute(reply.result) : null
  }

  async function refreshCast() {
    const reply = await read<Loose>('get_cast_status')
    cast = reply.ok ? reply.result ?? null : null
  }

  const travel = (system: System) => run(async () => {
    if (!ask(t.confirmRoute, system.name)) return
    unroutable = null
    if (!await command('set_route', { system: String(system.id) }) && message.includes('no_route')) unroutable = system
    await refreshRoute()
  })

  const stopRoute = () => run(async () => {
    await command('clear_route')
    await refreshRoute()
  })

  async function toggleFavorite(system: System) {
    await change({ id: system.id, name: system.name, favorite: !notes[system.id]?.favorite })
  }

  async function change(update: Parameters<typeof saveNote>[0]) {
    try {
      notes = (await saveNote(update)).notes
      notesProblem = ''
      return true
    } catch {
      notesProblem = 'notesFailed'
      return false
    }
  }

  function edit(system: System) {
    editing = editing === system.id ? null : system.id
    draft = notes[system.id]?.note ?? ''
  }

  async function saveDraft(system: System) {
    if (await change({ id: system.id, name: system.name, note: draft })) editing = null
  }

  $effect(() => {
    if (!$visible) return
    void readNotes().then(
      reply => {
        notes = reply.notes
        notesProblem = reply.broken ? 'notesBroken' : ''
      },
      () => { notesProblem = 'notesFailed' },
    )
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    let tick = 0
    const poll = async () => {
      try {
        if (tick % 3 === 0) await refreshRoute()
        if (castOpen) await refreshCast()
      } catch { /* the next turn tries again */ }
      tick += 1
      if (!stopped) timer = setTimeout(poll, 3000)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })

  let asked = false

  async function load(refresh = false) {
    try {
      atlas = await readAtlas(refresh)
      failed = false
    } catch {
      failed = true
    }
  }

  $effect(() => {
    if (!$visible) return
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const poll = async () => {
      await load()
      // First visit with an empty atlas reads the map once.
      if (!asked && atlas && !atlas.systems.length && !atlas.reading) {
        asked = true
        await load(true)
      }
      if (!stopped) timer = setTimeout(poll, atlas?.reading ? 1500 : 10000)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })

  const percent = (value: number | undefined) =>
    value === undefined ? '—' : `${(value * 100).toFixed(value < 0.1 ? 1 : 0)}%`
</script>

<div class="atlas">
  <div class="head">
    <h2>{t.title}</h2>
    <button onclick={() => load(true)} disabled={atlas?.reading}>
      {atlas?.reading ? t.reading : t.refresh}
    </button>
  </div>

  {#if failed}
    <p class="warning" role="alert">{t.unavailable}</p>
  {/if}
  {#if atlas?.error}
    <p class="warning" role="alert">{atlas.error}</p>
  {/if}
  {#if notesProblem}
    <p class="warning" role="alert">{t[notesProblem]}</p>
  {/if}

  <Sites />

  <section>
    <p>
      <strong>{t.route}</strong> ·
      {route?.on === true ? t.routeOn : route?.on === false ? t.routeOff : t.routeUnknown}
      {#if route?.waypoints.length}· {route.waypoints.join(' → ')}{/if}
      {#if route?.jumps != null}· {route.jumps} {t.jumpsLeft}{/if}
    </p>
    <button onclick={stopRoute} disabled={busy}>{t.stopRoute}</button>
    {#if unroutable}
      <span class="warning">{t.noRoute}</span>
      <button disabled={busy} onclick={() => run(async () => { await command('add_waypoint', { system: String(unroutable?.id) }) })}>
        {t.waypoint}: {unroutable.name}
      </button>
    {/if}
  </section>

  {#if message}<p role="status">{message}</p>{/if}

  <details>
    <summary>{t.overview} · {t.sites}</summary>
    <button disabled={busy} onclick={() => run(async () => { targets = await list('list_overview', 'objects', { limit: 60 }) })}>{t.overview}</button>
    <button disabled={busy} onclick={() => run(async () => { sites = await list('list_sites', 'sites') })}>{t.sites}</button>
    <ul>
      {#each targets as target (target.ball_id)}
        {@const name = label(target)}
        <li>
          <span>{name} <small>{target.group_name} · {km(target.distance)}</small></span>
          {#if /gate/i.test(`${target.group_name} ${target.type_name}`)}
            <button disabled={busy || Number(target.distance) > 2500}
              onclick={() => ask(t.confirmJump, name) && run(async () => { await command('jump', { ball_id: target.ball_id }) })}>{t.jump}</button>
          {/if}
          {#if Number(target.distance) <= 250}
            <button disabled={busy}
              onclick={() => ask(t.confirmDock, name) && run(async () => { await command('dock', { ball_id: target.ball_id }) })}>{t.dock}</button>
          {/if}
        </li>
      {/each}
    </ul>
    <ul>
      {#each sites as site}
        <li>
          <span>{label(site)} <small>{km(site.distance ?? site.distance_m)}</small></span>
        </li>
      {/each}
    </ul>
  </details>

  <details bind:open={castOpen}>
    <summary>{t.cast}</summary>
    <p>
      {cast?.charging ? t.charging : cast?.plotted ? t.plotted : t.noCast}
      {#if cast?.plotted}· {(cast.aligned ?? (cast.plot as Loose | undefined)?.aligned) ? t.aligned : t.aligning}{/if}
      {#if cast?.phase}· {cast.phase} {cast.left_s ? `${Math.round(Number(cast.left_s))}s` : ''}{/if}
    </p>
    <button disabled={busy} onclick={() => run(async () => { castTargets = await list('list_cast_targets', 'targets') })}>{t.castTargets}</button>
    <button disabled={busy || !cast?.plotted || !!cast?.charging}
      onclick={() => ask(t.confirmCommit) && run(async () => { await command('cast_commit'); await refreshCast() })}>{t.commit}</button>
    <button onclick={() => run(async () => { await command('cast_abort'); await refreshCast() })}>{t.abort}</button>
    <ul>
      {#each castTargets as target}
        <li>
          <span>{label(target)} <small>{target.kind} · {km(target.distance)}</small></span>
          <button disabled={busy}
            onclick={() => ask(t.confirmPlot, label(target)) && run(async () => { await command('cast_plot', { target_id: target.target_id }); await refreshCast() })}>{t.plot}</button>
        </li>
      {/each}
    </ul>
  </details>

  {#if atlas?.here}
    <p>
      {t.here} <strong>{atlas.here.name}</strong> · {atlas.systems.length}/{atlas.known ?? '?'} {t.listed}
      {#if atlas.read_at}· {t.read} {new Date(atlas.read_at * 1000).toLocaleTimeString()}{/if}
    </p>
  {/if}

  <div class="filters">
    <label>{t.noteSearch}<input type="search" bind:value={query}></label>
    <label>{t.order}
      <select bind:value={order}>
        <option value="distance">{t.distance}</option>
        <option value="jumps">{t.jumps}</option>
        <option value="potential">{t.potential}</option>
        {#each RESOURCES as resource}
          <option value={resource}>{t[resource]}</option>
        {/each}
      </select>
    </label>
    <label class="check"><input type="checkbox" bind:checked={favoritesOnly}>{t.favorites}</label>
  </div>

  {#if rows.length}
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>{t.system}</th><th>{t.distance}</th><th>{t.jumps}</th><th>{t.potential}</th>
            {#each RESOURCES as resource}<th>{t[resource]}</th>{/each}
            <th>{t.infestation}</th><th>{t.actions}</th>
          </tr>
        </thead>
        <tbody>
          {#each rows as system (system.id)}
            <tr class:current={system.id === atlas?.here?.id}>
              <th scope="row">
                {system.name}
                {#if notes[system.id]?.note}<small class="note">{notes[system.id]?.note}</small>{/if}
                {#if system.details?.facts.length}
                  <small>{system.details.facts.map(f => `${f.caption}: ${f.text}`).join(' · ')}</small>
                {:else if system.region}
                  <small>{system.region}</small>
                {/if}
              </th>
              <td>{system.distance_ly.toFixed(1)} ly</td>
              <td title={system.via?.join(' → ')}>{system.stargate_jumps ?? t.none}</td>
              {#if system.details}
                <td>{system.details.potential ?? '—'}/5 <small>{system.details.potential_label}</small></td>
                {#each RESOURCES as resource}
                  <td class:sorted={order === resource}>{percent(system.details.composition[resource])}</td>
                {/each}
                <td>{system.details.infestation ?? '—'}/6</td>
              {:else}
                <td colspan={RESOURCES.length + 2} class="muted">{t.visit}</td>
              {/if}
              <td>
                <button aria-pressed={!!notes[system.id]?.favorite} aria-label="{t.favorite}: {system.name}" title={t.favorite}
                  onclick={() => toggleFavorite(system)}>{notes[system.id]?.favorite ? '★' : '☆'}</button>
                <button aria-expanded={editing === system.id} onclick={() => edit(system)}>{t.note}</button>
                <button disabled={busy || system.id === atlas?.here?.id} onclick={() => travel(system)}>{t.go}</button>
              </td>
            </tr>
            {#if editing === system.id}
              <tr>
                <td colspan={RESOURCES.length + 6}>
                  <textarea rows="3" maxlength="2000" aria-label="{t.note}: {system.name}" bind:value={draft}></textarea>
                  <button onclick={() => saveDraft(system)}>{t.save}</button>
                  <button onclick={() => (editing = null)}>{t.cancel}</button>
                </td>
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
    </div>
  {:else if !atlas?.reading}
    <p class="muted">{t.empty}</p>
  {/if}
  <p class="muted">{t.footnote}</p>
</div>

<style>
  .atlas { width:100%; max-width:1280px; margin:0 auto; padding:var(--inset); display:flex; flex-direction:column; gap:12px }
  .head { display:flex; justify-content:space-between; align-items:center; gap:12px }
  h2 { font-size:16px; color:var(--signal) }
  p { margin:0 }
  .filters { display:flex; gap:12px; flex-wrap:wrap }
  label { display:flex; flex-direction:column; gap:4px }
  input, select { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px 8px }
  .scroll { overflow-x:auto }
  table { width:100%; border-collapse:collapse; white-space:nowrap }
  tbody th small { max-width:260px; white-space:normal }
  th, td { padding:6px 8px; text-align:left; border-bottom:1px solid var(--rule) }
  thead th { color:var(--muted); font-weight:400 }
  tbody th { font-weight:600 }
  small { display:block; color:var(--muted); font-weight:400 }
  .current { background:var(--active) }
  .sorted { color:var(--signal) }
  .muted { color:var(--muted) }
  section { display:flex; gap:12px; align-items:center; flex-wrap:wrap }
  details > button { margin:4px 4px 0 0 }
  summary { cursor:pointer }
  ul { list-style:none; margin:8px 0 0; padding:0; max-height:320px; overflow:auto }
  li { display:flex; gap:8px; align-items:center; padding:2px 0; border-bottom:1px solid var(--rule) }
  li span { flex:1; min-width:0 }
  .check { flex-direction:row; align-items:center; align-self:end }
  textarea { display:block; width:min(100%,640px); margin-bottom:6px; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px 8px }
  .note { color:var(--blue); max-width:260px; white-space:pre-wrap }
  .warning { color:var(--warning) }
</style>
