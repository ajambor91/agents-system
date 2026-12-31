/** A door to the real database that a test can shut and open again. */

import { createConnection, createServer, type Server, type Socket } from "node:net";

export class Forwarder {
  readonly #host: string;
  readonly #port: number;
  readonly #sockets = new Set<Socket>();
  #server: Server | undefined;
  port = 0;

  constructor(url: URL) {
    this.#host = url.hostname;
    this.#port = Number(url.port || 27017);
  }

  /** The first time on a free port, later on the same one. */
  async open(): Promise<void> {
    this.#server = createServer((inside) => {
      const outside = createConnection(this.#port, this.#host);
      for (const [socket, other] of [[inside, outside], [outside, inside]] as const) {
        this.#sockets.add(socket);
        socket.on("error", () => undefined).on("close", () => (this.#sockets.delete(socket), other.destroy()));
        socket.pipe(other);
      }
    });
    await new Promise<void>((resolve) => this.#server!.listen(this.port, "127.0.0.1", resolve));
    this.port = (this.#server.address() as { port: number }).port;
  }

  async shut(): Promise<void> {
    const closed = new Promise((resolve) => this.#server!.close(resolve));
    // Shutting a shut door is fine: tests clean up without asking how far they came.
    for (const socket of this.#sockets) socket.destroy();
    await closed;
  }
}
