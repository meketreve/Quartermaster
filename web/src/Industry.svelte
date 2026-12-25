<script lang="ts">
  import Automation from './Automation.svelte'
  import { readAutomation, setAutomation, type Automation as Automations } from './automation'
  import { amount } from './craft'
  import CraftQueue from './CraftQueue.svelte'
  import { visible, Workspace } from './core'
  import Facilities from './Facilities.svelte'
  import { cargoSummary, modulesOf, type IndustryResponse } from './industry'
  import { lang, t, tr } from './i18n'
  import ModulesPanel from './ModulesPanel.svelte'
  import PlanItem from './PlanItem.svelte'
  import { record } from './recorder'
  import ResourceLog from './ResourceLog.svelte'
  import TrackedList from './TrackedList.svelte'

  let auto = $state.raw<Automations>()
  let data = $state.raw<IndustryResponse>()
  let offline = $state(false)
  let problem = $state('')
  let makes = $state.raw<string[]>([])
  let cargoQuery = $state('')
  let autoRecord = $state(localStorage.getItem('quartermaster.industry.autorecord') === 'on')
  $effect(() => localStorage.setItem('quartermaster.industry.autorecord', autoRecord ? 'on' : 'off'))

  let industry = $derived(data?.commands?.list_industry)
  let cargo = $derived(data?.commands?.list_cargo)
  let modules = $derived(modulesOf(industry))
  let working = $derived(modules.filter(m => m.job).length)
  // One line per item: the game reports each stack separately.
  let holdings = $derived.by(() => {
    const total = new Map<string, number>()
    for (const item of cargoSummary(cargo).items) {
      const name = item.name ?? item.type ?? '—'
      total.set(name, (total.get(name) ?? 0) + (item.quantity ?? 0))
    }
    const wanted = cargoQuery.trim().toLowerCase()
    return [...total].filter(([name]) => name.toLowerCase().includes(wanted)).sort(([a], [b]) => a.localeCompare(b))
  })
  let free = $derived.by(() => {
    const holds = (cargo?.result as { containers?: { free?: number }[] } | undefined)?.containers
    return holds ? holds.reduce((sum, hold) => sum + Math.max(0, hold.free ?? 0), 0) : null
  })
  let running = $derived(auto ? (['cycle', 'mine', 'collect', 'refine', 'stock', 'queue', 'care', 'refuel', 'repair'] as const).filter(k => auto!.enabled[k]).length : null)
  let alarmLabel = $derived({
    off: $tr('desligado', 'off'), clear: $tr('livre', 'clear'), alert: $tr('ALERTA', 'ALERT'), unknown: $tr('sem leitura', 'no reading'),
  }[auto?.alarm.state ?? 'off'])

  $effect(() => {
    if (!$visible) return
    let stopped = false
    let timer: number
    async function poll() {
      const [facilities, automations] = await Promise.allSettled([
        fetch('/api/industry', { signal: AbortSignal.timeout(8000) }).then(r => r.ok ? r.json() : Promise.reject(Error())),
        readAutomation(),
      ])
      if (stopped) return
      offline = facilities.status === 'rejected'
      if (facilities.status === 'fulfilled') data = facilities.value
      auto = automations.status === 'fulfilled' ? automations.value : undefined
      if (autoRecord) void record()
      timer = window.setTimeout(poll, 3000)
    }
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })

  async function send(change: Record<string, unknown>) {
    try {
      auto = await setAutomation(change)
      problem = ''
    } catch {
      problem = $tr('Não deu para salvar a mudança. Tente de novo.', 'Could not save the change. Try again.')
    }
  }

  let names = $derived({
    automations: $tr('Automações', 'Automations'),
    cargo: $tr('Carga', 'Cargo'),
    modules: $tr('Módulos', 'Modules'),
    log: $tr('Registro', 'Log'),
  })
</script>

{#key $lang}
<Workspace label={$t('industry')} panels={Object.values(names)}>
  {#snippet children()}
    <div class="monitor scroll">
      {#if offline}<p class="warning" role="alert">{$tr('Sem contato com o Quartermaster. Tentando de novo…', 'Lost contact with Quartermaster. Retrying…')}</p>{/if}
      {#if data && !data.available}<p class="warning" role="alert">{data.reason}</p>{/if}
      {#if problem}<p class="warning" role="alert">{problem}</p>{/if}

      <section aria-labelledby="tracked">
        <h2 id="tracked">{$tr('Marcados no jogo', 'Tracked in the game')}</h2>
        <TrackedList {auto} {send} bind:makes />
      </section>

      <CraftQueue {auto} {send} open />

      <section aria-labelledby="facilities">
        <h2 id="facilities">{$tr('Fábricas', 'Facilities')}</h2>
        {#if industry?.ok}<Facilities {modules} />
        {:else}<p role="status">{data ? $t('noData') : $tr('Lendo…', 'Reading…')}</p>{/if}
      </section>

      <section aria-labelledby="plan">
        <h2 id="plan">{$tr('Planejar outro item', 'Plan another item')}</h2>
        <PlanItem {auto} {send} {makes} />
      </section>
    </div>
  {/snippet}

  {#snippet readings(open)}
    <button onclick={() => open(names.cargo)}>{$tr('Livre', 'Free')} <b>{free === null ? '—' : `${free.toFixed(0)} m³`}</b></button>
    <button class="extra" onclick={() => open(names.automations)}>{$tr('Fábricas', 'Facilities')} <b>{industry?.ok ? `${working}/${modules.length}` : '—'}</b></button>
    <button class="extra" onclick={() => open(names.automations)}>{$tr('Ligadas', 'On')} <b>{running ?? '—'}</b></button>
    <button class:warning={auto?.alarm.state === 'alert' || auto?.alarm.state === 'unknown'} onclick={() => open(names.automations)}>{$tr('Alarme', 'Alarm')} <b>{auto ? alarmLabel : '—'}</b></button>
  {/snippet}

  {#snippet details(panel)}
    <div class="panel scroll">
      {#if panel === names.automations}<Automation />
      {:else if panel === names.cargo}
        <label class="field">{$tr('Buscar item', 'Find item')} <input bind:value={cargoQuery} /></label>
        {#each holdings as [name, quantity] (name)}
          <div class="holding"><span>{name}</span><strong>{amount(quantity, '', $lang)}</strong></div>
        {:else}
          <p>{cargo?.ok ? $tr('Nada encontrado.', 'Nothing found.') : $t('noData')}</p>
        {/each}
      {:else if panel === names.modules}<ModulesPanel />
      {:else}<ResourceLog {cargo} bind:autoRecord />{/if}
    </div>
  {/snippet}
</Workspace>
{/key}

<style>
  .monitor { display:flex; flex-direction:column; gap:22px; width:100%; max-width:900px; margin:0 auto; padding:var(--inset); font-size:13px }
  .monitor > :global(*) { flex-shrink:0 }
  section { display:flex; flex-direction:column; gap:10px }
  h2 { font-size:15px }
  p { margin:0; font-size:12px; color:var(--muted) }
  .warning { color:var(--warning) }
  @media(max-width:480px) { .extra { display:none } }
  .panel { flex:1; min-height:0; padding:4px 14px 16px; font-size:12px; color:var(--muted) }
  .field { display:flex; flex-direction:column; gap:4px; color:var(--ink) }
  .field input { min-height:38px; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px }
  .holding { display:flex; justify-content:space-between; gap:12px; padding:6px 0; border-bottom:1px solid var(--rule) }
  .holding strong { color:var(--ink); font-weight:500 }
</style>
