const icons = {
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2l-2 2v1M12 17v.1',
  factory: 'M3 21V4h4l1 9 6-4v4l7-4v12H3M7 17h1m4 0h1m4 0h1',
  product: 'M12 2 3 7v10l9 5 9-5V7L12 2M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
  customer: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a6 6 0 0 1 6-5h4a6 6 0 0 1 6 5v2',
  search: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6',
  refresh: 'M20 9a8 8 0 1 0 0 6M20 3v6h-6',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  home: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  impact: 'M3 9h6v6H3zM15 3h6v6h-6zM15 15h6v6h-6zM9 12h3V6h3M12 12v6h3',
  flow: 'M3 4h7v5H3zM14 15h7v5h-7zM10 6.5h8a3 3 0 0 1 0 6H6a2.5 2.5 0 0 0 0 5h8',
  quality: 'M3 3v18h18M7 15l4-5 4 2 6-7',
  bom: 'M12 3 2 8l10 5 10-5zM2 12l10 5 10-5M2 16l10 5 10-5',
  chat: 'M21 14a4 4 0 0 1-4 4H9l-6 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4zM7 9h10M7 13h6',
  scan: 'M3 8V4h5M16 4h5v4M3 16v4h5M16 20h5v-4M4 12h16M8 8h8M8 16h8',
  compare: 'M3 4h7v16H3zM14 4h7v16h-7zM6 9h1M6 13h1M17 9h1M17 13h1',
  agent: 'M14 3H5v18h14V8zM14 3v5h5M8 14l3 3 5-6',
  requests: 'M10 4H4v16h16v-6M19 2l3 3-11 11-4 1 1-4z',
  audit: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2',
  accuracy: 'M20 12a8 8 0 1 1-8-8M15 12a3 3 0 1 1-3-3M12 12l9-9M17 3v4h4',
}

export default function Icon({ name, size = 18 }: { name: keyof typeof icons; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={icons[name]} />
  </svg>
}
