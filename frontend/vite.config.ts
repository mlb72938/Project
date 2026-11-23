import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 開發時將 /api 代理到 FastAPI；VITE_API_PROXY 可在 docker compose 中覆寫
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": process.env.VITE_API_PROXY ?? "http://localhost:8000",
    },
  },
  build: {
    rollupOptions: {
      output: {
        // Vite 8（Rolldown）只支援函式形式的 manualChunks
        manualChunks(id: string) {
          if (/[\\/]node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/.test(id)) return "react";
          if (/[\\/]node_modules[\\/](recharts|recharts-scale|victory-vendor|d3-[^\\/]+)[\\/]/.test(id)) return "charts";
        },
      },
    },
  },
});
