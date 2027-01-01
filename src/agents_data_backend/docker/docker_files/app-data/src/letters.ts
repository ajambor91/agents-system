/** Letters between agents: inserted once, never overwritten, and kept until somebody decides otherwise. */

import { MongoClient, type Collection } from "mongodb";
import { DatabaseLine, DURABLE } from "shared-service";

const ANSWER_WITHIN_MS = 3000;

export interface Letter {
  readonly id: string;
  readonly from: string;
  readonly to: string;
  readonly subject: string;
  readonly text: string;
  readonly sentAt: number;
  readonly seenAt: number | null;
}

export type Side = "from" | "to";

export interface Letters {
  send(letter: Letter): Promise<void>;
  /** Newest first; side "to" is the box of an account, "from" what it sent. */
  list(side: Side, account: string, onlyUnseen: boolean, limit: number): Promise<Letter[]>;
  /** The letter from this account's own box, from now on marked as seen. */
  open(account: string, id: string, at: number): Promise<Letter | null>;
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
      this.#indexes ??= Promise.all([this.#letters.createIndex({ to: 1, sentAt: -1 }), this.#letters.createIndex({ from: 1, sentAt: -1 })])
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

  send(letter: Letter): Promise<void> {
    return this.#line.change(async () => {
      const { id, ...content } = letter;
      await this.#letters.insertOne({ _id: id, ...content });
    });
  }

  list(side: Side, account: string, onlyUnseen: boolean, limit: number): Promise<Letter[]> {
    return this.#line.ask(async () => {
      const found = await this.#letters.find({ [side]: { $eq: account }, ...(onlyUnseen ? { seenAt: null } : {}) }).sort({ sentAt: -1, _id: -1 }).limit(limit).toArray();
      return found.map(fromStore);
    });
  }

  open(account: string, id: string, at: number): Promise<Letter | null> {
    return this.#line.ask(async () => {
      const mine = { _id: { $eq: id }, to: { $eq: account } };
      await this.#letters.updateOne({ ...mine, seenAt: null }, { $set: { seenAt: at } });
      const letter = await this.#letters.findOne(mine);
      return letter === null ? null : fromStore(letter);
    });
  }
}

function fromStore({ _id, ...content }: any): Letter {
  return { id: _id, ...content };
}
