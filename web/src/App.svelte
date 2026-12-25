<script lang="ts">
  import Glyph from './Glyph.svelte'
  import { lang, LANGS, tr, viewName } from './i18n'
  import { viewFor, views } from './views'

  let hash = $state(location.hash)
  let view = $derived(viewFor(hash))
  let page = $derived(view.load())
</script>

<svelte:head><title>{$viewName(view.name)} · Quartermaster</title></svelte:head>
<svelte:window onhashchange={() => hash = location.hash} />

<div class="shell">
  <header>
    <strong>Quartermaster</strong>
    <nav aria-label={$tr('Telas', 'Views')}>
      {#each views as item (item.hash)}
        <a href={item.hash} aria-current={item === view ? 'page' : undefined}><Glyph name={item.glyph} />{$viewName(item.name)}</a>
      {/each}
    </nav>
    <div role="group" aria-label={$tr('Idioma', 'Language')}>
      {#each LANGS as option (option.id)}
        <button aria-label={option.label} aria-pressed={$lang === option.id} onclick={() => lang.set(option.id)}>{option.flag}</button>
      {/each}
    </div>
  </header>
  <main>
    {#await page}
      <p role="status">{$tr('Abrindo…', 'Opening…')}</p>
    {:then module}
      {@const Page = module.default}
      <Page />
    {:catch}
      <p role="alert">{$tr('Não deu para abrir a tela. Recarregue a página.', 'Could not open this view. Reload the page.')}</p>
    {/await}
  </main>
</div>

<style>
  .shell { height:100dvh; display:flex; flex-direction:column }
  header { flex:none; display:flex; align-items:stretch; min-height:48px; padding:0 var(--inset); gap:20px; background:var(--panel); border-bottom:1px solid var(--rule) }
  strong { align-self:center; font-size:14px; letter-spacing:.02em }
  nav { flex:1; min-width:0; display:flex; overflow-x:auto; scrollbar-width:none }
  a { flex:none; display:flex; align-items:center; gap:8px; padding:0 14px; color:var(--muted); text-decoration:none; font-size:13px; border-bottom:2px solid transparent }
  a:hover { color:var(--ink); background:var(--hover) }
  a:focus-visible { outline-offset:-3px }
  a[aria-current] { color:var(--signal); border-color:var(--signal) }
  [role=group] { display:flex; align-items:center; gap:4px }
  [role=group] button { min-height:30px; padding:2px 8px; font-size:12px; border-color:transparent; background:none; color:var(--muted) }
  [role=group] button[aria-pressed=true] { color:var(--signal); border-color:var(--rule) }
  main { flex:1; min-height:0; overflow:auto }
  main > p { padding:var(--inset) }
  @media (max-width:600px) {
    header { gap:8px }
    strong { display:none }
    a { padding:0 10px }
  }
</style>
