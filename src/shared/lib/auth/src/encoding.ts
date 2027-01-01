import { createHash } from "node:crypto";

export function toBase64(data: Uint8Array): string {
  return Buffer.from(data).toString("base64");
}

/** null for anything that toBase64 would not have written; Buffer.from alone skips wrong characters. */
export function fromBase64(text: unknown): Buffer | null {
  if (typeof text !== "string") return null;
  const data = Buffer.from(text, "base64");
  return data.toString("base64") === text ? data : null;
}

export function sha256Hex(data: Uint8Array | string): string {
  return createHash("sha256").update(data).digest("hex");
}
