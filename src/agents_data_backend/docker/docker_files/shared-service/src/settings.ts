import { readFileSync } from "node:fs";

/** NAME, or the content of the file named by NAME_FILE: passwords come from files, never from the environment. */
export function setting(name: string, fallback: string): string {
  const path = process.env[`${name}_FILE`];
  return path === undefined ? process.env[name] ?? fallback : readFileSync(path, "utf8").trim();
}
