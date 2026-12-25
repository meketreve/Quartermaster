<script lang="ts">
  import { lang } from '../i18n'
  import { visible } from '../core'

  interface Ore { ore: string; units: number; cycles: number; last: string; systems: Record<string, number> }
  interface Foe { name: string; dealt: number; received: number; hits_dealt: number; hits_taken: number; misses_taken: number }
  interface Overview {
    logs: boolean
    mining: Ore[]
    mining_units: number
    mining_minutes: number
    units_per_hour: number | null
    combat: Omit<Foe, 'name'> & { foes: Foe[] }
    systems: { system: string; visits: number; last: string; ores?: string[] }[]
    places: { ts?: string; system?: string; location?: string; type_name?: string }[]
  }
  interface Sources {
    nearby: { name: string; distance: number }[]
    mined: { system: string; units: number; last: string }[]
    seen: { system?: string; location?: string; ts?: string }[]
  }
  interface Node {
    name: string
    unit?: string
    need: number
    have: number
    missing?: number
    any_of?: string[]
    using?: string
    sources?: Sources
    via?: { recipe: string; kind: string; facility?: string; runs: number; seconds: number; alternatives: string[]; inputs: Node[] }
  }
  interface Found {
    reason: string | null
    item: string | null
    matches: string[]
    tree?: Node
    missing?: { name: string; unit: string; quantity: number }[]
  }

  const text = {
    pt: {
      find: 'Onde acho / como faço', item: 'Material', quantity: 'Quantidade', search: 'Buscar', searching: 'Buscando…',
      none: 'Nada com esse nome.', several: 'Qual deles?', have: 'na carga', need: 'precisa', missing: 'falta',
      missingTotal: 'O que falta conseguir', nothingMissing: 'Tem tudo na carga.', anyOf: 'serve qualquer um de', using: 'usando',
      runs: 'ciclos', also: 'também por', nearby: 'Perto agora', mined: 'Já minerado em', seen: 'Visto em',
      noSource: 'Sem receita nem registro de onde encontrar.', game: 'Jogo',
      period: 'Período', day: '24 h', week: '7 dias', month: '30 dias', all: 'Tudo',
      mining: 'Mineração', units: 'unidades', minutes: 'min minerando', perHour: 'por hora', cycles: 'ciclos',
      noMining: 'Nada minerado no período.', combat: 'Combate', dealt: 'Dano causado', taken: 'Dano recebido',
      misses: 'erraram você', target: 'Alvo', hits: 'acertos', noCombat: 'Sem combate no período.',
      systems: 'Sistemas visitados', visits: 'visitas', noSystems: 'Nenhuma troca de sistema nos logs.',
      places: 'Locais registrados', noPlaces: 'Nada no registro de recursos.',
      noLogs: 'Logs do jogo não encontrados (Documentos\\Frontier\\logs).',
      failed: 'Registros indisponíveis. Reinicie o host.',
    },
    en: {
      find: 'Where is it / how to make it', item: 'Material', quantity: 'Quantity', search: 'Search', searching: 'Searching…',
      none: 'Nothing by that name.', several: 'Which one?', have: 'in cargo', need: 'need', missing: 'missing',
      missingTotal: 'Still to get', nothingMissing: 'Everything is in cargo.', anyOf: 'any of', using: 'using',
      runs: 'runs', also: 'also via', nearby: 'Nearby now', mined: 'Mined before in', seen: 'Seen at',
      noSource: 'No recipe and no record of where to find it.', game: 'Game',
      period: 'Period', day: '24 h', week: '7 days', month: '30 days', all: 'All',
      mining: 'Mining', units: 'units', minutes: 'min mining', perHour: 'per hour', cycles: 'cycles',
      noMining: 'Nothing mined in this period.', combat: 'Combat', dealt: 'Damage dealt', taken: 'Damage taken',
      misses: 'missed you', target: 'Target', hits: 'hits', noCombat: 'No combat in this period.',
      systems: 'Visited systems', visits: 'visits', noSystems: 'No system change in the logs.',
      places: 'Recorded places', noPlaces: 'Nothing in the resource log.',
      noLogs: 'Game logs not found (Documents\\Frontier\\logs).',
      failed: 'Records unavailable. Restart the host.',
    },
  }
  let t = $derived(text[$lang === 'en' ? 'en' : 'pt'])

  let data = $state.raw<Overview | null>(null)
  let failed = $state(false)
  let days = $state(7)
  let query = $state('')
  let quantity = $state(1)
  let found = $state.raw<Found | null>(null)
  let searching = $state(false)

  const num = (value: number) => Math.round(value).toLocaleString($lang === 'en' ? 'en' : 'pt-BR')
  const when = (ts: string | undefined) => (ts ? new Date(ts).toLocaleString($lang === 'en' ? 'en' : 'pt-BR') : '')
  const distance = (m: number) => (m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`)

  async function get<T>(url: string): Promise<T> {
    const response = await fetch(url, { signal: AbortSignal.timeout(30000) })
    if (!response.ok) throw new Error()
    return response.json()
  }

  async function search(name = query) {
    if (!name.trim() || searching) return
    query = name
    searching = true
    try {
      const params = new URLSearchParams({ item: name, quantity: String(quantity || 1) })
      found = await get<Found>(`/api/records/find?${params}`)
      failed = false
    } catch {
      failed = true
    } finally {
      searching = false
    }
  }

  $effect(() => {
    if (!$visible) return
    const period = days
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const poll = async () => {
      try {
        const next = await get<Overview>(`/api/records?days=${period}`)
        if (stopped) return
        data = next
        failed = false
      } catch {
        failed = true
      }
      if (!stopped) timer = setTimeout(poll, 15000)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })
</script>

{#snippet places(sources: Sources)}
  {#if sources.nearby.length}
    <small>{t.nearby}: {sources.nearby.map(o => `${o.name} (${distance(o.distance)})`).join(', ')}</small>
  {/if}
  {#if sources.mined.length}
    <small>{t.mined}: {sources.mined.map(m => `${m.system} (${num(m.units)})`).join(', ')}</small>
  {/if}
  {#if sources.seen.length}
    <small>{t.seen}: {sources.seen.map(s => [s.system, s.location].filter(Boolean).join(' · ') || when(s.ts)).join(', ')}</small>
  {/if}
{/snippet}

{#snippet node(n: Node)}
  <li>
    <strong class:warning={!!n.missing}>{n.name}</strong>
    <span>{t.need} {num(n.need)}{n.unit === 'kg' ? ' kg' : ''} · {t.have} {num(n.have)}{#if n.missing} · {t.missing} {num(n.missing)}{/if}</span>
    {#if n.any_of}<small>{t.anyOf}: {n.any_of.join(', ')}{#if n.using} · {t.using} {n.using}{/if}</small>{/if}
    {#if n.sources}{@render places(n.sources)}{/if}
    {#if n.via}
      <small>{n.via.kind} «{n.via.recipe}»{n.via.facility ? ` @ ${n.via.facility}` : ''} × {n.via.runs} {t.runs}
        {#if n.via.alternatives.length}· {t.also} {n.via.alternatives.join(', ')}{/if}</small>
      <ul>{#each n.via.inputs as child}{@render node(child)}{/each}</ul>
    {/if}
  </li>
{/snippet}

{#if failed}<p class="warning" role="alert">{t.failed}</p>{/if}

<h3>{t.find}</h3>
<form onsubmit={event => { event.preventDefault(); void search() }}>
  <label>{t.item}<input type="search" bind:value={query}></label>
  <label class="short">{t.quantity}<input type="number" min="1" bind:value={quantity}></label>
  <button type="submit" disabled={searching || !query.trim()}>{searching ? t.searching : t.search}</button>
</form>
{#if found}
  {#if found.reason}<p class="warning">{t.game}: {found.reason}</p>{/if}
  {#if found.matches.length}
    <p>{t.several}</p>
    <div class="chips">
      {#each found.matches as name}<button type="button" onclick={() => search(name)}>{name}</button>{/each}
    </div>
  {:else if !found.item}
    <p>{t.none}</p>
  {:else if found.tree}
    <ul class="tree">{@render node(found.tree)}</ul>
    {#if found.missing?.length}
      <p><b>{t.missingTotal}:</b> {found.missing.map(m => `${m.name} ${num(m.quantity)}${m.unit === 'kg' ? ' kg' : ''}`).join(', ')}</p>
    {:else if found.tree.via}
      <p>{t.nothingMissing}</p>
    {:else if !Object.values(found.tree.sources ?? {}).some(list => list.length)}
      <p>{t.noSource}</p>
    {/if}
  {/if}
{/if}

{#if data}
  {#if !data.logs}<p class="warning">{t.noLogs}</p>{/if}
  <label>{t.period}
    <select bind:value={days}>
      <option value={1}>{t.day}</option><option value={7}>{t.week}</option>
      <option value={30}>{t.month}</option><option value={0}>{t.all}</option>
    </select>
  </label>

  <details open>
    <summary>{t.mining}</summary>
    {#if data.mining.length}
      <p>{num(data.mining_units)} {t.units} · {num(data.mining_minutes)} {t.minutes}
        {#if data.units_per_hour}· {num(data.units_per_hour)} {t.perHour}{/if}</p>
      <ul>
        {#each data.mining as ore}
          <li>
            <strong>{ore.ore}</strong> <span>{num(ore.units)} · {ore.cycles} {t.cycles}</span>
            <small>{Object.keys(ore.systems).join(', ')} · {when(ore.last)}</small>
          </li>
        {/each}
      </ul>
    {:else}<p>{t.noMining}</p>{/if}
  </details>

  <details>
    <summary>{t.combat}</summary>
    {#if data.combat.foes.length}
      <p>{t.dealt} {num(data.combat.dealt)} · {t.taken} {num(data.combat.received)} · {num(data.combat.misses_taken)} {t.misses}</p>
      <table>
        <thead><tr><th>{t.target}</th><th>{t.dealt}</th><th>{t.taken}</th></tr></thead>
        <tbody>
          {#each data.combat.foes as foe}
            <tr>
              <td>{foe.name}</td>
              <td>{num(foe.dealt)} <small>{foe.hits_dealt} {t.hits}</small></td>
              <td>{num(foe.received)} <small>{foe.hits_taken} {t.hits}, {foe.misses_taken} {t.misses}</small></td>
            </tr>
          {/each}
        </tbody>
      </table>
    {:else}<p>{t.noCombat}</p>{/if}
  </details>

  <details>
    <summary>{t.systems} ({data.systems.length})</summary>
    {#if data.systems.length}
      <ul>
        {#each data.systems as system}
          <li>
            <strong>{system.system}</strong> <span>{system.visits} {t.visits} · {when(system.last)}</span>
            {#if system.ores}<small>{system.ores.join(', ')}</small>{/if}
          </li>
        {/each}
      </ul>
    {:else}<p>{t.noSystems}</p>{/if}
  </details>

  <details>
    <summary>{t.places} ({data.places.length})</summary>
    {#if data.places.length}
      <ul>
        {#each data.places as place}
          <li>
            <strong>{place.type_name ?? place.location ?? '—'}</strong>
            <span>{[place.system, place.location].filter(Boolean).join(' · ')}</span>
            <small>{when(place.ts)}</small>
          </li>
        {/each}
      </ul>
    {:else}<p>{t.noPlaces}</p>{/if}
  </details>
{/if}

<style>
  h3, p { margin:0 }
  form { display:flex; flex-wrap:wrap; gap:8px; align-items:flex-end }
  label { display:flex; flex-direction:column; gap:4px; font-size:12px; color:var(--muted) }
  form label { flex:1; min-width:120px; display:flex; flex-direction:column; align-items:stretch }
  form label.short { flex:0; min-width:80px }
  input, select { min-height:34px; width:100%; box-sizing:border-box }
  input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:4px 8px }
  .chips { display:flex; flex-wrap:wrap; gap:6px }
  ul { list-style:none; margin:0; padding:0 }
  ul ul { padding-left:12px; border-left:1px solid var(--rule) }
  li { padding:4px 0; font-size:13px }
  li span { color:var(--muted); margin-left:6px }
  small { display:block; color:var(--muted); font-size:12px }
  table { width:100%; border-collapse:collapse; font-size:13px }
  th, td { text-align:left; vertical-align:top; padding:4px 8px 4px 0; border-bottom:1px solid var(--rule) }
</style>
