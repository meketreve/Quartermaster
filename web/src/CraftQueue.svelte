<script lang="ts">
  import CargoLimit from './CargoLimit.svelte'
  import type { Automation } from './automation'
  import Fold from './Fold.svelte'
  import { said, tr } from './i18n'

  let { auto, send, open = false }: {
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
    open?: boolean
  } = $props()

  let waiting = $derived(auto?.jobs.filter(j => !j.done).length ?? 0)
  let note = $derived(waiting
    ? `${waiting} ${$tr('na fila', 'queued')}${auto?.messages.queue && auto.enabled.queue ? ` · ${$said(auto.messages.queue)}` : ''}`
    : $tr('vazia', 'empty'))
</script>

<Fold title={$tr('Fila de produção', 'Production queue')} {note} {open} on={auto?.enabled.queue} change={on => send({ queue: on })}>
  <p>{$tr('Usa todas as fábricas livres, com as peças antes, mesmo com esta tela fechada. Desliga quando o Quartermaster reinicia.', 'Uses every free facility, parts first, even with this screen closed. Turns off when Quartermaster restarts.')}</p>
  <p>{$tr('O que fica pronto vai sempre para a carga, mesmo com a fila desligada.', 'Finished items always go to your cargo, even with the queue off.')}{auto?.messages.deliver ? ` ${$tr('Última entrega', 'Last delivery')}: ${$said(auto.messages.deliver)}` : ''}</p>
  {#each auto?.jobs ?? [] as job (job.id)}
    <div class="job">
      <span><b>{job.item}</b> {Math.min(job.ordered, job.quantity)}/{job.quantity}
        <small>{job.done ? $tr('pronto', 'done') : job.paused ? $tr('pausado', 'paused') : $said(job.status)}</small></span>
      {#if !job.done}
        <button type="button" onclick={() => send({ queue_pause: { id: job.id, paused: !job.paused } })}>{job.paused ? $tr('Retomar', 'Resume') : $tr('Pausar', 'Pause')}</button>
      {/if}
      <button type="button" onclick={() => send({ queue_remove: job.id })}>{$tr('Tirar', 'Remove')}</button>
    </div>
  {/each}
  <CargoLimit feature="queue" limits={auto?.cargo_limit} {send} />
</Fold>

<style>
  .job { display:flex; gap:8px; align-items:center }
  .job span { flex:1; min-width:0; overflow-wrap:anywhere; font-size:12px; color:var(--ink) }
  small { display:block; color:var(--signal); font-size:12px }
</style>
