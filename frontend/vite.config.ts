import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The API serves the result, so no Node is needed to run Jarvis
  build: { outDir: "../backend/app/web", emptyOutDir: true },
  server: { proxy: { "/api": { target: "http://localhost:8000", headers: { origin: "http://localhost:8000" } } } },
});
