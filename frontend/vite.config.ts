import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Prefer IPv4: Node often resolves "localhost" to ::1, which can ECONNREFUSED
// when the API is only reachable on 127.0.0.1 (common with Docker Desktop).
const target = process.env.VITE_PROXY_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 3000,
    proxy: { "/api": target },
  },
  preview: { host: "0.0.0.0", port: 3000 },
});
