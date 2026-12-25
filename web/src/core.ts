import { readable } from 'svelte/store'

export { default as Workspace } from './Workspace.svelte'

/** False while the tab is in the background: pages stop asking then. */
export const visible = readable(true, set => {
  const update = () => set(document.visibilityState === 'visible')
  update()
  document.addEventListener('visibilitychange', update)
  return () => document.removeEventListener('visibilitychange', update)
})

/** A distance in metres, in the unit that reads best. */
export function range(metres: number | null | undefined): string {
  if (metres == null) return '—'
  if (metres < 1000) return `${Math.round(metres)} m`
  if (metres < 1e9) return `${Number((metres / 1000).toPrecision(4))} km`
  return `${(metres / 1e9).toFixed(2)}M km`
}
