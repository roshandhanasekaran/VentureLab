/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import { readFileSync } from "node:fs";
import { defineConfig, type Plugin } from "vite";

function snapshotPages(): Plugin {
  return {
    name: "public-benchmark-deep-links",
    apply: "build",
    enforce: "post",
    generateBundle(_options, bundle) {
      if (process.env.VITE_BENCHMARK_SNAPSHOT_ONLY !== "true") return;
      const index = bundle["index.html"];
      if (index?.type !== "asset")
        throw new Error("Missing snapshot entry point");
      const json = new URL(
        "../../dashboard/public/benchmarks.json",
        import.meta.url,
      );
      const snapshot: { cases: { id: string }[] } = JSON.parse(
        readFileSync(json, "utf8"),
      );
      const routes = [
        "benchmarks",
        ...["products", "financials", "evidence", "checks"].map(
          (page) => "benchmarks/" + page,
        ),
      ];
      for (const record of snapshot.cases) {
        if (!/^[a-z0-9-]+$/.test(record.id))
          throw new Error("Invalid benchmark product path");
        routes.push("benchmarks/products/" + record.id);
      }
      for (const route of routes) {
        this.emitFile({
          type: "asset",
          fileName: route + "/index.html",
          source: index.source,
        });
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), snapshotPages()],
  test: {
    environment: "jsdom",
    setupFiles: "./src/test-setup.ts",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
  },
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": process.env.VENTURELAB_DEV_API_ORIGIN || "http://127.0.0.1:8000",
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (
            id.includes("node_modules/echarts") ||
            id.includes("node_modules/zrender")
          ) {
            return "echarts";
          }
          if (
            id.includes("node_modules/react-dom") ||
            id.includes("/node_modules/react/")
          ) {
            return "react";
          }
        },
      },
    },
  },
});
