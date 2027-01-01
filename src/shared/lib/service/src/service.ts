/**
 * POST /graphql. The seal travels in the header, and the body is exactly the bytes that were sealed.
 *
 * The schema and the table of operations must name the same root fields, so no
 * field can be served without an action and a resource to ask about.
 */

import express, { type Express, type Request, type Response } from "express";
import {
  buildSchema, execute, GraphQLError, Kind, NoSchemaIntrospectionCustomRule, parse, specifiedRules, validate,
  type DocumentNode, type ExecutionResult, type GraphQLSchema,
} from "graphql";
import { ConfigurationInvalid, Refused, type Caller, type Gate } from "shared-auth";
import { OperationError } from "./errors.ts";

export const SEAL_HEADER = "x-agents-seal";
const BODY_LIMIT = "1mb";
const MAX_TOKENS = 2000;

export interface Operation {
  readonly action: string;
  /** Worked out from the arguments the service will really use, never taken from the caller's word. */
  resource(args: any, subject: string): string;
  run(args: any, caller: Caller): unknown;
}

export type Operations = Readonly<Record<string, Operation>>;

export interface ServiceOptions {
  readonly gate: Gate;
  readonly schema: string;
  readonly operations: Operations;
  /** What the service needs, by name; the service is healthy when all are true. */
  health(): Record<string, boolean>;
}

export function createService({ gate, schema: source, operations, health }: ServiceOptions): Express {
  const schema = buildSchema(source);
  checkOperations(schema, operations);
  const root = Object.fromEntries(Object.entries(operations).map(([name, operation]) => [name, guarded(name, operation)]));

  const app = express();
  app.disable("x-powered-by");
  app.get("/health", (_request, response) => {
    const parts = health();
    response.json({ status: Object.values(parts).every(Boolean) ? "ok" : "degraded", service: gate.service, hardBarrier: gate.hasHardBarrier, ...parts });
  });
  // The runtime never packs a body. Unpacking would be work for anybody who can connect, done before the seal is looked at.
  app.post("/graphql", express.raw({ type: () => true, limit: BODY_LIMIT, inflate: false }), async (request, response) => {
    try {
      const body = Buffer.isBuffer(request.body) ? request.body : Buffer.alloc(0);
      const caller = gate.open(request.header(SEAL_HEADER), body);
      const { document, variables } = readBody(body, schema);
      answer(response, 200, await execute({ schema, document, rootValue: root, contextValue: caller, variableValues: variables }), gate.service);
    } catch (error) {
      if (!(error instanceof Refused || error instanceof GraphQLError)) console.error(`[${gate.service}] cannot judge a request`, error);
      if (error instanceof Refused) console.warn(`[${gate.service}] refused: code=${error.code}`);
      answer(response, error instanceof GraphQLError ? 400 : error instanceof Refused ? 403 : 500, { errors: [asGraphQLError(error)] }, gate.service);
    }
  });
  app.use((_request: Request, response: Response) => void response.status(404).json({ errors: [{ message: "Not found", extensions: { code: "NOT_FOUND" } }] }));
  app.use((error: { status?: number }, _request: Request, response: Response, _next: unknown) =>
    void response.status(error.status ?? 500).json({ errors: [{ message: "The request cannot be read", extensions: { code: "BAD_REQUEST" } }] }));
  return app;
}

function guarded(name: string, operation: Operation): (args: unknown, caller: Caller) => Promise<unknown> {
  return async (args, caller) => {
    const resource = operation.resource(args, caller.subject);
    try {
      await caller.authorize(operation.action, resource);
    } catch (error) {
      if (error instanceof Refused) console.warn(`refused: code=${error.code} subject=${caller.subject} operation=${name} action=${operation.action} resource=${resource}`);
      throw error;
    }
    return operation.run(args, caller);
  };
}

function checkOperations(schema: GraphQLSchema, operations: Operations): void {
  const fields = [schema.getQueryType(), schema.getMutationType(), schema.getSubscriptionType()].flatMap((type) => Object.keys(type?.getFields() ?? {}));
  const unguarded = fields.filter((name) => !Object.hasOwn(operations, name));
  const unknown = Object.keys(operations).filter((name) => !fields.includes(name));
  if (unguarded.length > 0 || unknown.length > 0) {
    throw new ConfigurationInvalid(`Schema and operations differ: without an operation: ${unguarded.join(", ") || "-"}; without a field: ${unknown.join(", ") || "-"}`);
  }
}

function readBody(body: Buffer, schema: GraphQLSchema): { document: DocumentNode; variables: Record<string, unknown> } {
  let content: { query?: unknown; variables?: unknown };
  try {
    content = JSON.parse(body.toString("utf8"));
  } catch {
    throw new GraphQLError("The body is not JSON");
  }
  if (typeof content?.query !== "string") throw new GraphQLError("The body has no query");
  const document = parse(content.query, { maxTokens: MAX_TOKENS });
  const [error] = validate(schema, document, [...specifiedRules, NoSchemaIntrospectionCustomRule]);
  if (error !== undefined) throw error;
  const operations = document.definitions.filter((definition) => definition.kind === Kind.OPERATION_DEFINITION);
  const selections = operations[0]?.selectionSet.selections ?? [];
  // One seal names one deed, so there is one field to run.
  if (operations.length !== 1 || selections.length !== 1 || selections[0]!.kind !== Kind.FIELD) {
    throw new GraphQLError("A request holds exactly one operation with one field");
  }
  const variables = content.variables ?? {};
  if (typeof variables !== "object" || Array.isArray(variables)) throw new GraphQLError("variables must be an object");
  return { document, variables: variables as Record<string, unknown> };
}

function answer(response: Response, status: number, result: ExecutionResult, service: string): void {
  const errors = result.errors?.map((error) => {
    const { message, code } = describe(error.originalError ?? error, service);
    return { message, extensions: { code } };
  });
  response.status(status).json(errors === undefined ? { data: result.data } : { data: result.data ?? null, errors });
}

/** Only refusals and the service's own answers are told; anything else could carry data of others. */
function describe(error: Error, service: string): { message: string; code: string } {
  if (error instanceof Refused || error instanceof OperationError) return { message: error.message, code: error.code };
  if (error instanceof GraphQLError) return { message: error.message, code: "BAD_REQUEST" };
  if (error instanceof ConfigurationInvalid) {
    console.error(`[${service}] the office cannot be read: ${error.message}`);
    return { message: "The office cannot be read", code: "OFFICE_UNAVAILABLE" };
  }
  console.error(`[${service}] operation failed`, error);
  return { message: "The service failed", code: "INTERNAL" };
}

function asGraphQLError(error: unknown): GraphQLError {
  return error instanceof GraphQLError ? error : new GraphQLError("refused", { originalError: error instanceof Error ? error : new Error(String(error)) });
}
