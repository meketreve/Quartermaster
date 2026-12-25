import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ordered, type System } from '../src/atlas.js'

const system = (name: string, distance_ly: number, metallic?: number): System => ({
  id: distance_ly, name, distance_ly, stargate_jumps: null, visited: metallic !== undefined,
  details: metallic === undefined ? null : {
    potential: 1, potential_label: null, composition: { Metallic: metallic },
    infestation: null, infestation_label: null, facts: [],
  },
})

test('unknown resources sort last and ties use distance', () => {
  const list = [system('far', 30), system('rich', 20, 0.4), system('near', 10), system('poor', 5, 0.1)]
  assert.deepEqual(ordered(list, 'Metallic', '').map(s => s.name), ['rich', 'poor', 'near', 'far'])
  assert.deepEqual(ordered(list, 'distance', ' AR ').map(s => s.name), ['near', 'far'])
})
