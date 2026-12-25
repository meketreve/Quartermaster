<script lang="ts">
  import { lang } from './i18n'
  import { CRAFT_CATALOG } from './craftCatalog'
  import type { Automation } from './automation'

  let { auto, send }: {
    auto: Automation
    send: (change: Record<string, unknown>) => unknown
  } = $props()

  type Line = { type_name?: string; name?: string }
  let item = $state('')
  let keep = $state(100)
  const listId = $props.id()
  let tr = $derived((pt: string, en: string) => $lang === 'en' ? en : pt)

  // Suggestions: the built-in catalog plus what was last fetched from the game.
  const STORE = 'quartermaster.crafts'
  const saved = (): string[] => {
    try { return JSON.parse(localStorage.getItem(STORE) ?? '[]') } catch { return [] }
  }
  let fetched = $state.raw<string[]>(saved())
  let names = $derived([...new Set([...CRAFT_CATALOG.map(c => c.name), ...fetched])].sort())
  let fetching = $state(false)
  let fetchNote = $state('')

  async function fetchCrafts() {
    fetching = true
    fetchNote = ''
    const get = async (url: string) => (await fetch(url, { signal: AbortSignal.timeout(30000) })).json()
    const found = new Set<string>()
    const add = (lines: Line[] | undefined) => lines?.forEach(l => { const n = l.type_name ?? l.name; if (n) found.add(n) })
    try {
      const body = await get('/api/industry')
      for (const module of body.commands?.list_industry?.result?.modules ?? []) {
        const reply = await get(`/api/industry/recipes?fresh=1&module_id=${module.module_id}`)
        for (const recipe of reply.commands?.list_recipes?.result?.recipes ?? []) add(recipe.outputs_per_run)
      }
    } catch { /* reported below; the built-in catalog still works */ }
    if (found.size) {
      fetched = [...found]
      localStorage.setItem(STORE, JSON.stringify(fetched))
    }
    fetchNote = found.size
      ? `${found.size} ${tr('itens lidos das suas fábricas', 'items read from your facilities')}`
      : tr('Não consegui ler as receitas do jogo.', 'Could not read the game recipes.')
    fetching = false
  }

  let focused = $state(false)
  let cursor = $state(0)
  let matches = $derived.by(() => {
    const q = item.trim().toLowerCase()
    if (!q) return []
    const hits = names.filter(n => n.toLowerCase().includes(q) && n.toLowerCase() !== q)
    // Names that start with what was typed come first.
    return hits.sort((a, b) => Number(b.toLowerCase().startsWith(q)) - Number(a.toLowerCase().startsWith(q))).slice(0, 8)
  })

  function pick(name: string) {
    item = name
    focused = false
  }

  function keys(event: KeyboardEvent) {
    if (!focused || !matches.length) return
    if (event.key === 'ArrowDown') cursor = (cursor + 1) % matches.length
    else if (event.key === 'ArrowUp') cursor = (cursor + matches.length - 1) % matches.length
    else if (event.key === 'Enter' || event.key === 'Tab') pick(matches[cursor] ?? matches[0])
    else if (event.key === 'Escape') focused = false
    else return
    // Tab still moves on; Escape must not leave the view.
    if (event.key !== 'Tab') { event.preventDefault(); event.stopPropagation() }
  }

  const valid = (n: number) => Number.isInteger(n) && n >= 1 && n <= 1_000_000

  function set(name: string, amount: number) {
    const rules = auto.rules.some(r => r.item.toLowerCase() === name.toLowerCase())
      ? auto.rules.map(r => r.item.toLowerCase() === name.toLowerCase() ? { item: r.item, keep: amount } : r)
      : [...auto.rules, { item: name, keep: amount }]
    void send({ rules })
  }

  function edit(name: string, input: HTMLInputElement, before: number) {
    if (valid(input.valueAsNumber)) set(name, input.valueAsNumber)
    else input.value = String(before)
  }

  function add(event: SubmitEvent) {
    event.preventDefault()
    const name = item.trim()
    if (!name || !valid(keep)) return
    // Use the catalog's spelling when only the case differs.
    set(names.find(n => n.toLowerCase() === name.toLowerCase()) ?? name, keep)
    item = ''
  }
</script>

{#each auto.rules as rule (rule.item)}
  <div class="rule">
    <b>{rule.item}</b>
    <input type="number" min="1" step="1" value={rule.keep} aria-label={`${tr('Quantidade de', 'Amount of')} ${rule.item}`}
      onchange={e => edit(rule.item, e.currentTarget, rule.keep)} />
    <button type="button" onclick={() => send({ rules: auto.rules.filter(r => r.item !== rule.item) })}>{tr('Remover', 'Remove')}</button>
    <small>{auto.stock_status[rule.item] ?? ''}</small>
  </div>
{:else}
  <p>{tr('Nenhum item.', 'No items.')}</p>
{/each}
<form onsubmit={add}>
  <input class="name" bind:value={item} placeholder={tr('Digite o nome do item', 'Type the item name')} aria-label={tr('Novo item', 'New item')}
    role="combobox" aria-expanded={focused && !!matches.length} aria-controls={listId} aria-autocomplete="list" autocomplete="off" spellcheck="false"
    oninput={() => { focused = true; cursor = 0 }} onfocus={() => focused = true} onblur={() => focused = false} onkeydown={keys} />
  {#if focused && matches.length}
    <ul id={listId} role="listbox">
      {#each matches as name, i (name)}
        <li role="option" aria-selected={i === cursor}>
          <!-- mousedown keeps the field focused until the choice is made -->
          <button type="button" tabindex="-1" onmousedown={event => { event.preventDefault(); pick(name) }}>{name}</button>
        </li>
      {/each}
    </ul>
  {/if}
  <input type="number" min="1" step="1" bind:value={keep} aria-label={tr('Quantidade', 'Amount')} />
  <button type="submit">{tr('Adicionar', 'Add')}</button>
</form>
<div class="fetch">
  <button type="button" disabled={fetching} onclick={fetchCrafts}>{fetching ? tr('Buscando…', 'Fetching…') : tr('Buscar todos os crafts', 'Fetch all crafts')}</button>
  <span role="status">{fetchNote || `${names.length} ${tr('nomes no autocomplete', 'names in autocomplete')}`}</span>
</div>

<style>
  .rule, form { display:flex; gap:8px; align-items:center; flex-wrap:wrap; color:var(--ink) }
  .rule b { flex:1; min-width:0 }
  input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px 8px; min-width:0 }
  input[type=number] { width:96px }
  .name { flex:1 0 100% }
  small { width:100%; color:var(--signal) }
  small:empty { display:none }
  p { margin:0 }
  ul { flex:1 0 100%; order:0; list-style:none; margin:0; padding:0; border:1px solid var(--rule); background:var(--canvas); max-height:260px; overflow:auto }
  li button { width:100%; text-align:left; border:0; border-radius:0; background:none; color:var(--ink); padding:7px 8px; min-height:32px }
  li[aria-selected=true] button, li button:hover { background:var(--active); color:var(--signal) }
  .fetch { display:flex; gap:8px; align-items:center; flex-wrap:wrap }
  .fetch span { color:var(--muted) }
</style>
