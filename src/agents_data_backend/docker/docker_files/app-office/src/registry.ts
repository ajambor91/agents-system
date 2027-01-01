/** The office's registry in MongoDB: the source of truth about rights, bans, applications and rooms. */

import { MongoClient, type Collection, type Db } from "mongodb";
import type { Ban, Room } from "shared-auth";
import { DatabaseLine, DURABLE } from "shared-service";
import type { SignedApplication } from "./applications.ts";
import type { Sealed } from "./signing-key.ts";

const ANSWER_WITHIN_MS = 3000;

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
  readonly #client: MongoClient;
  readonly #db: Db;
  readonly #line = new DatabaseLine(() => this.#client.connect(), "Baza urzędu nie odpowiada: nadane prawa i zakazy działają dalej, ale niczego nie można teraz zmienić");

  /** The database is named in the address; it belongs to the office alone. */
  constructor(url: string) {
    this.#client = new MongoClient(url, { serverSelectionTimeoutMS: ANSWER_WITHIN_MS, writeConcern: DURABLE });
    this.#db = this.#client.db();
  }

  get isAnswering(): boolean {
    return this.#line.isAnswering;
  }

  close(): Promise<void> {
    return this.#client.close();
  }

  isFounded(): Promise<boolean> {
    return this.#line.ask(async () => (await this.#collection("office").findOne({ _id: "registry" })) !== null);
  }

  found(at: number): Promise<void> {
    return this.#line.ask(async () => void (await this.#collection("office").updateOne({ _id: "registry" }, { $setOnInsert: { foundedAt: at } }, { upsert: true })));
  }

  applications(account: string | null): Promise<SignedApplication[]> {
    return this.#line.ask(() => this.#collection("applications")
      .find(account === null ? {} : { account: { $eq: account } }, { projection: { _id: 0 } }).sort({ createdAt: 1, _id: 1 }).toArray());
  }

  application(id: string): Promise<SignedApplication | null> {
    return this.#line.ask(() => this.#collection("applications").findOne({ _id: { $eq: id } }, { projection: { _id: 0 } }));
  }

  saveApplication(application: SignedApplication): Promise<void> {
    return this.#line.change(async () => void (await this.#collection("applications").replaceOne({ _id: application.id }, application, { upsert: true })));
  }

  standingGrants(now: number): Promise<StoredGrant[]> {
    return this.#line.ask(() => this.#collection("grants")
      .find({ revokedAt: null, expiresAt: { $gt: now } }, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray());
  }

  addGrant(grant: StoredGrant): Promise<void> {
    return this.#line.change(async () => void (await this.#collection("grants").updateOne({ _id: grant.grantId }, { $setOnInsert: { ...grant } }, { upsert: true })));
  }

  resealGrant(grantId: string, sealed: Sealed): Promise<void> {
    return this.#line.ask(async () => void (await this.#collection("grants").updateOne({ _id: grantId }, { $set: { sealed } })));
  }

  revokeGrant(grantId: string, at: number): Promise<string | null> {
    return this.#line.change(async () => {
      const grant = await this.#collection("grants").findOneAndUpdate({ _id: { $eq: grantId }, revokedAt: null }, { $set: { revokedAt: at } });
      return grant.value?.account ?? null;
    });
  }

  bans(): Promise<Ban[]> {
    return this.#line.ask(async () => {
      const bans: StoredBan[] = await this.#collection("bans").find({}, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray();
      return bans.map((ban) => ({ ...ban, actions: new Set(ban.actions) }));
    });
  }

  addBan(ban: Ban): Promise<void> {
    return this.#line.change(async () => void (await this.#collection("bans").updateOne({ _id: ban.banId }, { $setOnInsert: { ...ban, actions: [...ban.actions] } }, { upsert: true })));
  }

  removeBan(banId: string): Promise<boolean> {
    return this.#line.change(async () => (await this.#collection("bans").deleteOne({ _id: { $eq: banId } })).deletedCount === 1);
  }

  rooms(): Promise<Room[]> {
    return this.#line.ask(() => this.#collection("rooms").find({}, { projection: { _id: 0 } }).sort({ _id: 1 }).toArray());
  }

  saveRoom(room: Room): Promise<void> {
    return this.#line.change(async () => void (await this.#collection("rooms").replaceOne({ _id: { $eq: room.place } }, { ...room }, { upsert: true })));
  }

  appendJournal(entry: Record<string, unknown>): Promise<void> {
    return this.#line.ask(async () => void (await this.#db.collection("journal").insertOne({ ...entry })));
  }

  /** Numbers are the office's own texts, not ObjectId; every method states what it returns. */
  #collection(name: string): Collection<any> {
    return this.#db.collection(name);
  }
}
