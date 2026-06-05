import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // Pointing at the GCP cloud backend (24/7). Swap to 'http://localhost:8000'
      // and ws://localhost:8000 if you want to develop against a local uvicorn.
      '/api': 'http://34.148.215.33:8000',
      '/ws': { target: 'ws://34.148.215.33:8000', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
  },
});
