import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The console is built into the Python package (src/aops/server/web-next) so an install needs no Node.
// Fixed names: the server adds ?v=<version> to app.js and style.css for cache busting.
export default defineConfig({
  base: '/web-next/',
  plugins: [react({ jsxImportSource: '@emotion/react', babel: { plugins: ['@emotion/babel-plugin'] } })],
  build: {
    outDir: '../src/aops/server/web-next',
    emptyOutDir: true,
    sourcemap: false,
    chunkSizeWarningLimit: 6000,
    rollupOptions: {
      input: 'src/main.tsx',
      output: {
        entryFileNames: 'app.js',
        assetFileNames: (info) => (info.names?.[0]?.endsWith('.css') ? 'style.css' : 'assets/[name][extname]'),
        inlineDynamicImports: true,
      },
    },
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});
