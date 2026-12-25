import assert from 'node:assert/strict'
import test from 'node:test'
import { amount, duration, toQueue, whole, type Schema } from '../src/craft.js'

test('amounts read at a glance', () => {
  assert.equal(amount(627134.2, 'kg'), '627 t')
  assert.equal(amount(5736.7, 'kg'), '5.737 kg')
  assert.equal(amount(12.34, 'kg', 'en'), '12.3 kg')
  assert.equal(amount(1041, 'units', 'en'), '1,041')
})

test('durations and typed quantities', () => {
  assert.equal(duration(75), '1 min')
  assert.equal(duration(1815), '30 min')
  assert.equal(duration(7260), '2 h 1 min')
  assert.deepEqual([whole(NaN), whole(-3), whole(2.6), whole(9e9)], [1, 1, 3, 1_000_000])
})

test('making all tracked items queues each once, the ready ones first', () => {
  const schemas = (['missing', 'chain', 'unknown', 'now', 'now'] as const)
    .map((state, i): Schema => ({ recipe_id: i, state, name: `S${i}` }))
  const jobs = [{ item: 's4', done: false }, { item: 'S3', done: true }]
  assert.deepEqual(toQueue(schemas, jobs, { 1: 5 }), [
    { item: 'S3', quantity: 1 }, { item: 'S1', quantity: 5 }, { item: 'S0', quantity: 1 }])
  assert.equal(toQueue(schemas, Array(19).fill({ item: 'x', done: false }), {}).length, 1)
})
