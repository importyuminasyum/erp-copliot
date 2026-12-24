import { defineConfig } from 'vite'
import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'

const local = path => fileURLToPath(new URL(path,import.meta.url))
export default defineConfig({
  plugins: [vue()],
  build: { rollupOptions: { input: { index:local('./index.html'), welcome:local('./welcome/index.html') } } },
  resolve: { alias: { three: local('./node_modules/three/build/three.module.js') } },
  server: { proxy: { '/api': 'http://127.0.0.1:18350' } }
})
