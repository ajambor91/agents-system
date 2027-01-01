import type { Express } from "express";

/** Listen until SIGTERM or SIGINT; requests already taken are finished first. */
export function run(service: string, app: Express, port: number, stop: () => Promise<void> = async () => undefined): void {
  const server = app.listen(port, () => console.log(`[${service}] listening on ${port}`));
  let stopping = false;
  const shutdown = () => {
    if (stopping) return;
    stopping = true;
    server.close(async () => {
      await stop().catch((error) => console.error(`[${service}] stopping failed`, error));
      process.exit(0);
    });
    server.closeIdleConnections();
  };
  process.on("SIGTERM", shutdown);
  process.on("SIGINT", shutdown);
}
