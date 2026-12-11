import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  // Only used by `npm run dev`; the built dashboard is served by the API itself.
  server: { proxy: { "/decisions": api, "/emails": api, "/assumptions": api, "/health": api } },
});
