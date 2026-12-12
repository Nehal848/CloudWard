import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

function localDevConfigPlugin() {
  return {
    name: 'cloudward-local-dev-config',
    configureServer(server) {
      server.middlewares.use('/config.json', (_req, res) => {
        res.statusCode = 200;
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ mode: 'local', apiBaseUrl: '' }));
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), localDevConfigPlugin()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8080',
    },
  },
});
