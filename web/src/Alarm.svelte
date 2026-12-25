<script lang="ts">
  import { lang } from './i18n'
  import { readAutomation, setAutomation, type Automation } from './automation'
  import { range } from './core'

  // Polls even while the tab is hidden: an alarm is for when you are not looking.
  let alarm = $state.raw<Automation['alarm']>()
  let lost = $state(false)
  let audio: AudioContext | undefined

  function beep() {
    if (!audio || audio.state !== 'running') return
    const tone = audio.createOscillator()
    const volume = audio.createGain()
    tone.type = 'square'
    tone.frequency.value = 880
    volume.gain.value = 0.08
    tone.connect(volume).connect(audio.destination)
    tone.start()
    tone.stop(audio.currentTime + 0.25)
  }

  // Browsers allow sound only after the pilot has interacted with the page.
  function unlock() {
    audio ??= new AudioContext()
    void audio.resume()
  }

  $effect(() => {
    let stopped = false
    let armed = false
    let timer: number
    async function poll() {
      try {
        const next = (await readAutomation()).alarm
        if (stopped) return
        alarm = next
        armed = next.state !== 'off'
        lost = false
        if (next.state === 'alert') beep()
      } catch {
        if (stopped) return
        lost = armed
      }
      timer = window.setTimeout(poll, 2000)
    }
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })

  let en = $derived($lang === 'en')
</script>

<svelte:window onpointerdown={unlock} onkeydown={unlock} />

{#if lost}
  <div role="alert">{en ? 'Alarm lost contact with the host.' : 'Alarme sem contato com o host.'}</div>
{:else if alarm?.state === 'alert'}
  <div role="alert">
    <b>{en ? 'ALERT' : 'ALERTA'}</b>
    {#each alarm.threats.slice(0, 3) as threat}
      <span>{threat.name} · {threat.why === 'near' ? range(threat.distance_m) : threat.why === 'attacking_me' ? (en ? 'attacking you' : 'atacando você') : (en ? 'targeting you' : 'mirando em você')}</span>
    {/each}
    <button onclick={() => setAutomation({ alarm: false }).then(next => alarm = next.alarm)}>{en ? 'Turn alarm off' : 'Desligar alarme'}</button>
  </div>
{/if}

<style>
  div { position:fixed; left:50%; bottom:16px; transform:translateX(-50%); z-index:20; display:flex; flex-wrap:wrap; justify-content:center; align-items:center; gap:12px; max-width:calc(100vw - 32px); padding:10px 16px; border:2px solid var(--warning); border-radius:8px; background:var(--panel); color:var(--warning) }
</style>
