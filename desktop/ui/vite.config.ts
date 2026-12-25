import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': process.env.COMFIO_DEV_BACKEND || 'http://127.0.0.1:17930',
      '/logo.png': process.env.COMFIO_DEV_BACKEND || 'http://127.0.0.1:17930',
      '/icon.ico': process.env.COMFIO_DEV_BACKEND || 'http://127.0.0.1:17930',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});
