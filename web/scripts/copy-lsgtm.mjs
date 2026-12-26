import { cpSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const webRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(webRoot, "..", "src", "lsgtm");
const destination = join(webRoot, "api", "_lib", "lsgtm");

if (!existsSync(source)) {
  if (existsSync(destination)) {
    console.log("Using existing web/api/_lib/lsgtm copy.");
    process.exit(0);
  }
  throw new Error("Could not find ../src/lsgtm to bundle into the Vercel Python function.");
}

rmSync(join(webRoot, "api", "_lib"), { recursive: true, force: true });
mkdirSync(join(webRoot, "api", "_lib"), { recursive: true });
cpSync(source, destination, { recursive: true });
console.log("Copied src/lsgtm into web/api/_lib/lsgtm");
