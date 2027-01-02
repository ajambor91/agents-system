import type { Ban, Room } from "shared-auth";
import { OperationError } from "shared-service";
import type { SignedApplication } from "../src/applications.ts";
import type { Registry, StoredGrant } from "../src/registry.ts";
import type { Sealed } from "../src/signing-key.ts";

/** The registry's behaviour without a database; the same tests also run over MongoDB (TEST_MONGO_URL). */
export class MemoryRegistry implements Registry {
  isDown = false;
  journal: Record<string, unknown>[] = [];
  stored = new Map<string, SignedApplication>();
  grants = new Map<string, StoredGrant>();
  standingBans = new Map<string, Ban>();
  catalogue = new Map<string, Room>();
  #founded = false;

  async isFounded() { return this.#ask(() => this.#founded); }
  async found() { this.#ask(() => (this.#founded = true)); }
  async applications(account: string | null) { return this.#ask(() => [...this.stored.values()].filter((item) => account === null || item.account === account)); }
  async application(id: string) { return this.#ask(() => this.stored.get(id) ?? null); }
  async saveApplication(application: SignedApplication) { this.#ask(() => this.stored.set(application.id, application)); }
  async standingGrants(now: number) { return this.#ask(() => [...this.grants.values()].filter((grant) => grant.revokedAt === null && grant.expiresAt > now)); }
  async addGrant(grant: StoredGrant) { this.#ask(() => this.grants.has(grant.grantId) || this.grants.set(grant.grantId, grant)); }
  async resealGrant(grantId: string, sealed: Sealed) { this.#ask(() => this.grants.set(grantId, { ...this.grants.get(grantId)!, sealed })); }
  async revokeGrant(grantId: string, at: number) {
    return this.#ask(() => {
      const grant = this.grants.get(grantId);
      if (grant === undefined || grant.revokedAt !== null) return null;
      this.grants.set(grantId, { ...grant, revokedAt: at });
      return grant.account;
    });
  }
  async bans() { return this.#ask(() => [...this.standingBans.values()]); }
  async addBan(ban: Ban) { this.#ask(() => this.standingBans.has(ban.banId) || this.standingBans.set(ban.banId, ban)); }
  async removeBan(banId: string) { return this.#ask(() => this.standingBans.delete(banId)); }
  async rooms() { return this.#ask(() => [...this.catalogue.values()].sort((one, other) => (one.place < other.place ? -1 : 1))); }
  async saveRoom(room: Room) { this.#ask(() => this.catalogue.set(room.place, room)); }
  async appendJournal(entry: Record<string, unknown>) { this.#ask(() => this.journal.push(entry)); }

  /** An empty database in place of the old one. */
  lose(): void {
    this.#founded = false;
    for (const map of [this.stored, this.grants, this.standingBans, this.catalogue]) map.clear();
  }

  #ask<T>(question: () => T): T {
    if (this.isDown) throw new OperationError("DATABASE_UNAVAILABLE", "down");
    return question();
  }
}
