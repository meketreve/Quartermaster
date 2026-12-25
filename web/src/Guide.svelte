<script lang="ts">
  // Pick a contact and the host keeps a line to it in the game's space view.
  import { range, visible } from './core'
  import { lang, tr } from './i18n'

  interface Contact { id: string; name: string | null; group: string | null; distance_m: number | null; lootable: boolean }
  interface Status {
    state: 'off' | 'on' | 'waiting' | 'refused' | 'gone'
    target: { id: string; name: string | null; distance_m: number | null } | null
    contacts?: Contact[] | null
  }

  const SHOWN = 12
  let status = $state.raw<Status>()
  let contacts = $state.raw<Contact[]>([])
  let unread = $state(false)
  let failed = $state(false)
  let kind = $state<'rocks' | 'loot' | 'all'>('rocks')
  let query = $state('')

  let shown = $derived(contacts
    .filter(c => kind === 'all' || (kind === 'loot' ? c.lootable : c.group === 'Asteroid'))
    .filter(c => `${c.name} ${c.group}`.toLowerCase().includes(query.trim().toLowerCase())))
  let kinds = $derived([
    ['rocks', $tr('Rochas', 'Rocks')], ['loot', $tr('Saque', 'Loot')], ['all', $tr('Tudo', 'All')],
  ] as const)
  let note = $derived(!status ? '' : {
    off: $tr('Escolha um alvo: uma linha verde aparece no jogo, da nave até ele. Só você vê.', 'Pick a target: a green line shows in the game, from the ship to it. Only you see it.'),
    on: '',
    waiting: $tr('Esperando o jogo responder…', 'Waiting for the game…'),
    refused: $tr('O jogo recusou a linha. Marque "Let programs draw debug lines" nas opções do Ghost Protocol.', 'The game refused the line. Tick "Let programs draw debug lines" in the Ghost Protocol settings.'),
    gone: $tr('O alvo saiu de alcance ou não existe mais. Linha desligada.', 'The target left or no longer exists. Line turned off.'),
  }[status.state])

  function take(next: Status) {
    status = next
    if (next.contacts !== undefined) {
      unread = next.contacts === null
      if (next.contacts) contacts = next.contacts
    }
    failed = false
  }

  $effect(() => {
    if (!$visible) return
    let stopped = false
    let timer: number
    const loop = async () => {
      try {
        const reply = await fetch('/api/guide?list=1', { signal: AbortSignal.timeout(20000) })
        if (!reply.ok) throw Error()
        const next = await reply.json()
        if (!stopped) take(next)
      } catch { failed = true }
      if (!stopped) timer = window.setTimeout(loop, 4000)
    }
    void loop()
    return () => { stopped = true; clearTimeout(timer) }
  })

  async function aim(id: string | null) {
    try {
      const reply = await fetch('/api/guide', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'guide' },
        body: JSON.stringify({ id }),
        signal: AbortSignal.timeout(8000),
      })
      if (!reply.ok) throw Error()
      take(await reply.json())
    } catch { failed = true }
  }
</script>

<div class="guide">
  {#if status?.target}
    <div class="aimed">
      <span>{$tr('Guiando até', 'Guiding to')} <b>{status.target.name ?? '—'}</b> · {range(status.target.distance_m)}</span>
      <button type="button" onclick={() => aim(null)}>{$tr('Apagar linha', 'Turn line off')}</button>
    </div>
  {/if}
  {#if failed}<p class="warning" role="alert">{$tr('Sem contato com o Quartermaster, ou o alvo sumiu da lista.', 'Lost contact with Quartermaster, or the target left the list.')}</p>
  {:else if note}<p class:warning={status?.state === 'refused' || status?.state === 'gone'} role="status">{note}</p>{/if}

  <div class="find">
    {#each kinds as [id, label] (id)}
      <button type="button" aria-pressed={kind === id} onclick={() => kind = id}>{label}</button>
    {/each}
    <input bind:value={query} placeholder={$tr('Buscar…', 'Find…')} aria-label={$tr('Buscar alvo', 'Find a target')} />
  </div>

  {#each shown.slice(0, SHOWN) as contact (contact.id)}
    {@const on = status?.target?.id === contact.id}
    <button type="button" class="pick" aria-pressed={on} onclick={() => aim(on ? null : contact.id)}>
      <span>{contact.name ?? '—'}{#if kind === 'all'}<small>{contact.group}</small>{/if}</span><b>{range(contact.distance_m)}</b>
    </button>
  {:else}
    {#if status && !failed}<p>{unread ? $tr('O jogo não respondeu. Tentando de novo…', 'The game did not answer. Retrying…') : $tr('Nada desse tipo por perto.', 'Nothing of this kind nearby.')}</p>{/if}
  {/each}
  {#if shown.length > SHOWN}<p>{$lang === 'en' ? `${shown.length - SHOWN} more: use the search.` : `Mais ${shown.length - SHOWN}: use a busca.`}</p>{/if}
</div>

<style>
  .guide { display:flex; flex-direction:column; gap:6px; font-size:13px }
  p { margin:0; font-size:12px; color:var(--muted) }
  p.warning { color:var(--warning) }
  .aimed { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px 12px; color:var(--signal) }
  .find { display:flex; gap:6px }
  .find input { flex:1; min-width:0; min-height:38px; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px }
  .pick { justify-content:space-between; gap:12px; min-height:38px; text-align:left }
  .pick span { min-width:0; overflow-wrap:anywhere }
  small { display:block; color:var(--muted); font-size:12px }
  button[aria-pressed=true] { border-color:var(--signal); color:var(--signal) }
</style>
