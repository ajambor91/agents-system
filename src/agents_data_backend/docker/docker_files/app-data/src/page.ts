import { OperationError } from "shared-service";

const MAX_PAGE = 100;

/** A page of a list, newest first. before: the `next` of the page already seen; find tells whether there is such a one. */
export async function page<Head extends { readonly id: string }>(
  first: number, before: string | null | undefined, find: (id: string) => Promise<Head>, list: (limit: number, last?: Head) => Promise<Head[]>,
): Promise<{ items: Head[]; next: string | null }> {
  if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
  // One more than asked for tells whether any older one is left.
  const found = await list(first + 1, before == null ? undefined : await find(before));
  return { items: found.slice(0, first), next: found.length > first ? found[first - 1]!.id : null };
}
