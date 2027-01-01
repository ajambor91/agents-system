/** Letters between agents: inserted once, never overwritten, and kept until somebody decides otherwise. */

import type { Collection } from "mongodb";
import { isDuplicate, olderThan, type Mongo } from "./mongo.ts";

/** What a list shows. The text comes only with the letter itself: a page of long ones would not fit in an answer. */
export interface LetterHead {
  readonly id: string;
  readonly from: string;
  readonly to: string;
  readonly subject: string;
  readonly sentAt: number;
  /** When the reader ticked it off; reading alone leaves null. */
  readonly seenAt: number | null;
}

export interface Letter extends LetterHead {
  readonly text: string;
}

export type Side = "from" | "to";

export interface Letters {
  /** What lies under this number now: this letter, or an earlier one, which stays as it was. */
  send(letter: Letter): Promise<Letter>;
  /** Newest first; side "to" is the box of an account, "from" what it sent. After `last` come only the older ones. */
  list(side: Side, account: string, onlyUnseen: boolean, limit: number, last?: LetterHead): Promise<LetterHead[]>;
  find(side: Side, account: string, id: string): Promise<Letter | null>;
  /** false when this account's box has no such letter. The time of the first ticking off stays. */
  markSeen(account: string, id: string, at: number): Promise<boolean>;
}

export class MongoLetters implements Letters {
  readonly #mongo: Mongo;
  readonly #letters: Collection<any>;

  constructor(mongo: Mongo) {
    this.#mongo = mongo;
    this.#letters = mongo.collection("letters", { to: 1, sentAt: -1, _id: -1 }, { from: 1, sentAt: -1, _id: -1 });
  }

  send(letter: Letter): Promise<Letter> {
    return this.#mongo.line.change(async () => {
      const { id, ...content } = letter;
      try {
        await this.#letters.insertOne({ _id: id, ...content });
        return letter;
      } catch (error) {
        if (!isDuplicate(error)) throw error;
        // The refusal too came only after the journal was written (DURABLE), so the earlier letter is safe on the disk.
        return fromStore(await this.#letters.findOne({ _id: id }));
      }
    });
  }

  list(side: Side, account: string, onlyUnseen: boolean, limit: number, last?: LetterHead): Promise<LetterHead[]> {
    return this.#mongo.line.ask(async () => {
      const older = olderThan("sentAt", last && { id: last.id, at: last.sentAt });
      const found = await this.#letters.find({ [side]: { $eq: account }, ...(onlyUnseen ? { seenAt: null } : {}), ...older }, { projection: { text: 0 } })
        .sort({ sentAt: -1, _id: -1 }).limit(limit).toArray();
      return found.map(fromStore);
    });
  }

  find(side: Side, account: string, id: string): Promise<Letter | null> {
    return this.#mongo.line.ask(async () => {
      const letter = await this.#letters.findOne({ _id: { $eq: id }, [side]: { $eq: account } });
      return letter === null ? null : fromStore(letter);
    });
  }

  markSeen(account: string, id: string, at: number): Promise<boolean> {
    return this.#mongo.line.ask(async () => {
      const mine = { _id: { $eq: id }, to: { $eq: account } };
      return (await this.#letters.updateOne(mine, [{ $set: { seenAt: { $ifNull: ["$seenAt", at] } } }])).matchedCount === 1;
    });
  }
}

function fromStore({ _id, ...content }: any): Letter {
  return { id: _id, ...content };
}
