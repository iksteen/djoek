import fs from 'node:fs'
import path from 'node:path'
import type { Plugin } from 'vite'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vuetify from 'vite-plugin-vuetify'

function authConfigPlugin(): Plugin {
  const authConfigPath = path.resolve(__dirname, '../auth-config.json')

  return {
    name: 'auth-config-dev-proxy',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/auth-config.json', (_req, res) => {
        if (!fs.existsSync(authConfigPath)) {
          res.statusCode = 404
          res.end('auth-config.json not found')
          return
        }

        res.setHeader('Content-Type', 'application/json')
        res.end(fs.readFileSync(authConfigPath))
      })
    },
  }
}

export default defineConfig(({ mode }) => ({
  base: mode === 'production' ? '/booth/' : '/',
  plugins: [
    vue(),
    vuetify({ autoImport: true }),
    authConfigPlugin(),
  ],
  server: {
    port: 5173,
    proxy: {
      '/api/': {
        target: 'http://localhost:8001',
        rewrite: (requestPath) => requestPath.replace(/^\/api\//, '/'),
      },
      '/player': {
        target: 'http://localhost:8001',
      },
      '/mpd.ogg': {
        target: 'http://localhost:8000',
      },
    },
  },
}))
