import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.DIMDRAFT_API_PROXY || "http://127.0.0.1:8420";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 8422,
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  preview: {
    port: 8422,
  },
});
