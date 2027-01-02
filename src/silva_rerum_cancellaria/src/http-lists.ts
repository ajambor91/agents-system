import type { Note } from "shared-memory";
import type { Lists, Progress } from "./lister.ts";

const ANSWER_WITHIN_MS = 10_000;

/** The side door of Metrica Regni (its feed.ts). */
export class HttpLists implements Lists {
  readonly #url: string;
  readonly #password: string;

  constructor(url: string, password: string) {
    this.#url = url;
    this.#password = password;
  }

  progress(account: string): Promise<Progress> {
    return this.#send("progress", { account });
  }

  async enter(account: string, notes: readonly Note[]): Promise<void> {
    await this.#send("enter", { account, notes });
  }

  async forget(account: string): Promise<void> {
    await this.#send("forget", { account });
  }

  async #send(deed: string, body: object): Promise<any> {
    const response = await fetch(`${this.#url}/${deed}`, {
      method: "POST", headers: { "content-type": "application/json", authorization: `Bearer ${this.#password}` }, body: JSON.stringify(body),
      signal: AbortSignal.timeout(ANSWER_WITHIN_MS),
    });
    const answer = await response.json() as any;
    if (!response.ok) throw new Error(`${deed}: ${response.status} ${answer?.code}`);
    return answer;
  }
}
