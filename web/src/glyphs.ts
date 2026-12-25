export const glyphs = {
  factory: 'M3 21V10l6 4v-4l6 4V4h5v17zM8 17h2M13 17h2',
  map: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15',
  sliders: 'M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M10 16v4',
  pick: 'M4 9c5-6 11-6 16 0M12 5v16',
  bell: 'M6 17V11a6 6 0 0 1 12 0v6l2 2H4zM10 22h4',
  pin: 'M12 21s7-6 7-12a7 7 0 0 0-14 0c0 6 7 12 7 12zM12 11a2 2 0 1 0 0-4 2 2 0 0 0 0 4',
  note: 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M19 5l-3 3M8 16l-3 3',
  down: 'M6 9l6 6 6-6',
} as const

export type Glyphs = keyof typeof glyphs
