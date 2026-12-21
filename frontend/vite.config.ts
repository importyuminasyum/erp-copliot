import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  publicDir: mode === 'internal' ? false : 'public',
  plugins: [react(), mode === 'internal' && {
    name: 'exclude-demo-recordings',
    enforce: 'pre' as const,
    resolveId(id) { if (id.startsWith('./mock/')) return '\0empty-recording' },
    load(id) { if (id === '\0empty-recording') return 'export default {}' },
  }],
}))
