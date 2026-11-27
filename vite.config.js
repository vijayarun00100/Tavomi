import {defineConfig, loadEnv} from 'vite';
import react from '@vitejs/plugin-react';
import {fileURLToPath} from 'node:url';

const soundModule = fileURLToPath(new URL('./src/svgSound.web.js', import.meta.url));
const webSound = {
  name: 'svg-browser-touch',
  setup(build) {
    build.onResolve({filter: /NativeSvgSoundModule$/}, args => {
      if (args.importer.includes('react-native-svg') && args.path === '../fabric/NativeSvgSoundModule') return {path: soundModule};
    });
  },
};

export default defineConfig(({mode}) => {
  const env = loadEnv(mode, process.cwd(), '');
  return {
    plugins: [react()],
    resolve: {
      alias: [
        {find: /^react-native$/, replacement: 'react-native-web'},
        // react-native-svg references Android's click-sound module from its shared touch handler.
        {find: /^\.\.\/fabric\/NativeSvgSoundModule$/, replacement: soundModule},
      ],
      extensions: ['.web.jsx', '.web.js', '.web.tsx', '.web.ts', '.jsx', '.js', '.tsx', '.ts', '.json'],
    },
    optimizeDeps: {esbuildOptions: {plugins: [webSound], define: {global: 'globalThis'}, resolveExtensions: ['.web.jsx', '.web.js', '.web.tsx', '.web.ts', '.jsx', '.js', '.tsx', '.ts', '.json']}},
    define: {global: 'globalThis', __DEV__: JSON.stringify(mode === 'development')},
    server: {
      watch: {ignored: ['**/private/**', '**/android/**', '**/ios/**', '**/server/**', '**/docs/**']},
      proxy: {'/api': env.TAVOMI_PROXY_TARGET || 'http://127.0.0.1:8765'},
      fs: {deny: ['.env', '.env.*', '*.{crt,pem}', '**/.git/**', '**/private/**', '**/*.sqlite*', '**/server/**', '**/docs/**', '**/ios/**', '**/android/**']},
    },
    build: {outDir: 'dist'},
  };
});
