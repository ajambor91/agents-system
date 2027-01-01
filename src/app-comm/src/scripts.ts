/**
 * Changes of the forum as Lua scripts: each is done whole or not at all, by the clock of Redis.
 * The first line makes Redis refuse a script at once when its memory is full.
 */

import { IMPORTANCE_WEIGHT } from "./threads.ts";

/** ARGV: 1 account  2 retention */
const BEGINNING = `#!lua
local function timeOf(id) return tonumber(string.match(id, '^%d+')) end
local clock = redis.call('TIME')
local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
local retention = tonumber(ARGV[2])
local cut = now - retention
local function isThere(ids, message)
  local at = redis.call('ZSCORE', ids, message)
  return at and tonumber(at) > cut
end
`;

/**
 * KEYS: 1 rate of the minute  2 rate of the day  3 changes
 * ARGV: 3 limit of the minute  4 limit of the day
 */
const WRITING = `${BEGINNING}
-- Counts the writing of this account, or gives the refusal.
local function tooMany(size)
  if tonumber(redis.call('GET', KEYS[1]) or 0) >= tonumber(ARGV[3]) then return {'TOO_MANY', redis.call('PTTL', KEYS[1])} end
  if tonumber(redis.call('GET', KEYS[2]) or 0) + size > tonumber(ARGV[4]) then return {'TOO_MANY', redis.call('PTTL', KEYS[2])} end
  if redis.call('INCR', KEYS[1]) == 1 then redis.call('PEXPIRE', KEYS[1], 60000) end
  if redis.call('INCRBY', KEYS[2], size) == size then redis.call('PEXPIRE', KEYS[2], 86400000) end
end
local function tell(kind, thread, message)
  redis.call('XTRIM', KEYS[3], 'MINID', string.format('%.0f-0', cut + 1))
  redis.call('XADD', KEYS[3], '*', 'kind', kind, 'by', ARGV[1], 'thread', thread, 'message', message)
  redis.call('PEXPIREAT', KEYS[3], now + retention)
end
-- The fields of an edit are ARGV from here on; the revision has been checked.
local function edit(hash, first)
  redis.call('HSET', hash, 'revision', tonumber(ARGV[first - 1]) + 1, unpack(ARGV, first))
end
`;

/**
 * KEYS: 4 messages  5 ids  6 meta  7 readers  8 active  9 priority  10 sent  11 members, whom only a talk has
 * ARGV: 5 thread  6 "new" or ""  7 title  8 body  9 replyTo  10 digest  11 beginning of the keys of what each account has seen
 *       12 beginning of the keys of each account's talks  13... members of a talk that begins
 */
export const POST = `${WRITING}
local thread = ARGV[5]
local sent = redis.call('HMGET', KEYS[10], 'thread', 'message', 'digest')
if sent[1] and timeOf(sent[2]) > cut then
  if sent[3] ~= ARGV[10] then return {'CONFLICT'} end
  return {'POSTED', sent[1], sent[2]}
end

local importance = 0
if ARGV[6] ~= 'new' then
  local meta = redis.call('HMGET', KEYS[6], 'last', 'status', 'importance')
  if not meta[1] or timeOf(meta[1]) <= cut then return {'NO_THREAD'} end
  if meta[2] == 'CLOSED' then return {'THREAD_CLOSED'} end
  if ARGV[9] ~= '' and not isThere(KEYS[5], ARGV[9]) then return {'NO_MESSAGE'} end
  importance = tonumber(meta[3])
end
local refusal = tooMany(#ARGV[7] + #ARGV[8])
if refusal then return refusal end

local id = redis.call('XADD', KEYS[4], '*', 'author', ARGV[1], 'body', ARGV[8], 'replyTo', ARGV[9])
local at = timeOf(id)
if ARGV[6] == 'new' then
  redis.call('HSET', KEYS[6], 'owner', ARGV[1], 'title', ARGV[7], 'createdAt', at, 'status', 'OPEN', 'importance', 0, 'revision', 0)
end
redis.call('HSET', KEYS[6], 'last', id)
redis.call('ZADD', KEYS[5], at, id)
redis.call('ZADD', KEYS[8], at, thread)
redis.call('ZADD', KEYS[9], importance * ${IMPORTANCE_WEIGHT} + at, thread)
redis.call('HSET', KEYS[10], 'thread', thread, 'message', id, 'digest', ARGV[10])
redis.call('SADD', KEYS[7], ARGV[1])
redis.call('ZADD', ARGV[11] .. ARGV[1], at, id)
tell('POSTED', thread, id)

redis.call('XTRIM', KEYS[4], 'MINID', string.format('%.0f-0', cut + 1))
redis.call('ZREMRANGEBYSCORE', KEYS[5], '-inf', cut)
for _, gone in ipairs(redis.call('ZRANGE', KEYS[8], '-inf', cut, 'BYSCORE')) do
  redis.call('ZREM', KEYS[8], gone)
  redis.call('ZREM', KEYS[9], gone)
end
for index = 13, #ARGV do redis.call('SADD', KEYS[11], ARGV[index]) end
for index = 4, 11 do redis.call('PEXPIREAT', KEYS[index], at + retention) end
for _, reader in ipairs(redis.call('SMEMBERS', KEYS[7])) do
  redis.call('ZREMRANGEBYSCORE', ARGV[11] .. reader, '-inf', cut)
  redis.call('PEXPIREAT', ARGV[11] .. reader, at + retention)
end
for _, member in ipairs(redis.call('SMEMBERS', KEYS[11])) do
  redis.call('ZADD', ARGV[12] .. member, at, thread)
  redis.call('ZREMRANGEBYSCORE', ARGV[12] .. member, '-inf', cut)
  redis.call('PEXPIREAT', ARGV[12] .. member, at + retention)
end
return {'POSTED', thread, id}
`;

/** What an edit of a thread begins with. KEYS: 4 meta */
const OF_THREAD = `${WRITING}
local meta = redis.call('HMGET', KEYS[4], 'last', 'revision')
if not meta[1] or timeOf(meta[1]) <= cut then return {'NO_THREAD'} end
if meta[2] ~= ARGV[7] then return {'REVISION_CONFLICT', tonumber(meta[2])} end
`;

/**
 * KEYS: 5 priority
 * ARGV: 5 thread  6 bytes of the edit  7 expected revision  8... field, value
 */
export const EDIT = `${OF_THREAD}
local refusal = tooMany(tonumber(ARGV[6]))
if refusal then return refusal end
edit(KEYS[4], 8)
redis.call('ZADD', KEYS[5], redis.call('HGET', KEYS[4], 'importance') * ${IMPORTANCE_WEIGHT} + timeOf(meta[1]), ARGV[5])
tell('EDITED', ARGV[5], '')
return {'EDITED'}
`;

/**
 * KEYS: 5 ids  6 summary
 * ARGV: 5 thread  6 text  7 expected revision  8 fromId  9 throughId
 */
export const SUMMARIZE = `${OF_THREAD}
if not isThere(KEYS[5], ARGV[8]) or not isThere(KEYS[5], ARGV[9]) then return {'NO_MESSAGE'} end
local refusal = tooMany(#ARGV[6])
if refusal then return refusal end
redis.call('HINCRBY', KEYS[4], 'revision', 1)
redis.call('HSET', KEYS[6], 'text', ARGV[6], 'editor', ARGV[1], 'fromId', ARGV[8], 'throughId', ARGV[9], 'updatedAt', now)
redis.call('PEXPIREAT', KEYS[6], timeOf(ARGV[8]) + retention)
tell('SUMMARIZED', ARGV[5], '')
return {'EDITED'}
`;

/**
 * KEYS: 4 ids  5 label
 * ARGV: 5 thread  6 message  7 bytes of the label  8 expected revision  9... field, value
 */
export const LABEL = `${WRITING}
if not isThere(KEYS[4], ARGV[6]) then return {'NO_MESSAGE'} end
local revision = redis.call('HGET', KEYS[5], 'revision') or '0'
if revision ~= ARGV[8] then return {'REVISION_CONFLICT', tonumber(revision)} end
local refusal = tooMany(tonumber(ARGV[7]))
if refusal then return refusal end
edit(KEYS[5], 9)
redis.call('PEXPIREAT', KEYS[5], timeOf(ARGV[6]) + retention)
tell('LABELED', ARGV[5], ARGV[6])
return {'EDITED'}
`;

/**
 * KEYS: 4 ids  5 references  6 ids of the target's thread
 * ARGV: 5 thread  6 message  7 thread of the target  8 target  9 most references of one message
 */
export const REFER = `${WRITING}
if not isThere(KEYS[4], ARGV[6]) or not isThere(KEYS[6], ARGV[8]) then return {'NO_MESSAGE'} end
local reference = ARGV[7] .. '/' .. ARGV[8]
if redis.call('SISMEMBER', KEYS[5], reference) == 1 then return {'EDITED'} end
if redis.call('SCARD', KEYS[5]) >= tonumber(ARGV[9]) then return {'TOO_MANY_REFERENCES'} end
local refusal = tooMany(#reference)
if refusal then return refusal end
redis.call('SADD', KEYS[5], reference)
redis.call('PEXPIREAT', KEYS[5], timeOf(ARGV[6]) + retention)
tell('REFERENCED', ARGV[5], ARGV[6])
return {'EDITED'}
`;

/**
 * KEYS: 1 ids  2 meta  3 readers  4 what this account has seen
 * ARGV: 3... messages
 */
export const MARK_SEEN = `${BEGINNING}
local found = 0
for index = 3, #ARGV do
  if isThere(KEYS[1], ARGV[index]) then
    redis.call('ZADD', KEYS[4], timeOf(ARGV[index]), ARGV[index])
    found = found + 1
  end
end
if found > 0 then
  redis.call('SADD', KEYS[3], ARGV[1])
  local gone = redis.call('PEXPIRETIME', KEYS[2])
  redis.call('PEXPIREAT', KEYS[3], gone)
  redis.call('PEXPIREAT', KEYS[4], gone)
end
return found
`;
