-- Delete every session in a user's index (KEYS[1] = user:<id>:sessions), then the index itself. ARGV[1]: the prefix of
-- session keys.
-- Runs as one step, so a login at the same moment lands either before (and is logged out) or after.
-- Returns how many sessions were really ended: the index can still list expired ones not pruned yet.
local ended_sessions = 0
for _, session_hash in ipairs(redis.call("ZRANGE", KEYS[1], 0, -1)) do
  ended_sessions = ended_sessions + redis.call("DEL", ARGV[1] .. session_hash)
end
redis.call("DEL", KEYS[1])
return ended_sessions
