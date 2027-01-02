/**
 * Copies on disk of the rights, bans and rooms that stand, for every service to read:
 *
 *   <registry>/bans.json
 *   <registry>/rooms.json
 *   <registry>/grants/<account>/<number>.json
 *
 * They keep the services judging while the database is down. Files are replaced
 * whole, so a service never reads half of one.
 */

import { randomBytes } from "node:crypto";
import { chmodSync, closeSync, existsSync, fchmodSync, fsyncSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, rmSync, writeSync } from "node:fs";
import { dirname, join } from "node:path";
import type { Ban, Room } from "shared-auth";
import type { Sealed } from "./signing-key.ts";

export interface GrantCopy {
  readonly grantId: string;
  readonly account: string;
  readonly sealed: Sealed;
}

export class DiskCopies {
  readonly #directory: string;

  constructor(directory: string) {
    this.#directory = directory;
    makeDirectory(join(directory, "grants"));
    if (!existsSync(join(directory, "bans.json"))) this.#writeBans([]);
    // An office founded before there were rooms has no such file.
    if (!existsSync(join(directory, "rooms.json"))) this.#writeRooms([]);
  }

  /** Make the disk say exactly this. A new ban comes before a new right. */
  replace(bans: readonly Ban[], rooms: readonly Room[], grants: readonly GrantCopy[]): void {
    this.#writeBans(bans);
    this.#writeRooms(rooms);
    const wanted = new Set<string>();
    for (const { account, grantId, sealed } of grants) {
      const directory = join(this.#directory, "grants", account);
      const path = join(directory, `${grantId}.json`);
      makeDirectory(directory);
      write(path, sealed);
      wanted.add(path);
    }
    for (const account of readdirSync(join(this.#directory, "grants"))) {
      for (const name of readdirSync(join(this.#directory, "grants", account))) {
        const path = join(this.#directory, "grants", account, name);
        if (!wanted.has(path)) rmSync(path);
      }
    }
  }

  #writeBans(bans: readonly Ban[]): void {
    write(join(this.#directory, "bans.json"), { schema_version: 1, kind: "data-bans", bans: bans.map((ban) => ({ ...ban, actions: [...ban.actions] })) });
  }

  #writeRooms(rooms: readonly Room[]): void {
    write(join(this.#directory, "rooms.json"), { schema_version: 1, kind: "data-rooms", rooms });
  }
}

function makeDirectory(path: string): void {
  mkdirSync(path, { recursive: true });
  chmodSync(path, 0o755);
}

function write(path: string, document: unknown): void {
  const content = `${JSON.stringify(document, null, 2)}\n`;
  if (existsSync(path) && readFileSync(path, "utf8") === content) return;
  const temporary = join(dirname(path), `.${randomBytes(6).toString("hex")}.tmp`);
  try {
    const descriptor = openSync(temporary, "wx", 0o600);
    try {
      writeSync(descriptor, content);
      fchmodSync(descriptor, 0o644);
      fsyncSync(descriptor);
    } finally {
      closeSync(descriptor);
    }
    renameSync(temporary, path);
  } finally {
    rmSync(temporary, { force: true });
  }
}
