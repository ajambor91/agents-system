/** A door to the real database that a test can shut and open again. */

import assert from "node:assert/strict";
import { createConnection, createServer, type Server, type Socket } from "node:net";

export class Forwarder {
  readonly #host: string;
  readonly #port: number;
  /** Each end of a connection, with the other one. */
  readonly #ends = new Map<Socket, Socket>();
  #server: Server | undefined;
  readonly #requests: Buffer[] = [];
  port = 0;
  /** The answer to a request with this text never arrives: the database has done it, the caller does not know. */
  loseAnswerTo: string | undefined;

  constructor(url: URL) {
    this.#host = url.hostname;
    this.#port = Number(url.port || 27017);
  }

  /** The first time on a free port, later on the same one. */
  async open(): Promise<void> {
    this.#server = createServer((inside) => {
      const outside = createConnection(this.#port, this.#host);
      let isLost = false;
      inside.on("data", (bytes: Buffer) => {
        this.#requests.push(bytes);
        isLost ||= this.loseAnswerTo !== undefined && bytes.includes(this.loseAnswerTo);
      });
      outside.on("data", () => void (isLost && inside.destroy()));
      for (const [socket, other] of [[inside, outside], [outside, inside]] as const) {
        this.#ends.set(socket, other);
        socket.on("error", () => undefined).on("close", () => (this.#ends.delete(socket), other.destroy()));
        socket.pipe(other);
      }
    });
    await new Promise<void>((resolve) => this.#server!.listen(this.port, "127.0.0.1", resolve));
    this.port = (this.#server.address() as { port: number }).port;
  }

  /** Every change that passed asked for an answer only from the journal on the disk. */
  assertDurable(): void {
    const changes = this.#requests.filter((bytes) => /\x02(insert|update|delete|findAndModify)\0/.test(bytes.toString("latin1")));
    assert.notEqual(changes.length, 0);
    for (const bytes of changes) assert.ok(bytes.includes("\x08j\0\x01", 0, "latin1"), "a change without journal: true");
  }

  /** The connections stay, and nothing passes through them. */
  freeze(): void {
    for (const socket of this.#ends.keys()) socket.unpipe().pause();
  }

  thaw(): void {
    for (const [socket, other] of this.#ends) socket.pipe(other);
  }

  async shut(): Promise<void> {
    const closed = new Promise((resolve) => this.#server!.close(resolve));
    // Shutting a shut door is fine: tests clean up without asking how far they came.
    for (const socket of this.#ends.keys()) socket.destroy();
    await closed;
  }
}
