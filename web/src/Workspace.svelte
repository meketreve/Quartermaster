<script lang="ts" generics="Name extends string">
  // A page with side panels: one open at a time, below the page on small screens.
  import { untrack, type Snippet } from 'svelte'
  import { tr } from './i18n'

  let { label, panels, children, readings, details, startClosed = false }: {
    label: string
    panels: readonly Name[]
    children: Snippet
    readings?: Snippet<[(name: Name) => void]>
    details: Snippet<[Name]>
    startClosed?: boolean
  } = $props()

  const small = matchMedia('(max-width: 850px)').matches
  let open = $state<Name | null>(untrack(() => startClosed || small ? null : panels[0]))
  const id = $props.id()
  const toggle = (name: Name) => { open = open === name ? null : name }
</script>

<div class="workspace">
  <section aria-label={label}>{@render children()}</section>
  {#if open}
    <aside {id} aria-label={open}>
      <header>
        <h2>{open}</h2>
        <button aria-label={`${$tr('Fechar', 'Close')}: ${open}`} onclick={() => open = null}>×</button>
      </header>
      {#key open}{@render details(open)}{/key}
    </aside>
  {/if}
  <footer>
    <div class="readings">{@render readings?.(name => { open = name })}</div>
    <div class="tabs" role="group" aria-label={$tr('Painéis', 'Panels')}>
      {#each panels as name (name)}
        <button aria-expanded={open === name} aria-controls={open === name ? id : undefined} onclick={() => toggle(name)}>{name}</button>
      {/each}
    </div>
  </footer>
</div>

<style>
  .workspace { height:100%; display:grid; grid-template:minmax(0,1fr) auto / minmax(0,1fr) auto }
  section { min-width:0; min-height:0; overflow:auto }
  aside { width:clamp(320px,27vw,420px); min-height:0; display:flex; flex-direction:column; background:var(--panel); border-left:1px solid var(--rule); overflow-wrap:anywhere }
  header { flex:none; display:flex; align-items:center; justify-content:space-between; padding:10px 10px 6px 16px }
  h2 { font-size:15px }
  header button { min-height:32px; min-width:32px; padding:0; border:0; background:none; font-size:20px; color:var(--muted) }
  footer { grid-column:1 / -1; display:flex; flex-wrap:wrap; justify-content:space-between; background:var(--panel); border-top:1px solid var(--rule) }
  .readings, .tabs { display:flex }
  .readings :global(button), .tabs button { min-height:44px; padding:0 14px; gap:6px; border:0; border-radius:0; background:none; color:var(--muted); font-size:12px; white-space:nowrap }
  .readings :global(button:hover), .tabs button:hover { background:var(--hover); color:var(--ink) }
  .readings :global(b) { color:var(--ink); font-size:14px }
  .readings :global(button.warning) { color:var(--warning) }
  .tabs button[aria-expanded=true] { color:var(--signal); background:var(--active) }
  @media (max-width:850px) {
    .workspace { grid-template:minmax(0,1fr) auto auto / minmax(0,1fr) }
    aside { width:auto; height:min(48dvh,440px); border-left:0; border-top:1px solid var(--rule) }
    footer { flex-direction:column }
    .tabs button { flex:1; padding:0 6px }
    .readings :global(button) { flex:1; padding:0 6px }
  }
</style>
