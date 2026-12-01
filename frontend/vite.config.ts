import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// 서버(백엔드)가 받는 유일한 출처. 개발 서버의 화면에서 보낸 요청도 이 출처로 보이게 한다.
const BACKEND_ORIGIN = 'http://127.0.0.1:47800';

export default defineConfig({
  plugins: [react()],
  // 빌드한 파일은 백엔드가 서버 루트(/)에서 제공한다.
  base: '/',
  build: {
    outDir: '../backend/figurevault/static',
    emptyOutDir: true,
    // CSP의 img-src가 data: 주소를 막으므로 자산을 data: 주소로 넣지 않는다.
    assetsInlineLimit: 0,
  },
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': {
        target: BACKEND_ORIGIN,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq, req) => {
            // 개발 서버의 화면에서 보낸 요청만 바꾼다. 다른 사이트가 이 포트로 보낸 요청은
            // 출처를 그대로 두어 백엔드가 거절하게 한다.
            if (req.headers.origin === `http://${req.headers.host}`) {
              proxyReq.setHeader('Origin', BACKEND_ORIGIN);
            }
          });
        },
      },
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
