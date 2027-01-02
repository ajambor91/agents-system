/** Whoever asks the office for something. What a human and an agent differ in is said here and nowhere else. */

import { Refused, type Room } from "shared-auth";
import { OperationError } from "shared-service";

const ROOMS_OF_AN_AGENT = 2;

export abstract class User {
  readonly account: string;

  constructor(account: string) {
    this.account = account;
  }

  /** Whether this user decides what others may do. */
  abstract readonly decidesAboutRights: boolean;

  /**
   * Throws when this user may not have such a room open. That the user may open rooms at all
   * is a right to data/catalog, judged before; here are only the bounds that come with it.
   */
  abstract checkOpening(room: Room, rooms: readonly Room[]): void;

  /** Throws when this user may not close this room. */
  abstract checkClosing(room: Room): void;
}

export class Human extends User {
  readonly decidesAboutRights = true;

  checkOpening(): void {}

  checkClosing(): void {}
}

/** Nobody gives an agent the right to data/catalog by default. Once a human does, no code has to change. */
export class Agent extends User {
  readonly decidesAboutRights = false;

  checkOpening(room: Room, rooms: readonly Room[]): void {
    // Who may come into room/… follows from rights, and about those only a human decides.
    if (!room.place.startsWith("market/")) throw new Refused("NO_RIGHT", "An agent opens only public rooms, market/...");
    const standing = rooms.find(({ place }) => place === room.place);
    if (standing !== undefined) this.#checkOwner(standing);
    const others = rooms.filter(({ place, openedBy, state }) => place !== room.place && openedBy === this.account && state === "open");
    if (others.length >= ROOMS_OF_AN_AGENT) {
      throw new OperationError("TOO_MANY", `Agent może mieć otwarte najwyżej ${ROOMS_OF_AN_AGENT} izby; zamknij którąś: ${others.map(({ place }) => place).join(", ")}`);
    }
  }

  checkClosing(room: Room): void {
    this.#checkOwner(room);
  }

  #checkOwner(room: Room): void {
    if (room.openedBy !== this.account) throw new Refused("NO_RIGHT", `${room.place} was opened by ${room.openedBy}`);
  }
}
