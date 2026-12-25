import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// `npm run dev` shows the pages as you edit them, with data from a running host.
export default defineConfig({
  plugins: [svelte()],
  server: { proxy: { '/api': { target: 'http://127.0.0.1:8751', changeOrigin: true } } },
  build: { outDir: '../src/quartermaster/static', emptyOutDir: true },
})
