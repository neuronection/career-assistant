import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: Number(process.env.VITE_PORT ?? 3100),
    strictPort: true,
    // Keep the browser Host/Origin pair intact: auth-kit refresh validates
    // the desktop/local listener origin against the browser Origin, so
    // rewriting Host to 127.0.0.1:8100 behind a localhost:3100 Vite origin
    // would 403 every refresh/CSRF recovery. Server/web dev exports
    // CAREER_PUBLIC_URL for the configured-origin branch.
    proxy: {
      "/api": {
        target: process.env.CA_API_PROXY ?? "http://127.0.0.1:8100",
        changeOrigin: false,
      },
      "/mcp": {
        target: process.env.CA_API_PROXY ?? "http://127.0.0.1:8100",
        changeOrigin: false,
      },
    },
  },
});
