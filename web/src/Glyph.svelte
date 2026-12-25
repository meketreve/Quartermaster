<script lang="ts">
  import { glyphs, type Glyphs } from './glyphs'
  let { name, size = 17 }: { name: Glyphs; size?: number } = $props()
</script>

<svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d={glyphs[name]} />
</svg>
