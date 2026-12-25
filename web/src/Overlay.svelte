<script lang="ts">
  // Compact always-on-top window: a launcher bar and one open panel.
  // `quartermaster overlay` reads the window title to size and fade the window.
  import CargoLimit from './CargoLimit.svelte'
  import StockRules from './StockRules.svelte'
  import { readAtlas, RESOURCES, type Atlas, type System } from './atlas'
  import { readAutomation, setAutomation, type Automation, type Switch } from './automation'
  import { lang, LANGS, said } from './i18n'
  import { modulesOf, type IndustryResponse } from './industry'
  import CraftQueue from './CraftQueue.svelte'
  import Facilities from './Facilities.svelte'
  import Fold from './Fold.svelte'
  import Guide from './Guide.svelte'
  import Refuel from './Refuel.svelte'
  import Repair from './Repair.svelte'
  import Glyph from './Glyph.svelte'
  import TrackedList from './TrackedList.svelte'
  import { range } from './core'

  const text = {
    pt: {
      craft: 'Fabricar', mining: 'Minerar', alarm: 'Alarme', here: 'Sistema', notes: 'Notas', settings: 'Ajustes', tracked: 'Marcados no jogo', facilities: 'Fábricas', cargo: 'Carga', on: 'ligadas', none: 'nada ligado', queued: 'Fila',
      mine: 'Auto-mine', collect: 'Coletar pedaços', free: 'Livre na carga', guide: 'Linha até o alvo',
      refine: 'Auto-refino', stock: 'Estoque mínimo', idle: 'Ocioso', nojobs: 'Sem dados de indústria.',
      armed: 'Alarme de proximidade', stop: 'Parar mineração com ameaça', lines: 'Linha vermelha até a ameaça', radius: 'Raio (km)',
      off: 'Desligado', clear: 'Área limpa', alert: 'Ameaça!', unknown: 'Sem leitura do overview',
      attacking_me: 'atacando você', targeted_by: 'mirando em você',
      refresh: 'Atualizar', reading: 'Lendo…', unread: 'Atlas ainda não lido.', resources: 'Recursos',
      potential: 'Potencial', infestation: 'Infestação', neighbors: 'A 1 salto', unvisited: 'não visitado',
      notesHint: 'Anote aqui. Fica salvo neste computador.', bookmark: 'Marcar sistema atual',
      opacity: 'Opacidade', through: 'Cliques atravessam (Ctrl+Alt+O alterna)', gameOnly: 'Só sobre o jogo ou o overlay', language: 'Idioma', unavailable: 'Sem contato com o host.',
      Metallic: 'Metálicos', Volatile: 'Voláteis', Sulfide: 'Sulfetos', Silicate: 'Silicatos', Carbonaceous: 'Carbonáceos',
    },
    en: {
      craft: 'Make', mining: 'Mine', alarm: 'Alarm', here: 'System', notes: 'Notes', settings: 'Settings', tracked: 'Tracked in the game', facilities: 'Facilities', cargo: 'Cargo', on: 'on', none: 'nothing on', queued: 'Queue',
      mine: 'Auto-mine', collect: 'Collect chunks', free: 'Cargo free', guide: 'Line to a target',
      refine: 'Auto-refine', stock: 'Minimum stock', idle: 'Idle', nojobs: 'No industry data.',
      armed: 'Proximity alarm', stop: 'Stop mining on a threat', lines: 'Red line to the threat', radius: 'Radius (km)',
      off: 'Off', clear: 'All clear', alert: 'Threat!', unknown: 'No overview reading',
      attacking_me: 'attacking you', targeted_by: 'targeting you',
      refresh: 'Refresh', reading: 'Reading…', unread: 'Atlas not read yet.', resources: 'Resources',
      potential: 'Potential', infestation: 'Infestation', neighbors: '1 jump away', unvisited: 'not visited',
      notesHint: 'Write here. Saved on this computer.', bookmark: 'Bookmark this system',
      opacity: 'Opacity', through: 'Click-through (Ctrl+Alt+O toggles)', gameOnly: 'Only over the game or the overlay', language: 'Language', unavailable: 'Lost contact with the host.',
      Metallic: 'Metallic', Volatile: 'Volatile', Sulfide: 'Sulfide', Silicate: 'Silicate', Carbonaceous: 'Carbonaceous',
    },
  }
  let t = $derived(text[$lang === 'en' ? 'en' : 'pt'])

  const tabs = ['craft', 'mining', 'alarm', 'here', 'notes', 'settings'] as const
  type Tab = (typeof tabs)[number]
  const icons = { craft: 'factory', mining: 'pick', alarm: 'bell', here: 'pin', notes: 'note', settings: 'gear' } as const
  // An empty string means the pilot left it collapsed.
  const saved = localStorage.getItem('quartermaster.overlay.tab')
  let tab = $state<Tab | null>(saved === null ? 'craft' : tabs.find(t => t === (saved === 'industry' ? 'craft' : saved)) ?? null)
  let notes = $state(localStorage.getItem('quartermaster.overlay.notes') ?? '')
  // Window options, read by `quartermaster overlay` from the title.
  let through = $state(localStorage.getItem('quartermaster.overlay.through') === '1')
  let gameOnly = $state(localStorage.getItem('quartermaster.overlay.gameOnly') === '1')
  let auto = $state.raw<Automation | null>(null)
  let industry = $state.raw<IndustryResponse>()
  let atlas = $state.raw<Atlas | null>(null)
  let lost = $state(false)
  // Saved by the host, so the web settings panel changes it too.
  let opacity = $derived(auto?.overlay_opacity ?? 92)

  let modules = $derived(modulesOf(industry?.commands?.list_industry))
  let cargo = $derived(industry?.commands?.list_cargo)
  let free = $derived.by(() => {
    const holds = (cargo?.result as { containers?: { free?: number }[] } | undefined)?.containers
    return holds ? holds.reduce((sum, hold) => sum + Math.max(0, hold.free ?? 0), 0) : null
  })
  let here = $derived(atlas?.systems.find(s => s.id === atlas?.here?.id))
  let neighbors = $derived((atlas?.systems ?? []).filter(s => s.stargate_jumps === 1).slice(0, 8))

  async function json<T>(url: string): Promise<T> {
    const reply = await fetch(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(8000) })
    if (!reply.ok) throw Error(`HTTP ${reply.status}`)
    return reply.json()
  }

  async function poll(open: Tab | null) {
    try {
      auto = await readAutomation()
      if (open === 'mining' || open === 'craft') industry = await json<IndustryResponse>('/api/industry')
      if (open === 'here') atlas = await readAtlas()
      lost = false
    } catch {
      lost = true
    }
  }

  $effect(() => {
    const open = tab
    let stopped = false
    let timer: number
    const loop = async () => {
      await poll(open)
      if (!stopped) timer = window.setTimeout(loop, 3000)
    }
    void loop()
    return () => { stopped = true; clearTimeout(timer) }
  })

  // The launcher grows or shrinks the window to the open panel.
  let height = $state(innerHeight)
  $effect(() => {
    const frame = Math.max(0, outerHeight - height)
    const wanted = Math.round((tab ? 580 : 86) + frame)
    // Invisible in the title bar: 20 zero-width bits of options, height and opacity.
    const flags = (gameOnly ? 2 : 0) + (through ? 1 : 0)
    const bits = (flags * 2 ** 18 + wanted * 128 + opacity).toString(2).padStart(20, '0')
    document.title = 'Quartermaster overlay\u2063' + bits.replace(/0/g, '\u200b').replace(/1/g, '\u200c')
  })
  $effect(() => {
    localStorage.setItem('quartermaster.overlay.tab', tab ?? '')
    localStorage.setItem('quartermaster.overlay.notes', notes)
    localStorage.setItem('quartermaster.overlay.through', through ? '1' : '')
    localStorage.setItem('quartermaster.overlay.gameOnly', gameOnly ? '1' : '')
  })

  async function change(body: Record<string, unknown>) {
    try {
      auto = await setAutomation(body)
    } catch {
      lost = true
    }
  }

  function toggle(name: Switch, input: HTMLInputElement) {
    void change({ [name]: input.checked })
  }

  function bookmark() {
    if (!atlas?.here) return
    notes = `${new Date().toLocaleString()} · ${atlas.here.name}\n${notes}`
  }

  async function open(name: Tab) {
    tab = tab === name ? null : name
    // Bookmarking needs the current system even before "From here" was opened.
    if (tab === 'notes' && !atlas) atlas = await readAtlas().catch(() => null)
  }

  // Only what the host already knows: the closed overlay asks the game nothing.
  let active = $derived(auto ? (['cycle', 'mine', 'collect', 'refine', 'stock', 'queue', 'care', 'refuel', 'repair'] as const).filter(k => auto!.enabled[k]).length : 0)
  let making = $derived(auto?.enabled.queue ? auto.jobs.find(j => !j.done && !j.paused) : undefined)

  const best = (system: System) => Object.entries(system.details?.composition ?? {})
    .sort((a, b) => (b[1] ?? 0) - (a[1] ?? 0))[0]
  const name = (resource: string) => (t as Record<string, string>)[resource] ?? resource
  const percent = (value: number | undefined) =>
    value === undefined ? '—' : `${(value * 100).toFixed(value < 0.1 ? 1 : 0)}%`
</script>

<svelte:window bind:innerHeight={height} />

{#snippet toggler(key: Switch, label: string)}
  <label class="toggle">{label}
    <input type="checkbox" role="switch" checked={auto?.enabled[key] ?? false} disabled={!auto}
      onchange={event => toggle(key, event.currentTarget)}>
  </label>
{/snippet}

<div class="overlay">
  <nav aria-label="Overlay">
    {#each tabs as item (item)}
      <button aria-pressed={tab === item} class:danger={item === 'alarm' && auto?.alarm.state === 'alert'}
        onclick={() => open(item)}><Glyph name={icons[item]} />{t[item]}</button>
    {/each}
  </nav>
  <div class="now">
    <button class:alert={auto?.alarm.state === 'alert' || auto?.alarm.state === 'unknown'} class:good={auto?.alarm.state === 'clear'}
      onclick={() => tab = 'alarm'}>{lost ? t.unavailable : `${t.alarm}: ${t[auto?.alarm.state ?? 'off']}`}</button>
    <button class="wide" class:good={!!making || active > 0} onclick={() => tab = making ? 'craft' : 'mining'}>
      {making ? `${making.item} ${Math.min(making.ordered, making.quantity)}/${making.quantity}` : active ? `${active} ${t.on}` : t.none}
    </button>
    {#if active && auto?.cargo_fill != null}<span>{t.cargo} {Math.round(auto.cargo_fill)}%</span>{/if}
  </div>

  {#if tab}
    <section class="scroll">
      {#if lost}<p class="warning" role="alert">{t.unavailable}</p>{/if}

      {#if tab === 'craft'}
        <h3>{t.tracked}</h3>
        <TrackedList {auto} send={change} compact />
        <CraftQueue {auto} send={change} />
        <Fold title={t.refine} note={$said(auto?.messages.refine)} on={auto?.enabled.refine} change={refine => change({ refine })}>
          <CargoLimit feature="refine" limits={auto?.cargo_limit} send={change} />
        </Fold>
        <Fold title={t.stock} note={$said(auto?.messages.stock)} on={auto?.enabled.stock} change={stock => change({ stock })}>
          {#if auto}<StockRules {auto} send={change} />{/if}
          <CargoLimit feature="stock" limits={auto?.cargo_limit} send={change} />
        </Fold>
        <h3>{t.facilities}</h3>
        {#if industry?.commands?.list_industry?.ok}<Facilities {modules} compact />{:else}<p>{t.nojobs}</p>{/if}

      {:else if tab === 'mining'}
        <Fold title={t.mine} note={auto?.messages.mine} on={auto?.enabled.mine} change={mine => change({ mine })}>
          <CargoLimit feature="mine" limits={auto?.cargo_limit} send={change} />
        </Fold>
        <Fold title={t.collect} note={auto?.messages.collect} on={auto?.enabled.collect} change={collect => change({ collect })}>
          <CargoLimit feature="collect" limits={auto?.cargo_limit} send={change} />
        </Fold>
        <Refuel {auto} send={change} />
        <Repair {auto} send={change} />
        <p>{t.free}: <b>{free === null ? '—' : `${free.toFixed(1)} m³`}</b></p>
        <h3>{t.guide}</h3>
        <Guide />

      {:else if tab === 'alarm'}
        {@render toggler('alarm', t.armed)}
        {@render toggler('stop_on_alarm', t.stop)}
        <label class="toggle">{t.lines}
          <input type="checkbox" role="switch" checked={auto?.alarm_lines ?? false} disabled={!auto}
            onchange={event => change({ alarm_lines: event.currentTarget.checked })}>
        </label>
        {#if auto?.messages.alarm_lines}<p class="warning">{$said(auto.messages.alarm_lines)}</p>{/if}
        <label class="field">{t.radius}
          <input type="number" min="0.1" step="1" value={(auto?.alarm_radius_m ?? 20000) / 1000}
            onchange={event => change({ alarm_radius_m: Math.round(Number(event.currentTarget.value) * 1000) })}>
        </label>
        <p class:warning={auto?.alarm.state === 'alert'} class="signal"><b>{t[auto?.alarm.state ?? 'off']}</b></p>
        {#each auto?.alarm.threats ?? [] as threat}
          <p class="row"><span>{threat.name}</span><b>{threat.why === 'near' ? range(threat.distance_m) : t[threat.why]}</b></p>
        {/each}

      {:else if tab === 'here'}
        <p class="row">
          <b>{atlas?.here?.name ?? '—'}</b>
          <button disabled={atlas?.reading} onclick={async () => atlas = await readAtlas(true).catch(() => atlas)}>
            {atlas?.reading ? t.reading : t.refresh}
          </button>
        </p>
        {#if here?.details}
          <p>{t.potential} {here.details.potential ?? '—'}/5 · {t.infestation} {here.details.infestation ?? '—'}/6</p>
          <h3>{t.resources}</h3>
          {#each RESOURCES as resource}
            <p class="row"><span>{t[resource]}</span><b>{percent(here.details.composition[resource])}</b></p>
          {/each}
        {:else}<p>{t.unread}</p>{/if}
        <h3>{t.neighbors}</h3>
        {#each neighbors as system (system.id)}
          {@const top = best(system)}
          <p class="row"><span>{system.name}</span><span>{top ? `${name(top[0])} ${percent(top[1])}` : t.unvisited}</span></p>
        {:else}<p>—</p>{/each}

      {:else if tab === 'notes'}
        <button onclick={bookmark} disabled={!atlas?.here}>{t.bookmark}</button>
        <textarea bind:value={notes} placeholder={t.notesHint}></textarea>

      {:else}
        <label class="field">{t.opacity} ({opacity}%)
          <input type="range" min="40" max="100" value={opacity}
            onchange={event => change({ overlay_opacity: Number(event.currentTarget.value) })}>
        </label>
        <label class="toggle">{t.through}
          <input type="checkbox" role="switch" bind:checked={through}>
        </label>
        <label class="toggle">{t.gameOnly}
          <input type="checkbox" role="switch" bind:checked={gameOnly}>
        </label>
        <p>{t.language}</p>
        <p class="row start">
          {#each LANGS as option}
            <button aria-pressed={$lang === option.id} onclick={() => lang.set(option.id)}>{option.label}</button>
          {/each}
        </p>
      {/if}
    </section>
  {/if}
</div>

<style>
  .overlay { height:100dvh; display:flex; flex-direction:column; background:var(--canvas); overflow:hidden }
  nav { display:flex; flex-shrink:0; border-bottom:1px solid var(--rule); background:var(--panel) }
  nav button { flex:1 1 0; min-width:0; min-height:50px; flex-direction:column; gap:3px; padding:4px 2px; border:0; border-radius:0; background:none; color:var(--muted); font-size:11px }
  .now { display:flex; flex-shrink:0; align-items:center; gap:4px; padding:0 8px; min-height:34px; font-size:12px; color:var(--muted); border-bottom:1px solid var(--rule) }
  .now button { min-height:30px; padding:2px 6px; border:0; background:none; color:inherit; font-size:12px; white-space:nowrap }
  .now .wide { flex:1; min-width:0; display:block; overflow:hidden; text-overflow:ellipsis }
  .now .good { color:var(--signal) }
  .now .alert { color:var(--warning) }
  nav button[aria-pressed=true] { color:var(--signal); background:var(--active); box-shadow:inset 0 -2px var(--signal) }
  nav button.danger { color:var(--warning); background:#3a2a0c }
  section { flex:1; padding:10px 12px; display:flex; flex-direction:column; gap:6px }
  section > * { flex-shrink:0 }
  p, h3 { margin:0 }
  h3 { font-size:13px; color:var(--ink); margin-top:8px }
  .row { display:flex; justify-content:space-between; align-items:center; gap:10px }
  .row.start { justify-content:flex-start }
  .row > :last-child { text-align:right }
  .toggle { justify-content:space-between; font-size:13px }
  .field { display:flex; flex-direction:column; gap:4px }
  input[type=number], textarea { font:inherit; color:var(--ink); background:var(--panel); border:1px solid var(--rule); padding:6px 8px }
  textarea { flex:1 0 260px; resize:none }
  button[aria-pressed=true] { border-color:var(--signal) }
  .signal { color:var(--signal) }
  .warning { color:var(--warning) }
</style>
