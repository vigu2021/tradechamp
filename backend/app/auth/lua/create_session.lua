-- Store a session and index it under its user, with one expiry time from Valkey's own clock.
-- KEYS[1] session:<hash>, KEYS[2] user:<id>:sessions. ARGV: user ID, session hash, lifetime in ms, created_at,
-- the most sessions a user may keep, the prefix of session keys.
-- The session and its index entry expire at the same moment, so pruning never drops a live session.
local time = redis.call("TIME")
local now_ms = tonumber(time[1]) * 1000 + math.floor(tonumber(time[2]) / 1000)
local expires_at_ms = string.format("%.0f", now_ms + tonumber(ARGV[3]))
redis.call("ZREMRANGEBYSCORE", KEYS[2], "-inf", string.format("%.0f", now_ms))

-- Make room before adding the new session, so it can never be the one dropped (older sessions may outlive it, after
-- a lifetime change or a clock step back). Counted after the prune, so expired entries never take a slot; the
-- oldest go first: the lowest scores.
local excess = redis.call("ZCARD", KEYS[2]) - (tonumber(ARGV[5]) - 1)
if excess > 0 then
  for _, session_hash in ipairs(redis.call("ZRANGE", KEYS[2], 0, excess - 1)) do
    redis.call("DEL", ARGV[6] .. session_hash)
  end
  redis.call("ZREMRANGEBYRANK", KEYS[2], 0, excess - 1)
end

redis.call("HSET", KEYS[1], "user_id", ARGV[1], "created_at", ARGV[4])
redis.call("PEXPIREAT", KEYS[1], expires_at_ms)
redis.call("ZADD", KEYS[2], expires_at_ms, ARGV[2])
-- The index lives as long as its longest session (-1, no expiry yet, is always lower).
if redis.call("PEXPIRETIME", KEYS[2]) < tonumber(expires_at_ms) then
  redis.call("PEXPIREAT", KEYS[2], expires_at_ms)
end
return 1
