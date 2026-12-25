<script lang="ts">
  import { amount, duration, whole, type Need, type Schema } from './craft'
  import type { Automation } from './automation'
  import { lang, said, tr } from './i18n'

  let { schema, quantity, setQuantity, auto, send, reading = false, compact = false }: {
    schema: Schema
    quantity: number
    setQuantity: (value: number) => void
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
    reading?: boolean
    compact?: boolean
  } = $props()

  let entry = $derived(auto?.jobs.find(j => !j.done && j.item.toLowerCase() === schema.name?.toLowerCase()))
  let label = $derived({
    now: $tr('Dá para fazer agora', 'Can be made now'),
    chain: $tr('Dá para fazer, produzindo as peças antes', 'Can be made, parts first'),
    missing: $tr('Falta material', 'Missing material'),
    unknown: reading ? $tr('Lendo as receitas do jogo…', 'Reading the game recipes…') : $tr('Nenhuma fábrica desta nave faz isso', 'No facility on this ship makes it'),
  }[schema.state])
  let makeable = $derived(schema.state === 'now' || schema.state === 'chain')

  const plain = (name: string) => name.replace(/^Any item carrying: /, $tr('Material com ', 'Material with '))
  const share = (need: Need) => Math.min(100, need.need ? (need.have / need.need) * 100 : 100)
  const held = (need: Need) => ({
    have: $tr('tem', 'on board'), make: $tr('dá para produzir', 'can be produced'), missing: $tr('falta', 'missing'),
  })[need.state]

  function make() {
    void send({ queue_add: { item: schema.name, quantity }, queue: true })
  }
</script>

<article class={schema.state} class:compact>
  <header>
    <h4>{schema.name ?? `${$tr('Schema nº', 'Schema no.')} ${schema.recipe_id}`}</h4>
    <span class="state">{label}</span>
  </header>

  {#if schema.inputs}
    <div class="do">
      {#if entry}
        <p role="status">
          <b>{entry.paused ? $tr('Pausado', 'Paused') : auto?.enabled.queue ? $tr('Na fila', 'In the queue') : $tr('Na fila, que está desligada', 'In the queue, which is off')}</b>
          {Math.min(entry.ordered, entry.quantity)}/{entry.quantity}{entry.status ? ` · ${$said(entry.status)}` : ''}
        </p>
        {#if auto?.enabled.queue}
          <button type="button" onclick={() => send({ queue_pause: { id: entry.id, paused: !entry.paused } })}>{entry.paused ? $tr('Retomar', 'Resume') : $tr('Pausar', 'Pause')}</button>
        {:else}
          <button type="button" onclick={() => send({ queue: true })}>{$tr('Ligar fila', 'Turn queue on')}</button>
        {/if}
        <button type="button" onclick={() => send({ queue_remove: entry.id })}>{$tr('Tirar', 'Remove')}</button>
      {:else}
        <label>{$tr('Quantos', 'How many')}
          <input type="number" min="1" step="1" value={quantity} onchange={e => {
            const value = whole(e.currentTarget.valueAsNumber)
            e.currentTarget.value = String(value)
            setQuantity(value)
          }} />
        </label>
        <button type="button" class="go" disabled={!makeable || !auto} onclick={make}>{$tr('Fabricar', 'Make')}</button>
        {#if schema.seconds}<span class="time">~{duration(schema.seconds)}</span>{/if}
      {/if}
    </div>

    <ul>
      {#each schema.inputs as need, i (i)}
        <li class={need.state}>
          <span>{plain(need.name)}</span>
          <span class="count">{amount(need.have, need.unit, $lang)} / {amount(need.need, need.unit, $lang)} <em>{held(need)}</em></span>
          <i style:width={`${share(need)}%`}></i>
        </li>
      {/each}
    </ul>

    {#if schema.state === 'missing' && schema.missing?.length}
      <p class="lack">{$tr('Para completar, traga', 'To complete it, bring')}:
        {#each schema.missing as line, i (line.name)}{i ? '; ' : ' '}<b>{amount(line.short, line.unit, $lang)}</b> {plain(line.name)}{line.seen ? ` (${$tr('visto em', 'seen at')} ${line.seen})` : ''}{/each}.
      </p>
    {/if}
    {#if (schema.steps?.length ?? 0) > 1}
      <details>
        <summary>{schema.steps?.length} {$tr('etapas', 'steps')}</summary>
        <ol>
          {#each schema.steps ?? [] as step, i (i)}
            <li>{step.name}: {amount(step.makes)} <small>· {step.facility ?? '—'} · {duration(step.seconds)}</small></li>
          {/each}
        </ol>
      </details>
    {/if}
  {/if}
</article>

<style>
  article { border:1px solid var(--rule); border-left:3px solid var(--muted); border-radius:6px; padding:12px 14px; display:flex; flex-direction:column; gap:10px; background:var(--panel); color:var(--ink); font-size:13px }
  article.now, article.chain { border-left-color:var(--signal) }
  article.missing { border-left-color:var(--warning) }
  header { display:flex; flex-wrap:wrap; gap:2px 14px; align-items:baseline; justify-content:space-between }
  h4 { margin:0; font-size:14px; overflow-wrap:anywhere }
  .state { color:var(--muted); font-size:12px }
  .now .state, .chain .state { color:var(--signal) }
  .missing .state { color:var(--warning) }
  .do { display:flex; flex-wrap:wrap; gap:8px 10px; align-items:center }
  .do p { flex:1 1 180px; margin:0; font-size:12px; color:var(--signal) }
  label { display:flex; align-items:center; gap:8px; font-size:12px; color:var(--muted) }
  input { width:84px; min-height:38px; font:inherit; font-size:13px; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px }
  .go { color:var(--canvas); background:var(--signal); border-color:var(--signal); font-weight:600; padding-inline:18px }
  .go:hover { color:var(--canvas); background:var(--ink) }
  button:disabled { opacity:.45; cursor:default; color:var(--ink); background:none; border-color:var(--rule) }
  .time { color:var(--muted); font-size:12px }
  ul, ol { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:6px }
  ul li { position:relative; display:flex; flex-wrap:wrap; justify-content:space-between; gap:0 12px; padding-bottom:6px; font-size:12px }
  ul li::after, i { content:''; position:absolute; left:0; bottom:0; height:3px; border-radius:2px }
  ul li::after { width:100%; background:var(--rule) }
  i { z-index:1; background:var(--signal) }
  li.make i { background:var(--blue) }
  li.missing i { background:var(--warning) }
  .count { color:var(--muted); margin-left:auto; text-align:right }
  em { font-style:normal; color:var(--signal) }
  li.make em { color:var(--blue) }
  li.missing em { color:var(--warning) }
  .lack { margin:0; font-size:12px; color:var(--muted) }
  .lack b { color:var(--warning); font-weight:600 }
  summary { font-size:12px; color:var(--muted) }
  ol { list-style:decimal; padding-left:22px; font-size:12px; gap:3px }
  small { color:var(--muted); font-size:12px }
  .compact { padding:10px; gap:8px }
</style>
