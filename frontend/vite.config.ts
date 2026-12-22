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
  build: {
    rolldownOptions: {
      output: {
        manualChunks(id: string) {
          if (id.includes('node_modules/react/') || id.includes('node_modules/react-dom/')) {
            return 'react-vendor'
          }
          if (id.includes('node_modules/recharts') || id.includes('node_modules/d3-') || id.includes('node_modules/victory-vendor')) {
            return 'charts-vendor'
          }
          if (id.includes('node_modules/framer-motion')) {
            return 'motion-vendor'
          }
          if (id.includes('node_modules/lucide-react')) {
            return 'icons-vendor'
          }
          return undefined
        },
      },
    },
  },
})
