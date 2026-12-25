import { mount } from 'svelte'
import Alarm from './Alarm.svelte'
import './theme.css'

const target = document.getElementById('app')!
// The overlay is the same address with its own hash, in a window of its own.
const page = location.hash === '#overlay' ? import('./Overlay.svelte') : import('./App.svelte')
void page.then(module => mount(module.default, { target }))
mount(Alarm, { target: document.body })
