import { defineConfig } from "vite";

export default defineConfig({
  server: {
    // IPv4 explicite : sinon Node résout "localhost" en ::1 et main2.py
    // (qui teste 127.0.0.1:5173) croit que Vite n'a pas démarré.
    host: "127.0.0.1",
    port: 5173,
    // Échouer plutôt que basculer sur 5174 : JARVIS ouvre toujours 5173.
    strictPort: true,
  },
  build: {
    outDir: "dist",
  },
});
