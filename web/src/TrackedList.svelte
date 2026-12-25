<script lang="ts">
  import { readTracked, toQueue, type Tracked } from './craft'
  import type { Automation } from './automation'
  import { visible } from './core'
  import { tr } from './i18n'
  import SchemaCard from './SchemaCard.svelte'

  let { auto, send, compact = false, makes = $bindable([]) }: {
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
    compact?: boolean
    makes?: string[]
  } = $props()

  const STORE = 'quartermaster.tracked.amounts'
  function saved(): Record<number, number> {
    try { return JSON.parse(localStorage.getItem(STORE) ?? '{}') } catch { return {} }
  }
  let amounts = $state.raw(saved())
  let tracked = $state.raw<Tracked>()
  let failed = $state(false)

  async function load(fresh = false) {
    try {
      tracked = await readTracked(amounts, fresh)
      if (tracked.makes.length) makes = tracked.makes
      failed = false
    } catch {
      failed = true
    }
  }

  $effect(() => {
    if (!$visible) return
    void amounts
    let stopped = false
    let timer: number
    const loop = async () => {
      await load()
      if (!stopped) timer = window.setTimeout(loop, 5000)
    }
    void loop()
    return () => { stopped = true; clearTimeout(timer) }
  })

  function setQuantity(id: number, value: number) {
    amounts = { ...amounts, [id]: value }
    localStorage.setItem(STORE, JSON.stringify(amounts))
  }

  let pending = $derived(auto ? toQueue(tracked?.schemas ?? [], auto.jobs, amounts) : [])
  let short = $derived(tracked?.schemas.some(s => s.state === 'missing' && pending.some(p => p.item === s.name)))
  let sending = $state(false)
  async function makeAll() {
    sending = true
    try { await send({ queue_add: pending, queue: true }) } finally { sending = false }
  }

  let time = $derived(tracked?.saved_at?.slice(11, 16))
</script>

{#if failed}
  <p class="warning" role="alert">{$tr('Sem contato com o Quartermaster. Tentando de novo…', 'Lost contact with Quartermaster. Retrying…')}</p>
{:else if !tracked}
  <p role="status">{$tr('Lendo…', 'Reading…')}</p>
{:else if tracked.reason === 'no_settings'}
  <p>{$tr('Não achei as configurações salvas do jogo neste computador.', 'The game settings were not found on this computer.')}</p>
{:else if !tracked.available}
  <p class="warning">{$tr('O jogo não respondeu sobre as fábricas ou a carga. Tentando de novo…', 'The game did not answer about facilities or cargo. Retrying…')}</p>
{:else if !tracked.schemas.length}
  <p>{$tr('Nenhum Schema marcado. No jogo, abra Digital Chemistry e clique em Track no que você quer fazer: ele aparece aqui.', 'No tracked Schema. In the game, open Digital Chemistry and press Track on what you want to make: it shows up here.')}</p>
{/if}
{#if tracked?.available && pending.length}
  <div class="all">
    <button type="button" disabled={sending} onclick={makeAll}>{$tr('Fabricar todos', 'Make all')} ({pending.length})</button>
    {#if short}<span>{$tr('O que está sem material espera na fila até você trazer.', 'Items short of material wait in the queue until you bring it.')}</span>{/if}
  </div>
{/if}
{#each tracked?.schemas ?? [] as schema (schema.recipe_id)}
  <SchemaCard {schema} {auto} {send} {compact} reading={tracked?.reading}
    quantity={amounts[schema.recipe_id] ?? 1} setQuantity={value => setQuantity(schema.recipe_id, value)} />
{/each}
{#if tracked?.blueprints}
  <p>{tracked.blueprints} {$tr('blueprint(s) marcado(s): ainda não sei calcular esses.', 'tracked blueprint(s): these cannot be worked out yet.')}</p>
{/if}
{#if tracked?.error}<p class="warning">{$tr('Falha ao ler receitas', 'Could not read recipes')}: {tracked.error}</p>{/if}
{#if tracked?.available}
  <div class="foot">
    <span>{time ? `${$tr('Marcações salvas pelo jogo às', 'Marks saved by the game at')} ${time}` : ''}</span>
    <button type="button" disabled={tracked.reading} onclick={() => load(true)}
      title={$tr('Leva uns 20 segundos e o jogo responde devagar enquanto isso', 'Takes about 20 seconds and slows the game meanwhile')}>
      {tracked.reading ? $tr('Lendo receitas…', 'Reading recipes…') : $tr('Reler receitas', 'Reread recipes')}
    </button>
  </div>
{/if}

<style>
  p { margin:0; color:var(--muted); font-size:12px; line-height:1.6 }
  .warning { color:var(--warning) }
  .all { display:flex; flex-wrap:wrap; align-items:center; gap:6px 12px; color:var(--muted); font-size:12px }
  .all button { color:var(--canvas); background:var(--signal); border-color:var(--signal); font-weight:600; padding-inline:18px }
  .all button:hover { color:var(--canvas); background:var(--ink) }
  .all button:disabled { opacity:.45; cursor:default }
  .foot { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:4px 12px; color:var(--muted); font-size:12px }
  .foot button { border:0; background:none; color:var(--muted); font-size:12px; text-decoration:underline; padding:4px 0 }
  .foot button:hover { color:var(--signal) }
</style>
