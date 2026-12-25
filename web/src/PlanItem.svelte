<script lang="ts">
  import { readPlan, whole, type Schema } from './craft'
  import type { Automation } from './automation'
  import { CRAFT_CATALOG } from './craftCatalog'
  import { visible } from './core'
  import { tr } from './i18n'
  import SchemaCard from './SchemaCard.svelte'

  let { auto, send, makes }: {
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
    makes: string[]
  } = $props()

  const listId = $props.id()
  let names = $derived(makes.length ? makes : CRAFT_CATALOG.map(c => c.name))
  let typed = $state('')
  let item = $state('')
  let quantity = $state(1)
  let schema = $state.raw<Schema | null>()
  let note = $state('')

  // Follows the cargo while an item is on screen.
  $effect(() => {
    if (!item || !$visible) return
    const [wanted, count] = [item, quantity]
    let stopped = false
    let timer: number
    const loop = async () => {
      try {
        const reply = await readPlan(wanted, count)
        if (stopped) return
        schema = reply.schema
        note = !reply.available ? $tr('O jogo não respondeu. Tentando de novo…', 'The game did not answer. Retrying…')
          : reply.schema ? ''
          : reply.reading ? $tr('Lendo as receitas do jogo…', 'Reading the game recipes…')
          : $tr('Nenhuma fábrica desta nave faz isso. Confira o nome na lista.', 'No facility on this ship makes it. Check the name in the list.')
      } catch {
        if (!stopped) note = $tr('Sem contato com o Quartermaster.', 'Lost contact with Quartermaster.')
      }
      if (!stopped) timer = window.setTimeout(loop, 5000)
    }
    void loop()
    return () => { stopped = true; clearTimeout(timer) }
  })

  function check(event: SubmitEvent) {
    event.preventDefault()
    const wanted = typed.trim()
    if (!wanted) return
    if (wanted !== item) schema = undefined
    note = ''
    item = names.find(n => n.toLowerCase() === wanted.toLowerCase()) ?? wanted
  }
</script>

<form onsubmit={check}>
  <input bind:value={typed} list={listId} autocomplete="off" spellcheck="false"
    placeholder={$tr('Nome do item', 'Item name')} aria-label={$tr('Item para planejar', 'Item to plan')} />
  <datalist id={listId}>{#each names as name (name)}<option value={name}></option>{/each}</datalist>
  <button type="submit">{$tr('Ver o que falta', 'See what is missing')}</button>
</form>
{#if note}<p role="status">{note}</p>{/if}
{#if schema}
  <SchemaCard {schema} {auto} {send} {quantity} setQuantity={value => quantity = whole(value)} />
{/if}

<style>
  form { display:flex; flex-wrap:wrap; gap:8px }
  input { flex:1 1 220px; min-width:0; min-height:38px; font:inherit; font-size:13px; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 10px }
  p { margin:0; font-size:12px; color:var(--muted) }
</style>
