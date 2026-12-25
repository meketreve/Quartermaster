<script lang="ts">
  // One line with a title, what it is doing and its switch. Settings open below.
  import type { Snippet } from 'svelte'
  import Glyph from './Glyph.svelte'

  let { title, note = '', on, change, alert = false, open = $bindable(false), children }: {
    title: string
    note?: string
    on?: boolean
    change?: (on: boolean) => unknown
    alert?: boolean
    open?: boolean
    children: Snippet
  } = $props()
  const id = $props.id()
</script>

<section class:open>
  <div class="bar">
    <button type="button" aria-expanded={open} aria-controls={id} onclick={() => open = !open}>
      <span class="arrow"><Glyph name="down" size={14} /></span>
      <span class="title"><b>{title}</b>{#if note}<small class:warning={alert}>{note}</small>{/if}</span>
    </button>
    {#if change}
      <input type="checkbox" role="switch" aria-label={title} checked={on ?? false} disabled={on === undefined}
        onchange={event => change?.(event.currentTarget.checked)} />
    {/if}
  </div>
  <div {id} class="body" hidden={!open}>{#if open}{@render children()}{/if}</div>
</section>

<style>
  section { border:1px solid var(--rule); border-radius:6px; background:var(--panel) }
  .bar { display:flex; align-items:center; gap:10px; padding-right:12px }
  button { flex:1; min-width:0; min-height:44px; justify-content:flex-start; text-align:left; border:0; background:none; padding:6px 10px }
  .arrow { display:flex; color:var(--muted); transform:rotate(-90deg); transition:transform .12s }
  .open .arrow { transform:none }
  .title { display:flex; flex-direction:column; min-width:0; font-size:13px }
  small { color:var(--signal); font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
  .open small { white-space:normal }
  small.warning { color:var(--warning) }
  .body:not([hidden]) { display:flex; flex-direction:column; gap:8px; padding:4px 12px 12px }
  .body :global(p) { margin:0; color:var(--muted); font-size:12px }
</style>
