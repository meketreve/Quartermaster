import type { Component } from 'svelte'
import type { Glyphs } from './glyphs'

export interface View {
  name: string
  description: string
  hash: string
  glyph: Glyphs
  load: () => Promise<{ default: Component }>
}

export const views: View[] = [
  { name: 'Industry', description: 'Schemas, queue and facilities', hash: '#industry', glyph: 'factory', load: () => import('./Industry.svelte') },
  { name: 'Atlas', description: 'Known systems', hash: '#atlas', glyph: 'map', load: () => import('./Atlas.svelte') },
  { name: 'Ops', description: 'Events and ship actions', hash: '#ops', glyph: 'sliders', load: () => import('./Ops.svelte') },
]

export const viewFor = (hash: string): View => views.find(view => view.hash === hash) ?? views[0]
