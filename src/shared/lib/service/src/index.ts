/** The common frame of the services: one guarded GraphQL endpoint and a health check. */

export { DatabaseLine, DURABLE } from "./database.ts";
export { OperationError } from "./errors.ts";
export { checkMessageId } from "./message-id.ts";
export { createGate, officeFiles } from "./office.ts";
export { run } from "./run.ts";
export { createService, type Operation, type Operations, type ServiceOptions } from "./service.ts";
export { setting } from "./settings.ts";
