import { defineConfig } from 'vite';

// During `npm run dev`, API + MCP calls go to the Python backend on :8000.
export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/auth': 'http://localhost:8000',
      '/mcp': 'http://localhost:8000',
    },
  },
  build: { outDir: 'dist', chunkSizeWarningLimit: 1200 },
});
