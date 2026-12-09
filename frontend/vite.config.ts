import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import * as cesiumPluginModule from 'vite-plugin-cesium'

const vitePluginCesium =
  (cesiumPluginModule as any).default

export default defineConfig({
  plugins: [
    react(),
    vitePluginCesium(),
  ],
})
