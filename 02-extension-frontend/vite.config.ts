import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv, type Plugin } from 'vite';

/**
 * Los content scripts de MV3 no pueden ser módulos ES con chunks compartidos, así que cada punto
 * de entrada se empaqueta por separado como IIFE autocontenido:
 *   vite build --mode content      -> dist/content.js
 *   vite build --mode background   -> dist/serviceWorker.js
 * (sufijo "-debug" = sin minificar y con sourcemap).
 */
type Target = 'content' | 'background';

const root = fileURLToPath(new URL('.', import.meta.url));

const ENTRIES: Record<Target, { entry: string; name: string; file: string }> = {
  content: { entry: 'src/content/index.ts', name: 'HCAIContent', file: 'content.js' },
  background: { entry: 'src/background/serviceWorker.ts', name: 'HCAIBackground', file: 'serviceWorker.js' },
};

/**
 * Copia el manifiesto a dist/. Si VITE_API_BASE_URL apunta a un backend desplegado (por ejemplo, en Render),
 * agrega su origen a host_permissions para que el service worker pueda llamarlo.
 */
function copyManifest(outDir: string, apiBaseUrl: string | undefined): Plugin {
  return {
    name: 'hcai-copy-manifest',
    closeBundle() {
      mkdirSync(resolve(root, outDir), { recursive: true });
      const manifest = JSON.parse(readFileSync(resolve(root, 'manifest.json'), 'utf8'));
      if (apiBaseUrl) {
        const origen = `${new URL(apiBaseUrl).origin}/*`;
        if (!manifest.host_permissions.includes(origen)) manifest.host_permissions.push(origen);
      }
      writeFileSync(resolve(root, outDir, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
    },
  };
}

export default defineConfig(({ mode }) => {
  const target: Target = mode.startsWith('background') ? 'background' : 'content';
  const debug = mode.endsWith('-debug');
  const { entry, name, file } = ENTRIES[target];
  // HCAI_OUT_DIR permite compilar el demo local (dist-demo) sin sobrescribir la compilación del piloto (dist).
  const outDir = process.env.HCAI_OUT_DIR ?? 'dist';
  const env = { ...loadEnv(mode, root, 'VITE_'), ...process.env };

  return {
    plugins: [react(), copyManifest(outDir, env.VITE_API_BASE_URL)],
    // En modo "lib" Vite no sustituye process.env.NODE_ENV; React lo necesita resuelto.
    define: {
      'process.env.NODE_ENV': JSON.stringify(debug ? 'development' : 'production'),
    },
    build: {
      outDir,
      emptyOutDir: target === 'content',
      target: 'chrome110',
      minify: debug ? false : 'esbuild',
      sourcemap: debug ? 'inline' : false,
      cssCodeSplit: false,
      lib: {
        entry: resolve(root, entry),
        formats: ['iife'],
        name,
        fileName: () => file,
      },
    },
  };
});
