import { Refused, sha256Hex, type Gate } from "shared-auth";

/** Something that an agent wrote into its own memory, with the signature that stays with it for good. */
export interface Signed<Content> {
  /** The number among things of its kind in the memory of this agent: from 1, with no gaps. A missing one means that somebody took it away. */
  readonly id: number;
  readonly messageId: string;
  readonly at: number;
  /** Signed as JSON.stringify gives it, so it is kept as it came, in one piece. */
  readonly content: Content;
  readonly seal: { readonly kid: string; readonly payload: string; readonly signature: string };
}

/** The resource of a whole memory: it has no smaller parts to give a right to. */
export function memoryOf(account: string): string {
  return `data/memory/agent/${account}`;
}

/** null, or the reason why the signature does not stand for this very thing of this very account. */
export function flawOf(gate: Pick<Gate, "openRecord">, account: string, kind: "note" | "domain", { id, messageId, at, content, seal }: Signed<unknown>): string | null {
  try {
    const record = gate.openRecord(seal);
    const isThisOne = record.subject === account && record.resource === memoryOf(account) && record.kind === kind && record.recordId === messageId
      && record.seq === id && record.createdAt === at && record.bodySha256 === sha256Hex(Buffer.from(JSON.stringify(content)));
    return isThisOne ? null : "BODY_MISMATCH";
  } catch (error) {
    if (error instanceof Refused) return error.code;
    throw error;
  }
}
