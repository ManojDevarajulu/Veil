import { defineConfig } from "vite";
import { hardenBundle } from "./plugins/hardenBundle.ts";

export default defineConfig({
  plugins: [hardenBundle()],
  build: {
    outDir: "../veil/web",
    emptyOutDir: true,
    // The polyfill is not needed by any browser this targets.
    modulePreload: { polyfill: false },
  },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
