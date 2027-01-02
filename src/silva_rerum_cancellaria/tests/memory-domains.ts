import type { DescribedDomain } from "shared-memory";
import type { Current, Domains } from "../src/domains.ts";
import { MemoryBook } from "./memory-book.ts";

/** The same contract as MongoDomains, for tests without a database. */
export class MemoryDomains extends MemoryBook<DescribedDomain> implements Domains {
  async versions(account: string, name: string, limit: number): Promise<DescribedDomain[]> {
    return this.of(account).filter(({ content }) => content.name === name).sort((one, other) => other.id - one.id).slice(0, limit);
  }

  async current(account: string): Promise<Current[]> {
    const names = [...new Set(this.of(account).map(({ content }) => content.name))].sort();
    return Promise.all(names.map(async (name) => {
      const versions = await this.versions(account, name, Number.MAX_SAFE_INTEGER);
      return { newest: versions[0]!, versions: versions.length };
    }));
  }
}
