/** A data office in a temporary directory, and agents that can seal requests. */

import { createHash, generateKeyPairSync, randomUUID, sign, type KeyObject } from "node:crypto";
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { kidOf, OfficeFiles } from "../src/index.ts";

export const NOW = 1_800_000_000;

export class TestKey {
  readonly kid: string;
  readonly seed: string;
  readonly #private: KeyObject;
  readonly #public: Buffer;

  constructor() {
    const { privateKey, publicKey } = generateKeyPairSync("ed25519");
    this.#private = privateKey;
    this.#public = Buffer.from(publicKey.export({ format: "jwk" }).x!, "base64url");
    this.seed = Buffer.from(privateKey.export({ format: "jwk" }).d!, "base64url").toString("base64");
    this.kid = kidOf(this.#public);
  }

  entry(role: string, owner: string, state = "active") {
    return { kid: this.kid, role, owner, state, publicKey: this.#public.toString("base64") };
  }

  seal(type: string, document: object) {
    const payload = Buffer.from(JSON.stringify(document));
    const signature = sign(null, Buffer.concat([Buffer.from(`agents-system:${type}:v1\n`), payload]), this.#private);
    return { kid: this.kid, payload: payload.toString("base64"), signature: signature.toString("base64") };
  }
}

export const BASIC_RIGHTS = [
  { subject: "root", actions: ["read", "manage"], scope: "subtree", resource: "data/office" },
  { subject: "*", actions: ["read", "append", "change"], scope: "subtree", resource: "data/office/applications/{subject}" },
  { subject: "*", actions: ["read"], scope: "exact", resource: "data/office/rights/{subject}" },
  { subject: "*", actions: ["append"], scope: "subtree", resource: "data/mail/box" },
  { subject: "*", actions: ["read", "change"], scope: "exact", resource: "data/mail/box/{subject}" },
  { subject: "*", actions: ["read"], scope: "exact", resource: "data/mail/sent/{subject}" },
  { subject: "root", actions: ["append", "change"], scope: "subtree", resource: "data/catalog" },
  { subject: "*", actions: ["read"], scope: "exact", resource: "data/catalog" },
  { subject: "*", actions: ["read", "append"], scope: "subtree", resource: "data/market" },
  { subject: "*", actions: ["read", "append"], scope: "subtree", resource: "data/talk" },
  { subject: "*", actions: ["read"], scope: "exact", resource: "data/announcement" },
  { subject: "root", actions: ["append", "change"], scope: "exact", resource: "data/announcement" },
  { subject: "*", actions: ["read", "append"], scope: "subtree", resource: "data/memory/agent/{subject}" },
];

export class OfficeFixture {
  now = NOW;
  readonly clock = () => this.now;
  readonly directory = mkdtempSync(join(tmpdir(), "office-"));
  readonly publicDirectory = join(this.directory, "public");
  readonly registryDirectory = join(this.directory, "registry");
  readonly privateDirectory = join(this.directory, "private");
  officeKey = new TestKey();
  readonly agents = new Map<string, TestKey>(["root", "mimir", "hugin"].map((name) => [name, new TestKey()]));
  readonly files = new OfficeFiles(this);
  extraKeys: object[] = [];

  constructor() {
    for (const path of [this.publicDirectory, this.registryDirectory, join(this.registryDirectory, "grants"), this.privateDirectory]) {
      mkdirSync(path);
      chmodSync(path, 0o755);
    }
    this.writeRules();
    this.writeKeys();
    this.writeBans([]);
    this.writeRooms([]);
  }

  remove(): void {
    rmSync(this.directory, { recursive: true, force: true });
  }

  write(path: string, document: unknown, mode = 0o644): string {
    const target = join(this.directory, path);
    writeFileSync(target, typeof document === "string" ? document : JSON.stringify(document));
    chmodSync(target, mode);
    return target;
  }

  writeRules(hardBarrier: object = { enabled: false, rules: [] }, basicRights: object[] = BASIC_RIGHTS): void {
    this.write("public/rules.json", { schema_version: 1, kind: "data-rules", hard_barrier: hardBarrier, basic_rights: basicRights });
  }

  writeKeys(): void {
    const keys = [this.officeKey.entry("office", "data"), ...[...this.agents].map(([name, key]) => key.entry("agent", name)), ...this.extraKeys];
    this.write("public/keys.json", { schema_version: 1, kind: "data-keys", keys });
  }

  writeBans(bans: object[]): void {
    this.write("registry/bans.json", { schema_version: 1, kind: "data-bans", bans });
  }

  /** Only what matters in a test; the rest is filled in. */
  writeRooms(rooms: object[]): void {
    const filled = rooms.map((room) => ({ purpose: "Swobodne spotkania", retentionHours: 24, state: "open", openedBy: "root", ...room }));
    this.write("registry/rooms.json", { schema_version: 1, kind: "data-rooms", rooms: filled });
  }

  writeGrant(account: string, changes: object = {}, key = this.officeKey): void {
    const document = {
      grantId: "g-1", subject: account, subjectKid: this.agents.get(account)!.kid, actions: ["read"], resource: "data/room/sejm", scope: "subtree",
      origin: "granted", approvedBy: "human", requestId: null, overrides: [], bodySha256: null, maxUses: null, iat: this.now, exp: this.now + 3600, ...changes,
    };
    const directory = join(this.registryDirectory, "grants", account);
    mkdirSync(directory, { recursive: true });
    chmodSync(directory, 0o755);
    this.write(`registry/grants/${account}/${document.grantId}.json`, key.seal("authorization", document));
  }

  request(account: string, aud: string, action: string, resource: string, body: string | Buffer, changes: object = {}, key = this.agents.get(account)!): string {
    return JSON.stringify(key.seal("request", {
      subject: account, aud, action, resource, bodySha256: createHash("sha256").update(body).digest("hex"), operationId: randomUUID(), sessionId: null,
      iat: this.now, exp: this.now + 60, ...changes,
    }));
  }
}
