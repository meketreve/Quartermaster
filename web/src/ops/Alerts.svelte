<script lang="ts" module>
  // Ops can mount this view twice; each dangerous event sounds only once.
  let sounded = { session: '', seq: 0 }
</script>

<script lang="ts">
  import { lang } from '../i18n'
  import { act, read } from '../ops'
  import { visible } from '../core'

  interface GameEvent { seq: number; event: string; received: number; payload: Record<string, unknown> }
  interface Feed { session: string; state: string; reason: string | null; latest: number; events: GameEvent[] }
  interface Vitals { hull_hp?: number | null; hull_damage?: number | null; fuel?: number | null; fuel_capacity?: number | null; cargo_used?: number | null; cargo_capacity?: number | null }
  interface Message { time: number; kind: string; text: string }
  interface Notice { subject: string; body: string }
  interface Prompt {
    prompt_id: string; title?: string; text?: string; note?: string; answerable?: boolean
    options?: { option: string; label?: string }[]
  }

  const names: Record<string, [string, string]> = {
    attacked_by: ['Sob ataque', 'Under attack'],
    locked_by: ['Travado por outra nave', 'Locked by another ship'],
    lock_released: ['Trava inimiga solta', 'Incoming lock released'],
    target_locked: ['Alvo travado', 'Target locked'],
    target_lost: ['Alvo perdido', 'Target lost'],
    hull_low: ['Casco baixo', 'Hull low'],
    hull_critical: ['Casco crítico', 'Hull critical'],
    fuel_low: ['Combustível baixo', 'Fuel low'],
    module_empty: ['Módulo sem carga', 'Module empty'],
    beam_failed: ['Feixe falhou', 'Beam failed'],
    beam_hit_changed: ['Alvo do feixe mudou', 'Beam hit changed'],
    industry_job_ready: ['Produção pronta', 'Industry job ready'],
    ship_lost: ['Nave perdida', 'Ship lost'],
    death_screen: ['Tela de morte', 'Death screen'],
    respawn_map: ['Mapa de renascimento', 'Respawn map'],
    shell_injured: ['Shell ferido', 'Shell injured'],
    status_effect_armed: ['Efeito armado', 'Status effect armed'],
    status_effect_disarmed: ['Efeito desarmado', 'Status effect disarmed'],
    status_effect_triggered: ['Efeito ativado', 'Status effect triggered'],
    prompt_opened: ['Pergunta do jogo', 'Game question'],
    game_message: ['Mensagem do jogo', 'Game message'],
    notification: ['Notificação', 'Notification'],
    keeper_message: ['Mensagem do Keeper', 'Keeper message'],
    chat_message: ['Chat', 'Chat'],
    server_shutdown: ['Servidor vai desligar', 'Server shutdown'],
    collision: ['Colisão', 'Collision'],
    came_to_rest: ['Nave parou', 'Ship at rest'],
    speed_reached: ['Velocidade atingida', 'Speed reached'],
    warp_started: ['Warp iniciado', 'Warp started'],
    warp_finished: ['Warp concluído', 'Warp finished'],
    jumped: ['Salto concluído', 'Jumped'],
    cast_arrived: ['Cast chegou', 'Cast arrived'],
    dock_changed: ['Acoplagem mudou', 'Dock changed'],
    scan_finished: ['Scan concluído', 'Scan finished'],
    fleet_invite: ['Convite de frota', 'Fleet invite'],
    fleet_broadcast: ['Aviso da frota', 'Fleet broadcast'],
  }
  const danger = new Set(['attacked_by', 'locked_by', 'hull_low', 'hull_critical', 'ship_lost', 'death_screen', 'shell_injured', 'status_effect_triggered'])
  const caution = new Set(['fuel_low', 'module_empty', 'beam_failed', 'server_shutdown', 'collision', 'prompt_opened', 'status_effect_armed'])

  let feed = $state.raw<Feed>()
  let events = $state.raw<GameEvent[]>([])
  let lost = $state(false)
  let vitals = $state.raw<Vitals>()
  let prompts = $state.raw<Prompt[]>([])
  let messages = $state.raw<Message[]>([])
  let notices = $state.raw<Notice[]>([])
  let errors = $state<Record<string, string>>({})
  let answering = $state('')
  let promptsDue = 0
  let sound = $state(localStorage.getItem('quartermaster.alerts.sound') === 'on')
  let audio: AudioContext | undefined

  let en = $derived($lang === 'en')
  let i = $derived(en ? 1 : 0)

  function beep() {
    if (!audio || audio.state !== 'running') return
    for (const at of [0, 0.2]) {
      const tone = audio.createOscillator()
      const volume = audio.createGain()
      tone.type = 'square'
      tone.frequency.value = 660
      volume.gain.value = 0.08
      tone.connect(volume).connect(audio.destination)
      tone.start(audio.currentTime + at)
      tone.stop(audio.currentTime + at + 0.12)
    }
  }

  // Browsers allow sound only after the pilot has interacted with the page.
  function unlock() {
    if (!sound) return
    audio ??= new AudioContext()
    void audio.resume()
  }

  function toggleSound() {
    localStorage.setItem('quartermaster.alerts.sound', sound ? 'on' : 'off')
    unlock()
  }

  async function pollEvents() {
    const query = () => fetch(`/api/events?after=${events[0]?.seq ?? 0}`, { signal: AbortSignal.timeout(5000) })
    let response = await query()
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    let next: Feed = await response.json()
    if (feed && feed.session !== next.session) {
      events = []
      response = await query()
      next = await response.json()
    }
    if (sounded.session !== next.session) sounded = { session: next.session, seq: next.latest }
    if (next.events.some(e => e.event === 'prompt_opened')) promptsDue = 0
    const worst = next.events.filter(e => danger.has(e.event) && e.seq > sounded.seq)
    if (worst.length) {
      sounded.seq = next.latest
      if (sound) beep()
    }
    if (next.events.length) events = [...next.events.slice().reverse(), ...events].slice(0, 100)
    feed = next
  }

  async function pull<T>(command: string, apply: (result: T) => void, args: Record<string, unknown> = {}) {
    const reply = await read<T>(command, args)
    if (reply.ok && reply.result) {
      apply(reply.result)
      delete errors[command]
    } else errors[command] = reply.error ?? 'unavailable'
  }

  const loadPrompts = () => pull<{ prompts: Prompt[] }>('list_prompts', r => prompts = r.prompts ?? [])

  $effect(() => {
    let stopped = false
    let timer: number
    async function poll() {
      try {
        await pollEvents()
        lost = false
      } catch {
        lost = true
      }
      if (!stopped) timer = window.setTimeout(poll, 2000)
    }
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })

  // Game reads stop while the page is hidden.
  $effect(() => {
    if (!$visible) return
    let stopped = false
    let timer: number
    let round = 0
    async function poll() {
      try {
        if (Date.now() >= promptsDue) {
          promptsDue = Date.now() + 8000
          await loadPrompts()
        }
        if (round % 3 === 0 && !stopped) await pull<Vitals>('get_vitals', r => vitals = r)
        if (round % 6 === 0 && !stopped) {
          await pull<{ messages: Message[] }>('list_game_messages', r => messages = (r.messages ?? []).slice().reverse(), { limit: 20 })
          await pull<{ notifications: Notice[] }>('list_notifications', r => notices = (r.notifications ?? []).slice(-20).reverse())
        }
      } catch {
        errors.host = 'unavailable'
      }
      round += 1
      if (!stopped) timer = window.setTimeout(poll, 2000)
    }
    promptsDue = 0
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })

  async function answer(prompt: Prompt, option: string, label: string) {
    if (!['ok', 'close'].includes(option) && !confirm(`${prompt.title ?? ''}\n${prompt.text ?? ''}\n\n${en ? 'Answer' : 'Responder'}: ${label}?`)) return
    answering = prompt.prompt_id
    try {
      const reply = await act('answer_prompt', { prompt_id: prompt.prompt_id, option })
      if (reply.ok) delete errors.answer_prompt
      else errors.answer_prompt = reply.error ?? 'failed'
      await loadPrompts()
    } catch {
      errors.answer_prompt = en ? 'No reply; the answer may have been applied.' : 'Sem resposta; a resposta pode ter sido aplicada.'
    } finally {
      answering = ''
    }
  }

  let gauges = $derived.by(() => {
    const v = vitals
    if (!v) return []
    const rows: { label: string; ratio: number; level: string }[] = []
    if (v.hull_hp && v.hull_damage != null) {
      const ratio = Math.max(0, v.hull_hp - v.hull_damage) / v.hull_hp
      rows.push({ label: en ? 'Hull' : 'Casco', ratio, level: ratio <= 0.3 ? 'danger' : ratio <= 0.6 ? 'caution' : '' })
    }
    if (v.fuel != null && v.fuel_capacity) {
      const ratio = v.fuel / v.fuel_capacity
      rows.push({ label: en ? 'Fuel' : 'Combustível', ratio, level: ratio <= 0.05 ? 'danger' : ratio <= 0.2 ? 'caution' : '' })
    }
    if (v.cargo_used != null && v.cargo_capacity) {
      const ratio = v.cargo_used / v.cargo_capacity
      rows.push({ label: en ? 'Cargo' : 'Carga', ratio, level: ratio >= 0.9 ? 'caution' : '' })
    }
    return rows
  })

  function detail({ event, payload: p }: GameEvent): string {
    const text = [p.title, p.subject, p.name, p.text, p.body].filter(v => typeof v === 'string' && v).join(' · ')
    if (text) return text
    if (event === 'hull_low' || event === 'hull_critical') return `${Math.round(Number(p.hull))} / ${Math.round(Number(p.hull_max))}`
    if (event === 'fuel_low') return `${Math.round(Number(p.fuel))} / ${Math.round(Number(p.fuel_capacity))}`
    if (event === 'shell_injured') return `${p.shell_points} / ${p.shell_points_cap}`
    return Object.entries(p).filter(([, v]) => v !== null && typeof v !== 'object').slice(0, 3).map(([k, v]) => `${k}: ${v}`).join(' · ')
  }

  const clock = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString()
</script>

<svelte:window onpointerdown={unlock} onkeydown={unlock} />

<section>
  <header>
    <b>{en ? 'Alerts' : 'Alertas'}</b>
    <label><input type="checkbox" bind:checked={sound} onchange={toggleSound} /> {en ? 'Sound on danger' : 'Som em perigo'}</label>
  </header>
  {#if lost}
    <p class="danger" role="alert">{en ? 'Lost contact with the host.' : 'Sem contato com o host.'}</p>
  {:else if feed && feed.state !== 'connected'}
    <p class="caution" role="status">{en ? 'Game events offline' : 'Eventos do jogo desconectados'}{feed.reason ? `: ${feed.reason}` : '.'}</p>
  {/if}

  {#each prompts as prompt (prompt.prompt_id)}
    <article>
      <b>{prompt.title}</b>
      <p>{prompt.text}</p>
      {#if prompt.answerable}
        <div class="row">
          {#each prompt.options ?? [] as o (o.option)}
            <button disabled={answering === prompt.prompt_id} onclick={() => answer(prompt, o.option, o.label || o.option)}>{o.label || o.option}</button>
          {/each}
        </div>
      {:else}
        <small>{prompt.note || (en ? 'Answer this one in the game.' : 'Responda esta no jogo.')}</small>
      {/if}
    </article>
  {/each}
  {#if errors.answer_prompt}<p class="danger">{errors.answer_prompt}</p>{/if}

  {#if gauges.length}
    <div class="row">
      {#each gauges as g (g.label)}
        <span class={g.level}>{g.label} <b>{Math.round(g.ratio * 100)}%</b></span>
      {/each}
    </div>
  {/if}
  {#if errors.get_vitals}<small>{en ? 'Ship readings unavailable' : 'Leituras da nave indisponíveis'}: {errors.get_vitals}</small>{/if}

  <h3>{en ? 'Recent events' : 'Eventos recentes'}</h3>
  <ol>
    {#each events as e (e.seq)}
      <li class={danger.has(e.event) ? 'danger' : caution.has(e.event) ? 'caution' : ''}>
        <time>{clock(e.received)}</time>
        <b>{names[e.event]?.[i] ?? e.event}</b>
        <span>{detail(e)}</span>
      </li>
    {:else}
      <li><span>{en ? 'No events yet.' : 'Nenhum evento ainda.'}</span></li>
    {/each}
  </ol>

  <details>
    <summary>{en ? 'Game messages' : 'Mensagens do jogo'} ({messages.length})</summary>
    {#if errors.list_game_messages}<small>{errors.list_game_messages}</small>{/if}
    <ol>
      {#each messages as m}
        <li><time>{clock(m.time)}</time> <b>{m.kind}</b> <span>{m.text}</span></li>
      {/each}
    </ol>
  </details>
  <details>
    <summary>{en ? 'Notifications' : 'Notificações'} ({notices.length})</summary>
    {#if errors.list_notifications}<small>{errors.list_notifications}</small>{/if}
    <ol>
      {#each notices as n}
        <li><b>{n.subject}</b> <span>{n.body}</span></li>
      {/each}
    </ol>
  </details>
</section>

<style>
  section { display:flex; flex-direction:column; gap:8px; min-width:0; overflow-wrap:anywhere }
  header, .row { display:flex; flex-wrap:wrap; align-items:center; gap:10px }
  header { justify-content:space-between }
  h3 { margin:4px 0 0; font-size:inherit }
  p { margin:0 }
  article { display:flex; flex-direction:column; gap:6px; padding:10px; border:2px solid var(--warning); border-radius:8px }
  ol { list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:4px }
  time, small { opacity:.7 }
  .caution { color:var(--warning) }
  .danger { color:#ff6b6b; font-weight:700 }
</style>
