import { readdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { isolatedKernelProxy } from './isolated-kernel-proxy.mjs';

const action = process.argv[2];
if (action !== 'build' && action !== 'serve') {
  throw new Error('Expected isolated-vite.mjs build or serve');
}
const serverOptions = action === 'serve'
  ? { proxy: isolatedKernelProxy(process.env.ONTOCORE_E2E_KERNEL_PORT) }
  : undefined;

const workspace = fileURLToPath(new URL('../', import.meta.url));
const root = join(workspace, 'apps', 'web-antd');
const dependencyRoot = join(workspace, 'node_modules');
// Vben's plugins find a package manifest and load dotenv relative to process.cwd().
// Use a checked package directory while Vite still resolves the real app root.
const isolatedCwd = join(workspace, 'internal', 'vite-config');
if (readdirSync(isolatedCwd).some((name) => /^\.env(?:\.|$)/i.test(name))) {
  throw new Error('The isolated Vite working directory must not contain dotenv files');
}
process.chdir(isolatedCwd);
for (const name of Object.keys(process.env)) {
  if (name.startsWith('VITE_')) delete process.env[name];
}

const require = createRequire(new URL('../internal/vite-config/package.json', import.meta.url));
const vite = await import(pathToFileURL(require.resolve('vite')).href);
const config = {
  root,
  configFile: join(root, 'vite.config.ts'),
  envDir: false,
  envFile: false,
  server: serverOptions,
  mode: action === 'build' ? 'production' : 'development',
  cacheDir: join(dependencyRoot, '.cache', 'ontocore-isolated-vite'),
  build: { outDir: join(dependencyRoot, '.cache', 'ontocore-isolated-dist') },
  define: {
    'import.meta.env.VITE_APP_NAMESPACE': JSON.stringify('ontocore-isolated'),
    'import.meta.env.VITE_BASE': JSON.stringify('/'),
    'import.meta.env.VITE_ROUTER_HISTORY': JSON.stringify('hash'),
  },
  plugins: [{
    name: 'ontocore-isolated-title',
    transformIndexHtml: {
      order: 'pre',
      handler: (html) => html.replace('%VITE_APP_TITLE%', 'OntoCore'),
    },
  }],
};

if (action === 'build') {
  await vite.build(config);
} else {
  const server = await vite.createServer(config);
  await server.listen();
  server.printUrls();
}
