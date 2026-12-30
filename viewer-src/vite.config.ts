import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The page is opened from a folder, where browsers run no modules: everything goes into one plain
// script. `public/viewer.html` loads it; it is copied as it is. `html` also holds `manifest.json` and
// the license, which are written by hand: so it is not emptied. The names of the built files stay.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../html",
    emptyOutDir: false,
    target: "es2022",
    cssCodeSplit: false,
    chunkSizeWarningLimit: 1000, // kB; it is read from the disk
    rolldownOptions: {
      input: "src/main.tsx",
      output: {
        format: "iife",
        entryFileNames: "viewer/js/viewer.js",
        assetFileNames: "viewer/css/viewer[extname]",
      },
    },
  },
});
