<script lang="ts">
  import { lang } from './i18n'
  import { visible } from './core'

  type Site = { id: string; name: string; here: boolean; asteroids?: Record<string, number>; at?: string }
  type Belt = { name: string; sites: Site[] }
  type Reply = { available: boolean; reason: string | null; system: string | null; belts: Belt[] }

  let tr = $derived((pt: string, en: string) => $lang === 'en' ? en : pt)
  let data = $state.raw<Reply | null>(null)
  let failed = $state(false)

  let total = $derived(data?.belts.reduce((sum, b) => sum + b.sites.length, 0) ?? 0)
  const rocks = (site: Site) => Object.entries(site.asteroids ?? {}).map(([name, n]) => `${name} ×${n}`).join(' · ')
  const when = (at?: string) => at ? new Date(at).toLocaleString($lang === 'en' ? 'en-US' : 'pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : ''

  $effect(() => {
    if (!$visible) return
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const poll = async () => {
      try {
        const reply = await fetch('/api/sites', { signal: AbortSignal.timeout(30000) })
        if (!reply.ok) throw Error()
        const body: Reply = await reply.json()
        // Keep the last list while the game is briefly unreadable.
        if (body.available || !data) data = body
        failed = !body.available
      } catch { failed = true }
      if (!stopped) timer = setTimeout(poll, 20000)
    }
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })
</script>

<details open>
  <summary>{tr('Sítios e asteroides', 'Sites and asteroids')} · {data?.system ?? '…'} ({total})</summary>
  <p class="muted">{tr('Os asteroides só são lidos onde a nave está; cada sítio guarda o que foi visto na sua visita.', 'Asteroids are only readable where the ship is; each site keeps what was seen on your visit.')}</p>
  {#if failed}<p class="muted" role="status">{data?.reason ?? tr('Sem leitura do jogo agora.', 'No game reading right now.')}</p>{/if}
  {#each data?.belts ?? [] as belt, i (i)}
    <h3>{belt.name || tr('Cinturão', 'Belt')}</h3>
    <ul>
      {#each belt.sites as site (site.id)}
        <li class:here={site.here}>
          <span>{site.name}{#if site.here} <small class="tag">{tr('você está aqui', 'you are here')}</small>{/if}</span>
          {#if site.asteroids}
            <span>{rocks(site)} <small class="muted">{when(site.at)}</small></span>
          {:else}
            <span class="muted">{tr('sem registro', 'no record yet')}</span>
          {/if}
        </li>
      {/each}
    </ul>
  {/each}
</details>

<style>
  h3 { font-size:13px; color:var(--muted); margin:10px 0 4px }
  ul { list-style:none; margin:0; padding:0 }
  li { display:flex; flex-wrap:wrap; justify-content:space-between; gap:4px 16px; padding:5px 0; border-bottom:1px solid var(--rule) }
  li.here { color:var(--signal) }
  .tag { border:1px solid var(--rule); padding:0 5px; margin-left:6px }
  .muted { color:var(--muted) }
</style>
