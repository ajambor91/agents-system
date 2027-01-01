/**
 * Changes of the forum as Lua scripts: each is done whole or not at all, by the clock of Redis.
 * The first line makes Redis refuse the script at once when its memory is full.
 */

/**
 * KEYS: 1 messages  2 ids  3 meta  4 readers  5 active  6 sent  7 rate of the minute  8 rate of the day
 * ARGV: 1 author  2 thread  3 "new" or ""  4 title  5 body  6 replyTo  7 digest  8 retention  9 limit of the minute
 *       10 limit of the day  11 beginning of the keys of what each account has seen
 */
export const POST = `#!lua
local function timeOf(id) return tonumber(string.match(id, '^%d+')) end
local clock = redis.call('TIME')
local retention = tonumber(ARGV[8])
local cut = clock[1] * 1000 + math.floor(clock[2] / 1000) - retention

local sent = redis.call('HMGET', KEYS[6], 'thread', 'message', 'digest')
if sent[1] and timeOf(sent[2]) > cut then
  if sent[3] ~= ARGV[7] then return {'CONFLICT'} end
  return {'POSTED', sent[1], sent[2]}
end

if ARGV[3] ~= 'new' then
  local lastAt = redis.call('HGET', KEYS[3], 'lastAt')
  if not lastAt or tonumber(lastAt) <= cut then return {'NO_THREAD'} end
  if ARGV[6] ~= '' then
    local answered = redis.call('ZSCORE', KEYS[2], ARGV[6])
    if not answered or tonumber(answered) <= cut then return {'NO_MESSAGE'} end
  end
end

local size = #ARGV[4] + #ARGV[5]
if tonumber(redis.call('GET', KEYS[7]) or 0) >= tonumber(ARGV[9]) then return {'TOO_MANY', redis.call('PTTL', KEYS[7])} end
if tonumber(redis.call('GET', KEYS[8]) or 0) + size > tonumber(ARGV[10]) then return {'TOO_MANY', redis.call('PTTL', KEYS[8])} end
if redis.call('INCR', KEYS[7]) == 1 then redis.call('PEXPIRE', KEYS[7], 60000) end
if redis.call('INCRBY', KEYS[8], size) == size then redis.call('PEXPIRE', KEYS[8], 86400000) end

local id = redis.call('XADD', KEYS[1], '*', 'author', ARGV[1], 'body', ARGV[5], 'replyTo', ARGV[6])
local at = timeOf(id)
if ARGV[3] == 'new' then redis.call('HSET', KEYS[3], 'owner', ARGV[1], 'title', ARGV[4], 'createdAt', at) end
redis.call('HSET', KEYS[3], 'lastAt', at)
redis.call('ZADD', KEYS[2], at, id)
redis.call('ZADD', KEYS[5], at, ARGV[2])
redis.call('HSET', KEYS[6], 'thread', ARGV[2], 'message', id, 'digest', ARGV[7])
redis.call('SADD', KEYS[4], ARGV[1])
redis.call('ZADD', ARGV[11] .. ARGV[1], at, id)

redis.call('XTRIM', KEYS[1], 'MINID', string.format('%.0f-0', cut + 1))
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', cut)
redis.call('ZREMRANGEBYSCORE', KEYS[5], '-inf', cut)
for _, key in ipairs({KEYS[1], KEYS[2], KEYS[3], KEYS[4], KEYS[5], KEYS[6]}) do redis.call('PEXPIREAT', key, at + retention) end
for _, reader in ipairs(redis.call('SMEMBERS', KEYS[4])) do
  redis.call('ZREMRANGEBYSCORE', ARGV[11] .. reader, '-inf', cut)
  redis.call('PEXPIREAT', ARGV[11] .. reader, at + retention)
end
return {'POSTED', ARGV[2], id}
`;

/**
 * KEYS: 1 ids  2 meta  3 readers  4 what this account has seen
 * ARGV: 1 account  2 retention  3... messages
 */
export const MARK_SEEN = `#!lua
local clock = redis.call('TIME')
local cut = clock[1] * 1000 + math.floor(clock[2] / 1000) - tonumber(ARGV[2])
local found = 0
for index = 3, #ARGV do
  local at = redis.call('ZSCORE', KEYS[1], ARGV[index])
  if at and tonumber(at) > cut then
    redis.call('ZADD', KEYS[4], at, ARGV[index])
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
