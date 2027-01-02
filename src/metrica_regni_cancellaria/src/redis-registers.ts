/**
 * The registers in Redis. Under metrica:v1:<account>: lie
 *
 *   progress            HASH  last, messageId, notes, length, skipped
 *   heads               HASH  the number of a note -> its head, as JSON
 *   later               HASH  the number of a note -> what later ones say of it, as relation:number,...
 *   times               ZSET  notes by their time
 *   hidden              SET   those that somebody replaced or closed
 *   word:<word>         HASH  the number of a note -> times:from:length
 *   in:<kind>:<name>    ZSET  the notes of a domain, a person, a topic or a value of a field, by their time
 *   names:<kind>        HASH  a name -> how many notes
 *   shown:<kind>        HASH  a name -> as it was typed last
 *   to:<number>         SET   the notes whose texts point to this one
 *
 * Nothing here expires and nothing is saved on the disk: after a restart Silva Rerum brings everything again.
 */

import type { Relation } from "shared-memory";
import type { Redis } from "shared-redis";
import type { Entry, GroupKind, Head, Posting } from "./entry.ts";
import type { Filter, Group, Later, Progress, Registers } from "./registers.ts";

/** The first line makes Redis refuse at once when its memory is full, so nothing is half entered. ARGV: 1 prefix  2 id  3 messageId */
const IN_TURN = `#!lua
local prefix, id = ARGV[1], ARGV[2]
if tonumber(id) <= tonumber(redis.call('HGET', prefix .. 'progress', 'last') or 0) then return 0 end
redis.call('HSET', prefix .. 'progress', 'last', id, 'messageId', ARGV[3])
`;

/** ARGV: 4 at  5 length  6 head  7 words {word: posting}  8 groups [[kind, key, shown]]  9 about [[id, relation]]  10 hides [id]  11 links [id] */
const ENTER = `${IN_TURN}
local at = ARGV[4]
redis.call('HINCRBY', prefix .. 'progress', 'notes', 1)
redis.call('HINCRBY', prefix .. 'progress', 'length', ARGV[5])
redis.call('HSET', prefix .. 'heads', id, ARGV[6])
redis.call('ZADD', prefix .. 'times', at, id)
for word, posting in pairs(cjson.decode(ARGV[7])) do redis.call('HSET', prefix .. 'word:' .. word, id, posting) end
for _, group in ipairs(cjson.decode(ARGV[8])) do
  redis.call('ZADD', prefix .. 'in:' .. group[1] .. ':' .. group[2], at, id)
  redis.call('HINCRBY', prefix .. 'names:' .. group[1], group[2], 1)
  redis.call('HSET', prefix .. 'shown:' .. group[1], group[2], group[3])
end
for _, one in ipairs(cjson.decode(ARGV[9])) do
  local before = redis.call('HGET', prefix .. 'later', one[1])
  redis.call('HSET', prefix .. 'later', one[1], (before and before .. ',' or '') .. one[2] .. ':' .. id)
end
for _, earlier in ipairs(cjson.decode(ARGV[10])) do redis.call('SADD', prefix .. 'hidden', earlier) end
for _, other in ipairs(cjson.decode(ARGV[11])) do redis.call('SADD', prefix .. 'to:' .. other, id) end
return 1`;

const SKIP = `${IN_TURN}
redis.call('HINCRBY', prefix .. 'progress', 'skipped', 1)
return 1`;

/** Names of accounts have no signs that KEYS would take for more than themselves. */
const FORGET = `#!lua
for _, key in ipairs(redis.call('KEYS', ARGV[1] .. '*')) do redis.call('UNLINK', key) end`;

export class RedisRegisters implements Registers {
  readonly #redis: Redis;
  readonly #client: Redis["client"];

  constructor(redis: Redis) {
    this.#redis = redis;
    this.#client = redis.client;
  }

  progress(account: string): Promise<Progress> {
    return this.#redis.ask(async () => {
      const { last, messageId, notes, length, skipped } = await this.#client.hGetAll(`${prefix(account)}progress`);
      return { last: Number(last ?? 0), messageId: messageId ?? "", notes: Number(notes ?? 0), length: Number(length ?? 0), skipped: Number(skipped ?? 0) };
    });
  }

  async enter(account: string, { head, messageId, words, groups, about, hides }: Entry): Promise<void> {
    const postings = Object.fromEntries([...words].map(([word, { times, from, length }]) => [word, `${times}:${from}:${length}`]));
    const length = words.values().next().value?.length ?? 0;
    // Repeated without harm: the script itself sees that the note is there.
    await this.#run(ENTER, account, head.id, messageId, head.at, length, JSON.stringify(head), JSON.stringify(postings),
      JSON.stringify(groups.map(({ kind, key, shown }) => [kind, key, shown])), JSON.stringify(about.map(({ id, relation }) => [id, relation])),
      JSON.stringify(hides), JSON.stringify(head.links.notes));
  }

  async skip(account: string, id: number, messageId: string): Promise<void> {
    await this.#run(SKIP, account, id, messageId);
  }

  async forget(account: string): Promise<void> {
    await this.#run(FORGET, account);
  }

  ids(account: string, { groups, since, until }: Filter): Promise<number[]> {
    return this.#redis.ask(async () => {
      const [first, ...rest] = groups.map(({ kind, key }) => `${prefix(account)}in:${kind}:${key}`);
      const found = first === undefined
        ? await this.#client.zRangeByScore(`${prefix(account)}times`, since, until)
        // A note has the same time in every group.
        : (await this.#client.zInterWithScores([first, ...rest], { AGGREGATE: "MIN" })).filter(({ score }) => score >= since && score <= until).map(({ value }) => value);
      return newestFirst(found);
    });
  }

  hidden(account: string): Promise<Set<number>> {
    return this.#redis.ask(async () => new Set((await this.#client.sMembers(`${prefix(account)}hidden`)).map(Number)));
  }

  async heads(account: string, ids: readonly number[]): Promise<(Head & { later: Later[] })[]> {
    if (ids.length === 0) return [];
    const names = ids.map(String);
    const [heads, later] = await this.#redis.ask(() => Promise.all([this.#client.hmGet(`${prefix(account)}heads`, names), this.#client.hmGet(`${prefix(account)}later`, names)]));
    return heads.flatMap((head, index) => head === null ? [] : [{ ...JSON.parse(head) as Head, later: laterOf(later[index]!) }]);
  }

  postings(account: string, words: readonly string[]): Promise<Posting[][]> {
    return this.#redis.ask(async () => (await Promise.all(words.map((word) => this.#client.hGetAll(`${prefix(account)}word:${word}`)))).map((notes) =>
      Object.entries(notes).map(([id, posting]) => {
        const [times, from, length] = posting.split(":").map(Number);
        return { id: Number(id), times: times!, from: from!, length: length! };
      })));
  }

  groups(account: string, kind: GroupKind): Promise<Group[]> {
    return this.#redis.ask(async () => {
      const [names, shown] = await Promise.all([this.#client.hGetAll(`${prefix(account)}names:${kind}`), this.#client.hGetAll(`${prefix(account)}shown:${kind}`)]);
      return Object.entries(names).map(([key, notes]) => ({ key, name: shown[key] ?? key, notes: Number(notes) }));
    });
  }

  pointingTo(account: string, id: number): Promise<number[]> {
    return this.#redis.ask(async () => newestFirst(await this.#client.sMembers(`${prefix(account)}to:${id}`)));
  }

  #run(script: string, account: string, ...values: (string | number)[]): Promise<unknown> {
    return this.#redis.ask(() => this.#client.eval(script, { arguments: [prefix(account), ...values.map(String)] }));
  }
}

function prefix(account: string): string {
  return `metrica:v1:${account}:`;
}

function newestFirst(ids: readonly string[]): number[] {
  return ids.map(Number).sort((one, other) => other - one);
}

function laterOf(text: string | null): Later[] {
  return (text ?? "").split(",").filter(Boolean).map((one) => {
    const [relation, by] = one.split(":");
    return { relation: relation as Relation, by: Number(by) };
  });
}
