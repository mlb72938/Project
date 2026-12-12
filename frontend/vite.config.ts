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
    rolldownOptions: {
      output: {
        // Rolldown 的分組會把相依模組一起收進同一個 chunk：react 的優先順序較高，
        // 才不會因為 recharts 依賴 react 而被收進 charts，讓每個頁面（含登入頁）都要下載圖表套件
        codeSplitting: {
          groups: [
            { name: "react", test: /[\\/]node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/, priority: 2 },
            { name: "charts", test: /[\\/]node_modules[\\/](recharts|recharts-scale|victory-vendor|d3-[^\\/]+)[\\/]/, priority: 1 },
          ],
        },
      },
    },
  },
});
