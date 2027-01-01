/** The office's registry in MongoDB: the source of truth about rights, bans, applications and rooms. */

import type { Ban, Room } from "shared-auth";
import type { Mongo } from "shared-mongo";
import type { SignedApplication } from "./applications.ts";
import type { Sealed } from "./signing-key.ts";

export interface StoredGrant {
  readonly grantId: string;
  readonly account: string;
  readonly sealed: Sealed;
  readonly expiresAt: number;
  /** A revoked right stays in the registry, so that nothing gives it back by accident. */
  readonly revokedAt: number | null;
}

export interface Registry {
  /** false for an empty database, for example after its volume was lost. */
  isFounded(): Promise<boolean>;
  found(at: number): Promise<void>;
  applications(account: string | null): Promise<SignedApplication[]>;
  application(id: string): Promise<SignedApplication | null>;
  saveApplication(application: SignedApplication): Promise<void>;
  /** Neither revoked nor expired. */
  standingGrants(now: number): Promise<StoredGrant[]>;
  /** A right with this number that is already there stays as it is. */
  addGrant(grant: StoredGrant): Promise<void>;
  resealGrant(grantId: string, sealed: Sealed): Promise<void>;
  /** The account that held it, or null when no such right stands. */
  revokeGrant(grantId: string, at: number): Promise<string | null>;
  bans(): Promise<Ban[]>;
  addBan(ban: Ban): Promise<void>;
  removeBan(banId: string): Promise<boolean>;
  rooms(): Promise<Room[]>;
  /** In place of the room that has this address, if there is one. */
  saveRoom(room: Room): Promise<void>;
  appendJournal(entry: Record<string, unknown>): Promise<void>;
}

type StoredBan = Omit<Ban, "actions"> & { actions: string[] };

export class MongoRegistry implements Registry {
  readonly #mongo: Mongo;

  /** Its database belongs to the office alone. */
  constructor(mongo: Mongo) {
    this.#mongo = mongo;
  }

  isFounded(): Promise<boolean> {
    return this.#mongo.ask(async () => (await this.#mongo.collection("office").findOne({ _id: "registry" })) !== null);
  }

  found(at: number): Promise<void> {
    return this.#mongo.ask(async () => void (await this.#mongo.collection("office").updateOne({ _id: "registry" }, { $setOnInsert: { foundedAt: at } }, { upsert: true })));
  }

  applications(account: string | null): Promise<SignedApplication[]> {
    return this.#mongo.ask(() => this.#mongo.collection("applications")
      .find(account === null ? {} : { account: { $eq: account } }, { projection: { _id: 0 } }).sort({ createdAt: 1, _id: 1 }).toArray());
  }

  application(id: string): Promise<SignedApplication | null> {
    return this.#mongo.ask(() => this.#mongo.collection("applications").findOne({ _id: { $eq: id } }, { projection: { _id: 0 } }));
  }

  saveApplication(application: SignedApplication): Promise<void> {
    return this.#mongo.change(async () => void (await this.#mongo.collection("applications").replaceOne({ _id: application.id }, application, { upsert: true })));
  }

  standingGrants(now: number): Promise<StoredGrant[]> {
    return this.#mongo.ask(() => this.#mongo.collection("grants")
      .find({ revokedAt: null, expiresAt: { $gt: now } }, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray());
  }

  addGrant(grant: StoredGrant): Promise<void> {
    return this.#mongo.change(async () => void (await this.#mongo.collection("grants").updateOne({ _id: grant.grantId }, { $setOnInsert: { ...grant } }, { upsert: true })));
  }

  resealGrant(grantId: string, sealed: Sealed): Promise<void> {
    return this.#mongo.ask(async () => void (await this.#mongo.collection("grants").updateOne({ _id: grantId }, { $set: { sealed } })));
  }

  revokeGrant(grantId: string, at: number): Promise<string | null> {
    return this.#mongo.change(async () => {
      const grant = await this.#mongo.collection("grants").findOneAndUpdate({ _id: { $eq: grantId }, revokedAt: null }, { $set: { revokedAt: at } });
      return grant.value?.account ?? null;
    });
  }

  bans(): Promise<Ban[]> {
    return this.#mongo.ask(async () => {
      const bans: StoredBan[] = await this.#mongo.collection("bans").find({}, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray();
      return bans.map((ban) => ({ ...ban, actions: new Set(ban.actions) }));
    });
  }

  addBan(ban: Ban): Promise<void> {
    return this.#mongo.change(async () => void (await this.#mongo.collection("bans").updateOne({ _id: ban.banId }, { $setOnInsert: { ...ban, actions: [...ban.actions] } }, { upsert: true })));
  }

  removeBan(banId: string): Promise<boolean> {
    return this.#mongo.change(async () => (await this.#mongo.collection("bans").deleteOne({ _id: { $eq: banId } })).deletedCount === 1);
  }

  rooms(): Promise<Room[]> {
    return this.#mongo.ask(() => this.#mongo.collection("rooms").find({}, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray());
  }

  saveRoom(room: Room): Promise<void> {
    return this.#mongo.change(async () => void (await this.#mongo.collection("rooms").replaceOne({ _id: { $eq: room.place } }, { ...room }, { upsert: true })));
  }

  appendJournal(entry: Record<string, unknown>): Promise<void> {
    return this.#mongo.ask(async () => void (await this.#mongo.collection("journal").insertOne({ ...entry })));
  }
}
