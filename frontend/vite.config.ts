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
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom"],
          charts: ["recharts"],
        },
      },
    },
  },
});
