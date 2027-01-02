/** Use cases of the data office: rights, bans, applications and the catalogue of rooms. */

import { randomBytes } from "node:crypto";
import {
  ConfigurationInvalid, isPlace, isResource, isWithin, MAX_PURPOSE, MAX_RETENTION_HOURS, openSeal, parseBan, Refused, type AuthorizationDocument,
  type Ban, type BasicRight, type Clock, type OfficeFiles, type PublicKey, type Room,
} from "shared-auth";
import { OperationError } from "shared-service";
import { isGenuine, signApplication, stateOf, type Application, type SignedApplication } from "./applications.ts";
import type { DiskCopies, GrantCopy } from "./copies.ts";
import type { Registry } from "./registry.ts";
import type { SigningKey } from "./signing-key.ts";
import { Agent, Human, type User } from "./users.ts";

const DAY = 24 * 3600;
const MAX_DAYS = 365;
const MAX_WAITING_APPLICATIONS = 5;
const DAYS_TO_DECIDE = 14;
const DAYS_TO_COLLECT = 30;
const MAX_REASON = 1000;
const ACTIONS = ["read", "append", "change", "delete", "manage"];
const OFFICE = "data";
/** Rights over the office itself are never given away. */
const OWN_BRANCH = "data/office";

export interface Wish {
  readonly actions: string[];
  readonly resource: string;
  readonly scope: string;
  readonly days: number;
}

export interface Rights {
  readonly grants: AuthorizationDocument[];
  readonly dead: { grantId: string; account: string; code: string }[];
  readonly bans: Ban[];
}

export interface OfficeParts {
  readonly files: OfficeFiles;
  readonly registry: Registry;
  readonly copies: DiskCopies;
  /** Read again when a human has changed the office's key. */
  readonly readKey: () => SigningKey;
  readonly clock: Clock;
}

export class Office {
  readonly #files: OfficeFiles;
  readonly #registry: Registry;
  readonly #copies: DiskCopies;
  readonly #readKey: () => SigningKey;
  #key: SigningKey;
  readonly #clock: Clock;
  readonly #humans: ReadonlySet<string>;
  #lastChange: Promise<unknown> = Promise.resolve();

  constructor({ files, registry, copies, readKey, clock }: OfficeParts) {
    this.#files = files;
    this.#registry = registry;
    this.#copies = copies;
    this.#readKey = readKey;
    this.#clock = clock;
    this.#humans = humansOf(files.rules().basicRights);
    this.#key = this.#activeOfficeKey();
  }

  /** A human is whoever decides about rights: rules.json names them, a grant never can. Everybody else is an agent. */
  user(account: string): User {
    return this.#humans.has(account) ? new Human(account) : new Agent(account);
  }

  /** Bring the copies on disk to what the registry says; run regularly, it also heals an interrupted change. */
  synchronize(): Promise<void> {
    return this.#inTurn(() => this.#publish());
  }

  // Applications

  apply(account: string, wish: Wish, reason: string): Promise<Application> {
    checkWish(wish);
    if (reason.trim() === "" || reason.length > MAX_REASON) throw new OperationError("BAD_VALUE", `Powód musi mieć od 1 do ${MAX_REASON} znaków`);
    return this.#change(async () => {
      const now = this.#clock();
      const waiting = (await this.applications(account)).filter((item) => item.state === "OPEN" || item.state === "APPROVED");
      if (waiting.length >= MAX_WAITING_APPLICATIONS) throw new OperationError("TOO_MANY_APPLICATIONS", `Naraz może czekać najwyżej ${MAX_WAITING_APPLICATIONS} wniosków`);
      return this.#save("applied", account, {
        id: newId("w"), account, actions: wish.actions, resource: wish.resource, scope: wish.scope as Application["scope"], days: wish.days,
        reason: reason.trim(), createdAt: now, state: "OPEN", expiresAt: now + DAYS_TO_DECIDE * DAY, decidedAt: null, note: null, lifts: [], grantId: null,
      });
    });
  }

  async applications(account: string | null): Promise<Application[]> {
    const [now, keys] = [this.#clock(), this.#files.keys()];
    const genuine = (await this.#registry.applications(account)).filter((item) => isGenuine(item, keys) || void warnOfForgery(item));
    return genuine.map((item) => ({ ...item, state: stateOf(item, now) }));
  }

  approve(by: string, id: string, lifts: string[]): Promise<Application> {
    return this.#change(async () => {
      const application = await this.#application(id, "OPEN");
      await this.#checkLifts(application.account, application.resource, lifts);
      const now = this.#clock();
      return this.#save("approved", by, { ...application, state: "APPROVED", lifts, decidedAt: now, expiresAt: now + DAYS_TO_COLLECT * DAY });
    });
  }

  reject(by: string, id: string, note: string): Promise<Application> {
    return this.#change(async () =>
      this.#save("rejected", by, { ...await this.#application(id, "OPEN"), state: "REJECTED", note: note.trim() || null, decidedAt: this.#clock() }));
  }

  /** The right that was approved, no more. Coming twice gives the same right and does not prolong it. */
  collect(account: string, kid: string, id: string): Promise<Application> {
    return this.#change(async () => {
      const application = await this.#genuineApplication(id);
      if (application?.account !== account) throw new OperationError("NOT_FOUND", `${account} nie ma wniosku ${id}`);
      const state = stateOf(application, this.#clock());
      if (state === "COLLECTED") return application;
      if (state !== "APPROVED") throw new OperationError("NOT_APPROVED", `Wniosek jest w stanie ${state}`);
      // The number of the right follows from the application, so an interrupted collection leaves one right, not two.
      const grantId = `g-${id.slice(2)}`;
      await this.#give(grantId, account, kid, application, application.lifts, id);
      return this.#save("collected", account, { ...application, state: "COLLECTED", grantId });
    });
  }

  // Rights and bans

  /** What the services see at this moment. */
  rights(account: string | null): Rights {
    const keys = this.#files.keys();
    const rights: Rights = { grants: [], dead: [], bans: this.#files.bans().filter((ban) => account === null || ban.subject === "*" || ban.subject === account) };
    for (const holder of account === null ? this.#files.accountsWithGrants() : [account]) {
      const { valid, ignored } = this.#files.grants(holder, keys, this.#clock());
      const kid = keys.activeKeyOf("agent", holder)?.kid;
      for (const grant of valid) {
        if (grant.subjectKid === kid) rights.grants.push(grant);
        else rights.dead.push({ grantId: grant.grantId, account: holder, code: "OTHER_KEY" });
      }
      rights.dead.push(...Object.entries(ignored).map(([grantId, code]) => ({ grantId, account: holder, code })));
    }
    return rights;
  }

  /** What stands in the way of a wish; the human sees it before deciding. */
  async bansMeeting(account: string, resource: string): Promise<Ban[]> {
    return (await this.#registry.bans()).filter((ban) => (ban.subject === "*" || ban.subject === account) && meet(ban.resource, resource));
  }

  grant(by: string, account: string, wish: Wish, lifts: string[]): Promise<AuthorizationDocument> {
    checkWish(wish);
    return this.#change(async () => {
      await this.#checkLifts(account, wish.resource, lifts);
      const kid = this.#activeKey(account).kid;
      const grantId = newId("g");
      await this.#registry.appendJournal({ at: this.#clock(), event: "granted", by, grantId, account, ...onlyWish(wish), lifts });
      return this.#give(grantId, account, kid, wish, lifts, null);
    });
  }

  revoke(by: string, grantId: string): Promise<string> {
    return this.#change(async () => {
      await this.#registry.appendJournal({ at: this.#clock(), event: "revoked", by, grantId });
      const account = await this.#registry.revokeGrant(grantId, this.#clock());
      if (account === null) throw new OperationError("NOT_FOUND", `Nie ma prawa o numerze ${grantId}`);
      return account;
    });
  }

  ban(by: string, subject: string, actions: string[], resource: string, reason: string): Promise<Ban> {
    checkResource(resource);
    if ((subject === "*" || this.user(subject).decidesAboutRights) && meet(resource, OWN_BRANCH)) {
      throw new OperationError("BAD_VALUE", "Ten zakaz zamknąłby człowiekowi drogę do urzędu; podaj węższą gałąź albo konto agenta");
    }
    let ban: Ban;
    try {
      ban = parseBan({ banId: newId("b"), subject, actions, resource, reason: reason.trim() });
    } catch (error) {
      throw new OperationError("BAD_VALUE", `Zakaz jest źle opisany: ${(error as Error).message}`);
    }
    return this.#change(async () => {
      await this.#registry.appendJournal({ at: this.#clock(), event: "banned", by, ...ban, actions: [...ban.actions] });
      await this.#registry.addBan(ban);
      return ban;
    });
  }

  unban(by: string, banId: string): Promise<void> {
    return this.#change(async () => {
      await this.#registry.appendJournal({ at: this.#clock(), event: "unbanned", by, banId });
      if (!await this.#registry.removeBan(banId)) throw new OperationError("NOT_FOUND", `Nie ma zakazu o numerze ${banId}`);
    });
  }

  // Rooms

  /** Opens a room, or changes what is said about one. The same wish again changes nothing. */
  openRoom(by: string, place: string, purpose: string, retentionHours: number): Promise<Room> {
    if (!isPlace(place)) throw new OperationError("BAD_VALUE", "Adres izby to market/NAZWA albo room/NAZWA; nazwa to małe litery bez ogonków, cyfry, _ i -");
    if (purpose.trim() === "" || purpose.trim().length > MAX_PURPOSE) throw new OperationError("BAD_VALUE", `Opis izby musi mieć od 1 do ${MAX_PURPOSE} znaków`);
    if (retentionHours < 1 || retentionHours > MAX_RETENTION_HOURS) throw new OperationError("BAD_VALUE", `Wpisy mogą żyć od 1 do ${MAX_RETENTION_HOURS} godzin`);
    return this.#change(async () => {
      const rooms = await this.#registry.rooms();
      const openedBy = rooms.find((room) => room.place === place)?.openedBy ?? by;
      const room: Room = { place, purpose: purpose.trim(), retentionHours, state: "open", openedBy };
      this.user(by).checkOpening(room, rooms);
      return this.#saveRoom("room_opened", by, room);
    });
  }

  /** What was said there can still be read until it expires. */
  closeRoom(by: string, place: string): Promise<Room> {
    return this.#change(async () => {
      const room = (await this.#registry.rooms()).find((one) => one.place === place);
      if (room === undefined) throw new OperationError("NOT_FOUND", `Nie ma izby ${place}`);
      this.user(by).checkClosing(room);
      return this.#saveRoom("room_closed", by, { ...room, state: "closed" });
    });
  }

  async #saveRoom(event: string, by: string, room: Room): Promise<Room> {
    await this.#registry.appendJournal({ at: this.#clock(), event, by, room });
    await this.#registry.saveRoom(room);
    return room;
  }

  /** The registry first, then the copies the services read. What the registry has taken is never reported as undone. */
  #change<T>(change: () => Promise<T>): Promise<T> {
    return this.#inTurn(async () => {
      const value = await change();
      try {
        await this.#publish();
      } catch (error) {
        console.error("[authorization_officium] saved, but the services do not see it yet", error);
        throw new OperationError("NOT_PUBLISHED", "Zapisane w rejestrze, ale usługi jeszcze tego nie widzą. Nie powtarzaj: urząd sam ponawia próbę co pół minuty");
      }
      return value;
    });
  }

  /** One at a time. */
  #inTurn<T>(work: () => Promise<T>): Promise<T> {
    const result = this.#lastChange.then(async () => {
      if (this.#files.keys().get(this.#key.kid)?.state !== "active") this.#key = this.#activeOfficeKey();
      if (!await this.#registry.isFounded()) await this.#foundRegistry();
      return work();
    });
    this.#lastChange = result.catch(() => undefined);
    return result;
  }

  #activeOfficeKey(): SigningKey {
    const key = this.#readKey();
    const known = this.#files.keys().get(key.kid);
    if (known?.role !== "office" || known.owner !== OFFICE || known.state !== "active") {
      throw new ConfigurationInvalid("The office's key is not the active one in keys.json");
    }
    return key;
  }

  /** An empty database takes over what the disk still knows; it must not wipe the rights, bans and rooms away. */
  async #foundRegistry(): Promise<void> {
    const [now, keys, bans, rooms] = [this.#clock(), this.#files.keys(), this.#files.bans(), this.#files.rooms()];
    for (const ban of bans) await this.#registry.addBan(ban);
    for (const room of rooms) await this.#registry.saveRoom(room);
    const grants = this.#files.accountsWithGrants().flatMap((account) => this.#files.grants(account, keys, now).valid);
    for (const grant of grants) await this.#store(grant);
    await this.#registry.appendJournal({ at: now, event: "founded", by: "authorization_officium", bans: bans.length, rooms: rooms.length, grants: grants.length });
    await this.#registry.found(now);
  }

  async #publish(): Promise<void> {
    const [now, keys] = [this.#clock(), this.#files.keys()];
    const copies: GrantCopy[] = [];
    for (const { grantId, sealed } of await this.#registry.standingGrants(now)) {
      try {
        // The names of files come from the sealed document, never from the plain fields beside it.
        const { document } = openSeal("authorization", sealed, keys, now);
        const kid = this.#kidNow(document, (old) => keys.get(old)?.state === "retiring");
        const isCurrent = sealed.kid === this.#key.kid && kid === document.subjectKid;
        const current = isCurrent ? sealed : this.#key.seal({ ...document, subjectKid: kid });
        if (!isCurrent) await this.#registry.resealGrant(grantId, current);
        copies.push({ grantId: document.grantId, account: document.subject, sealed: current });
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        console.warn(`[authorization_officium] right ${grantId} gives nothing: code=${error.code}`);
      }
    }
    this.#copies.replace(await this.#registry.bans(), await this.#registry.rooms(), copies);
  }

  /** Rights follow an ordinary change of an agent's key; after a theft they die with the old one. */
  #kidNow(grant: AuthorizationDocument, isRetiring: (kid: string) => boolean): string | null {
    if (grant.subjectKid === null || !isRetiring(grant.subjectKid)) return grant.subjectKid;
    return this.#files.keys().activeKeyOf("agent", grant.subject)?.kid ?? grant.subjectKid;
  }

  async #give(grantId: string, account: string, kid: string, wish: Wish, lifts: string[], requestId: string | null): Promise<AuthorizationDocument> {
    const now = this.#clock();
    const document: AuthorizationDocument = {
      grantId, subject: account, subjectKid: kid, actions: wish.actions, resource: wish.resource, scope: wish.scope as AuthorizationDocument["scope"],
      origin: requestId === null ? "granted" : "requested", approvedBy: "human", requestId, overrides: lifts, bodySha256: null, maxUses: null,
      iat: now, exp: now + wish.days * DAY,
    };
    await this.#store(document);
    return document;
  }

  #store(document: AuthorizationDocument): Promise<void> {
    return this.#registry.addGrant({
      grantId: document.grantId, account: document.subject, sealed: this.#key.seal(document), expiresAt: document.exp, revokedAt: null,
    });
  }

  #activeKey(account: string): PublicKey {
    const key = this.#files.keys().activeKeyOf("agent", account);
    if (key === undefined) throw new OperationError("NO_SUCH_AGENT", `${account} nie ma klucza; nadaje go: sudo asystem data-office register --account ${account}`);
    return key;
  }

  async #application(id: string, wanted: string): Promise<Application> {
    const application = await this.#genuineApplication(id);
    if (application === null) throw new OperationError("NOT_FOUND", `Nie ma wniosku o numerze ${id}`);
    const state = stateOf(application, this.#clock());
    if (state !== wanted) throw new OperationError("ALREADY_DECIDED", `Wniosek jest w stanie ${state}`);
    return application;
  }

  async #genuineApplication(id: string): Promise<Application | null> {
    const application = await this.#registry.application(id);
    if (application === null || (application.id === id && isGenuine(application, this.#files.keys()))) return application;
    warnOfForgery(application);
    return null;
  }

  async #checkLifts(account: string, resource: string, lifts: string[]): Promise<void> {
    const standing = (await this.bansMeeting(account, resource)).map((ban) => ban.banId);
    const unknown = lifts.filter((banId) => !standing.includes(banId));
    if (unknown.length > 0) throw new OperationError("BAD_VALUE", `Taki zakaz tu nie stoi: ${unknown.join(", ")}`);
    if (new Set(lifts).size !== lifts.length) throw new OperationError("BAD_VALUE", "Ten sam zakaz podano dwa razy");
  }

  /** The journal first: a trace without a change is better than a change without a trace. */
  async #save(event: string, by: string, application: Application): Promise<Application> {
    const signed = signApplication(application, this.#key);
    await this.#registry.appendJournal({ at: this.#clock(), event, by, application: signed });
    await this.#registry.saveApplication(signed);
    return application;
  }
}

function humansOf(basicRights: readonly BasicRight[]): ReadonlySet<string> {
  const humans = basicRights.filter((right) => right.actions.has("manage") && right.scope === "subtree" && isWithin(OWN_BRANCH, right.resource)).map((right) => right.subject);
  if (humans.length === 0 || humans.includes("*")) {
    throw new ConfigurationInvalid(`rules.json must name who decides about rights: a basic right to manage the branch ${OWN_BRANCH}, for named accounts only`);
  }
  return new Set(humans);
}

function checkWish({ actions, resource, scope, days }: Wish): void {
  if (actions.length === 0 || new Set(actions).size !== actions.length || !actions.every((action) => ACTIONS.includes(action))) {
    throw new OperationError("BAD_VALUE", `Czynności to: ${ACTIONS.join(", ")}`);
  }
  checkResource(resource);
  if (scope !== "exact" && scope !== "subtree") throw new OperationError("BAD_VALUE", "Zakres to exact albo subtree");
  if (isWithin(resource, OWN_BRANCH) || (scope === "subtree" && isWithin(OWN_BRANCH, resource))) {
    throw new OperationError("BAD_VALUE", `Praw do ${OWN_BRANCH} się nie nadaje; podaj węższą gałąź`);
  }
  if (!Number.isInteger(days) || days < 1 || days > MAX_DAYS) throw new OperationError("BAD_VALUE", `Liczba dni musi być od 1 do ${MAX_DAYS}`);
}

function checkResource(resource: string): void {
  if (!isResource(resource) || !isWithin(resource, OFFICE)) throw new OperationError("BAD_VALUE", `To nie jest zasób tego urzędu: ${resource}. Wzór: data/room/sejm`);
}

function onlyWish({ actions, resource, scope, days }: Wish): Wish {
  return { actions, resource, scope, days };
}

function meet(one: string, other: string): boolean {
  return isWithin(one, other) || isWithin(other, one);
}

function warnOfForgery(application: SignedApplication): void {
  console.warn(`[authorization_officium] application ${String(application.id)} was changed past the office and does not count`);
}

/** Long enough never to come twice: a right lifts a ban by its number. */
function newId(prefix: string): string {
  return `${prefix}-${randomBytes(16).toString("hex")}`;
}
