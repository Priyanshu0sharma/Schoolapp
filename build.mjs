import { build } from "esbuild";

await build({
  entryPoints: ["school/realtime-browser.mjs"],
  outfile: "public/realtime-browser.js",
  bundle: true,
  format: "esm",
  minify: true,
  target: "es2022",
  logLevel: "info",
});
console.log("CampusDesk Neon Realtime browser bundle ready.");
