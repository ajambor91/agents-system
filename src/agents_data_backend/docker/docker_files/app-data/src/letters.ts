/** Letters between agents: inserted once, never overwritten, and kept until somebody decides otherwise. */

import { MongoClient, type Collection } from "mongodb";
import { DatabaseLine, DURABLE } from "shared-service";

const ANSWER_WITHIN_MS = 3000;
const DUPLICATE_KEY = 11000;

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
  readonly #client: MongoClient;
  readonly #letters: Collection<any>;
  readonly #line = new DatabaseLine(() => this.#client.connect(), "Baza listów nie odpowiada; spróbuj później");
  #indexes: Promise<unknown> | undefined;

  constructor(url: string) {
    this.#client = new MongoClient(url, { serverSelectionTimeoutMS: ANSWER_WITHIN_MS, writeConcern: DURABLE });
    this.#letters = this.#client.db().collection("letters");
  }

  get isAnswering(): boolean {
    return this.#line.isAnswering;
  }

  /** Asks the database one small question, so that health tells the truth before the first letter. */
  check(): Promise<void> {
    return this.#line.ask(async () => {
      // In the order of the lists, so that a page is read from the index and nothing has to be sorted.
      this.#indexes ??= Promise.all([this.#letters.createIndex({ to: 1, sentAt: -1, _id: -1 }), this.#letters.createIndex({ from: 1, sentAt: -1, _id: -1 })])
        .catch((error) => {
          this.#indexes = undefined;
          throw error;
        });
      await this.#indexes;
      await this.#letters.findOne({ _id: "" });
    });
  }

  close(): Promise<void> {
    return this.#client.close();
  }

  send(letter: Letter): Promise<Letter> {
    return this.#line.change(async () => {
      const { id, ...content } = letter;
      try {
        await this.#letters.insertOne({ _id: id, ...content });
        return letter;
      } catch (error) {
        if ((error as { code?: unknown }).code !== DUPLICATE_KEY) throw error;
        // The refusal too came only after the journal was written (DURABLE), so the earlier letter is safe on the disk.
        return fromStore(await this.#letters.findOne({ _id: id }));
      }
    });
  }

  list(side: Side, account: string, onlyUnseen: boolean, limit: number, last?: LetterHead): Promise<LetterHead[]> {
    return this.#line.ask(async () => {
      const older = last && { sentAt: { $lte: last.sentAt }, $or: [{ sentAt: { $lt: last.sentAt } }, { _id: { $lt: last.id } }] };
      const found = await this.#letters.find({ [side]: { $eq: account }, ...(onlyUnseen ? { seenAt: null } : {}), ...older }, { projection: { text: 0 } })
        .sort({ sentAt: -1, _id: -1 }).limit(limit).toArray();
      return found.map(fromStore);
    });
  }

  find(side: Side, account: string, id: string): Promise<Letter | null> {
    return this.#line.ask(async () => {
      const letter = await this.#letters.findOne({ _id: { $eq: id }, [side]: { $eq: account } });
      return letter === null ? null : fromStore(letter);
    });
  }

  markSeen(account: string, id: string, at: number): Promise<boolean> {
    return this.#line.ask(async () => {
      const mine = { _id: { $eq: id }, to: { $eq: account } };
      return (await this.#letters.updateOne(mine, [{ $set: { seenAt: { $ifNull: ["$seenAt", at] } } }])).matchedCount === 1;
    });
  }
}

function fromStore({ _id, ...content }: any): Letter {
  return { id: _id, ...content };
}
