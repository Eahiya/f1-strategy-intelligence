import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // The Vercel project and local runs set REACT_APP_API_URL; keep reading it.
  envPrefix: ['VITE_', 'REACT_APP_'],
  server: { port: 3000 },
  preview: { port: 3000 },
  build: { outDir: 'build' },
  test: { globals: true, include: ['src/**/*.test.js'] },
});
