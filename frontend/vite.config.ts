import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // Pointing at the GCP cloud backend (24/7), reverse-proxied through nginx
      // on the standard ports (80 / 443). Swap to 'http://localhost:8000' and
      // 'ws://localhost:8000' to develop against a local uvicorn.
      '/api': 'http://35.243.152.248',
      '/ws': { target: 'ws://35.243.152.248', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
  },
});
