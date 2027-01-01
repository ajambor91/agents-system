/**
 * Read-only view of the data office's files, the twin of src/lib/office/office_files.py.
 *
 *   <public>/rules.json                hard barrier and basic rights; read once, when a service starts
 *   <public>/keys.json                 public keys
 *   <registry>/bans.json               bans
 *   <registry>/rooms.json              rooms of the forum
 *   <registry>/grants/<account>/       sealed authorizations, one file each
 *
 * Every service reads them itself, for every request: a ban works at once, and
 * rights already given keep working while the office is down.
 */

import { closeSync, constants, fstatSync, lstatSync, openSync, readdirSync, readFileSync, type Stats } from "node:fs";
import { dirname, join } from "node:path";
import { HardBarrier } from "./barrier.ts";
import { SUBJECT } from "./consts.ts";
import { parseBan, parseBasicRight, type Ban, type BasicRight } from "./decision.ts";
import type { AuthorizationDocument } from "./documents.ts";
import { ConfigurationInvalid, Refused } from "./errors.ts";
import { KeyRegistry } from "./keys.ts";
import { parseRoom, type Room } from "./rooms.ts";
import { openSeal } from "./seal.ts";
import { hasExactly, matches } from "./values.ts";

const MAX_FILE_BYTES = 1024 * 1024;
const WRITABLE_BY_OTHERS = 0o022;

export interface OfficeDirectories {
  readonly publicDirectory: string;
  readonly registryDirectory: string;
}

/** Grants whose seal holds; the others give nothing and are named with the reason. */
export interface Grants {
  readonly valid: AuthorizationDocument[];
  readonly ignored: Record<string, string>;
}

export class OfficeFiles {
  readonly #public: string;
  readonly #registry: string;

  constructor(directories: OfficeDirectories) {
    this.#public = directories.publicDirectory;
    this.#registry = directories.registryDirectory;
  }

  rules(): { barrier: HardBarrier; basicRights: BasicRight[] } {
    const document = readDocument(join(this.#public, "rules.json"), "data-rules", ["hard_barrier", "basic_rights"]);
    return { barrier: new HardBarrier(document.hard_barrier), basicRights: listOf(document.basic_rights, "basic_rights").map(parseBasicRight) };
  }

  keys(): KeyRegistry {
    return new KeyRegistry(listOf(readDocument(join(this.#public, "keys.json"), "data-keys", ["keys"]).keys, "keys"));
  }

  bans(): Ban[] {
    return listOf(readDocument(join(this.#registry, "bans.json"), "data-bans", ["bans"]).bans, "bans").map(parseBan);
  }

  rooms(): Room[] {
    return listOf(readDocument(join(this.#registry, "rooms.json"), "data-rooms", ["rooms"]).rooms, "rooms").map(parseRoom);
  }

  grants(subject: string, keys: KeyRegistry, now: number): Grants {
    const grants: Grants = { valid: [], ignored: {} };
    if (!matches(SUBJECT, subject)) return grants;
    const directory = join(this.#registry, "grants", subject);
    for (const name of namesIn(directory)) {
      const sealed = readJson(join(directory, name));
      if (sealed === undefined) continue; // revoked in this very moment
      try {
        grants.valid.push(openSeal("authorization", sealed, keys, now).document);
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        grants.ignored[name.slice(0, -".json".length)] = error.code;
      }
    }
    return grants;
  }

  accountsWithGrants(): string[] {
    return readdirSync(join(this.#registry, "grants"), { withFileTypes: true }).filter((entry) => entry.isDirectory()).map((entry) => entry.name).sort();
  }
}

function namesIn(directory: string): string[] {
  try {
    checkDirectory(directory);
    return readdirSync(directory).filter((name) => name.endsWith(".json") && !name.startsWith(".")).sort();
  } catch (error) {
    if (isMissing(error)) return [];
    throw error;
  }
}

function readDocument(path: string, kind: string, fields: string[]): Record<string, unknown> {
  const document = readJson(path);
  if (document === undefined) throw new ConfigurationInvalid(`${path} is missing; create the data office: sudo asystem data-office init --run`);
  if (!hasExactly(document, ["schema_version", "kind", ...fields]) || document.schema_version !== 1 || document.kind !== kind) {
    throw new ConfigurationInvalid(`${path}: not a ${kind} document of version 1`);
  }
  return document;
}

/** undefined when there is no such file. */
function readJson(path: string): unknown {
  let descriptor: number;
  try {
    checkDirectory(dirname(path));
    descriptor = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  } catch (error) {
    if (isMissing(error)) return undefined;
    throw error;
  }
  try {
    const status = fstatSync(descriptor);
    if (!status.isFile()) throw new ConfigurationInvalid(`${path}: wrong kind of file`);
    checkOwner(path, status);
    if (status.size > MAX_FILE_BYTES) throw new ConfigurationInvalid(`${path}: too large`);
    try {
      return JSON.parse(readFileSync(descriptor, "utf8"));
    } catch (error) {
      throw new ConfigurationInvalid(`${path}: not JSON: ${String(error)}`);
    }
  } finally {
    closeSync(descriptor);
  }
}

function checkDirectory(path: string): void {
  const status = lstatSync(path);
  if (!status.isDirectory()) throw new ConfigurationInvalid(`${path}: wrong kind of file`);
  checkOwner(path, status);
}

/** Whoever else could write here could give himself any right. */
function checkOwner(path: string, status: Stats): void {
  if (status.uid !== 0 && status.uid !== process.geteuid!()) throw new ConfigurationInvalid(`${path}: must belong to root`);
  if ((status.mode & WRITABLE_BY_OTHERS) !== 0) throw new ConfigurationInvalid(`${path}: writable by others`);
}

function listOf(value: unknown, name: string): unknown[] {
  if (!Array.isArray(value)) throw new ConfigurationInvalid(`${name} must be a list`);
  return value;
}

function isMissing(error: unknown): boolean {
  return (error as NodeJS.ErrnoException).code === "ENOENT";
}
