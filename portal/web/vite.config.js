import { defineConfig } from 'vite'
import {fileURLToPath} from 'node:url'
import vue from '@vitejs/plugin-vue'
export default defineConfig({ plugins: [vue()], resolve: {alias: {three: fileURLToPath(new URL('./node_modules/three/build/three.module.js', import.meta.url))}}, server: { proxy: { '/api': 'http://127.0.0.1:18350' } } })
