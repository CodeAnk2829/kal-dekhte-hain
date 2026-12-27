import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The built pages are kept in Git, so the app runs without Node.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../../apps/local/src/local_app/web/static",
    emptyOutDir: true,
    assetsInlineLimit: 0, // the page's rules allow only files from the app itself
    modulePreload: { polyfill: false },
    rollupOptions: {
      output: {
        entryFileNames: "assets/app.js",
        assetFileNames: (file) => (file.names[0]?.endsWith(".css") ? "assets/app.css" : "assets/[name][extname]"),
      },
    },
  },
  test: { environment: "jsdom", include: ["tests/**/*.test.tsx"] },
});
