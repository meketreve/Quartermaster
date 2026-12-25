<script lang="ts">
  // The ship's processors and printers: what they do now, and starting one by hand.
  import { duration } from './craft'
  import { lineText, recipesOf, type IndustryModule, type Recipe } from './industry'
  import { t, tr } from './i18n'

  let { modules, compact = false }: { modules: IndustryModule[]; compact?: boolean } = $props()

  let busy = $state('')
  let notice = $state('')
  let failed = $state(false)
  let shownFor = $state<number | null>(null)
  let recipes = $state.raw<Recipe[]>([])
  let loading = $state(false)
  let problem = $state('')
  let query = $state('')
  let pick = $state('')
  let runs = $state(1)
  let listed = $derived(recipes.filter(r => (r.name ?? '').toLowerCase().includes(query.trim().toLowerCase())))
  let selected = $derived(recipes.find(r => String(r.recipe_id) === pick))

  const doing = (module: IndustryModule) => {
    const job = module.job
    if (!job) return module.online === false ? $tr('desligada', 'offline') : $tr('parada', 'idle')
    if (job.state === 'ready') return $tr('pronto para coletar', 'ready to collect')
    if (job.state === 'paused') return $tr('pausado', 'paused')
    return job.seconds_left == null ? $tr('trabalhando', 'working') : `${$tr('faltam', 'left')} ${duration(Math.max(0, job.seconds_left))}`
  }

  async function showRecipes(id: number) {
    if (shownFor === id) { shownFor = null; return }
    shownFor = id
    recipes = []
    problem = pick = query = ''
    loading = true
    try {
      const reply = await fetch(`/api/industry/recipes?module_id=${id}`, { signal: AbortSignal.timeout(25000) })
      const result = (await reply.json()).commands?.list_recipes
      if (!result?.ok) throw Error()
      recipes = recipesOf(result)
      const first = recipes.find(r => (r.runs_covered ?? 0) > 0) ?? recipes[0]
      if (first?.recipe_id != null) pick = String(first.recipe_id)
    } catch {
      problem = $tr('Não deu para ler as receitas. Tente de novo.', 'Could not read the recipes. Try again.')
    } finally {
      loading = false
    }
  }

  async function act(command: string, body: Record<string, unknown>, question: string) {
    if (!confirm(question)) return
    busy = command
    notice = $tr('Enviado. O jogo pode levar meio minuto para responder…', 'Sent. The game may take half a minute to answer…')
    failed = false
    try {
      const reply = await fetch('/api/industry/action', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'industry' },
        body: JSON.stringify({ command, confirm: true, ...body }),
        signal: AbortSignal.timeout(70000),
      })
      const out = await reply.json().catch(() => ({}))
      failed = !(out?.ok && out?.result?.ok)
      notice = failed ? `${$tr('Não deu certo', 'It did not work')}: ${out?.result?.error ?? out?.error ?? reply.status}` : $tr('Feito.', 'Done.')
      if (!failed && command === 'start_job') shownFor = null
    } catch {
      failed = true
      notice = $tr('Sem resposta. Pode ter sido feito: confira antes de repetir.', 'No answer. It may have been done: check before repeating.')
    } finally {
      busy = ''
    }
  }
</script>

{#if notice}<p class:warning={failed} class="notice" role="status">{notice}</p>{/if}
{#each modules as module (module.module_id)}
  {@const id = Number(module.module_id)}
  <article>
    <div class="line">
      <span class="name"><b>{module.name ?? id}</b><small class:signal={!!module.job}>{module.job?.recipe ?? module.job?.name ?? ''}{module.job ? ' · ' : ''}{doing(module)}</small></span>
      {#if module.job?.state === 'ready'}
        <button disabled={!!busy} onclick={() => act('collect_output', { module_id: id }, `${$tr('Coletar o que ficou pronto em', 'Collect the output of')} ${module.name}?`)}>{$t('collect')}</button>
      {:else if module.job}
        <button disabled={!!busy} onclick={() => act('stop_job', { module_id: id }, `${$tr('Parar o trabalho em', 'Stop the job on')} ${module.name}?`)}>{$tr('Parar', 'Stop')}</button>
      {:else if !compact && module.online !== false}
        <button aria-expanded={shownFor === id} onclick={() => showRecipes(id)}>{shownFor === id ? $tr('Fechar', 'Close') : $tr('Escolher receita', 'Pick a recipe')}</button>
      {/if}
    </div>
    {#if shownFor === id && !module.job}
      {#if loading}<p role="status">{$tr('Lendo as receitas…', 'Reading the recipes…')}</p>
      {:else if problem}<p class="warning">{problem}</p>
      {:else}
        <div class="form">
          <label>{$t('searchRecipe')}<input bind:value={query} /></label>
          <label class="wide">{$t('recipe')}
            <select bind:value={pick}>
              {#each listed as r (r.recipe_id)}
                <option value={String(r.recipe_id)}>{r.name} ({$tr('dá', 'can do')} {r.runs_covered ?? 0})</option>
              {/each}
            </select>
          </label>
          <label class="runs">{$t('runs')}<input type="number" min="1" max="50" bind:value={runs} /></label>
          <button disabled={!!busy || !selected || !selected.runs_covered || !(runs >= 1 && runs <= 50)}
            onclick={() => act('start_job', { module_id: id, recipe_id: Number(pick), runs: Math.round(runs) }, `${$tr('Iniciar', 'Start')} ${selected?.name} x${runs}?`)}>{$t('startJob')}</button>
        </div>
        {#if selected}
          <p>{$tr('Entra', 'In')}: {selected.inputs?.map(lineText).join('; ') || '—'}</p>
          <p>{$tr('Sai', 'Out')}: {selected.outputs?.map(lineText).join('; ') || '—'}</p>
        {/if}
      {/if}
    {/if}
  </article>
{:else}
  <p>{$tr('Nenhuma fábrica encontrada nesta nave.', 'No facility found on this ship.')}</p>
{/each}

<style>
  article { display:flex; flex-direction:column; gap:10px; padding:8px 0; border-bottom:1px solid var(--rule) }
  article:last-child { border-bottom:0 }
  .line { display:flex; align-items:center; gap:12px }
  .name { flex:1; min-width:0; display:flex; flex-direction:column; color:var(--ink); font-size:13px }
  small { color:var(--muted); font-size:12px }
  small.signal, .notice { color:var(--signal) }
  p { margin:0; font-size:12px; color:var(--muted) }
  .form { display:flex; flex-wrap:wrap; align-items:flex-end; gap:10px }
  label { display:flex; flex-direction:column; gap:4px; font-size:12px; color:var(--muted); min-width:0 }
  .wide { flex:1 1 240px }
  .runs input { width:84px }
  input, select { width:100%; min-height:38px; font:inherit; font-size:13px; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px }
  button:disabled { opacity:.5; cursor:default }
  p.warning { color:var(--warning) }
</style>
