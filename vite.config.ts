import { resolve } from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  root: resolve(import.meta.dirname, 'static/src'),
  base: '/static/dist/',
  resolve: {
    alias: {
      '@': resolve(import.meta.dirname, 'static/src'),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    origin: 'http://127.0.0.1:5173',
    cors: true,
  },
  build: {
    outDir: resolve(import.meta.dirname, 'static/dist'),
    emptyOutDir: true,
    manifest: 'manifest.json',
    rollupOptions: {
      input: {
        main: resolve(import.meta.dirname, 'static/src/main.tsx'),
      },
    },
  },
});
