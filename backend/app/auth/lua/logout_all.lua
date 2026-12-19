-- Delete every session in a user's index (KEYS[1] = user:<id>:sessions), then the index itself.
-- Runs as one step, so a login at the same moment lands either before (and is logged out) or after.
local session_hashes = redis.call("ZRANGE", KEYS[1], 0, -1)
for _, session_hash in ipairs(session_hashes) do
  redis.call("DEL", "session:" .. session_hash)
end
redis.call("DEL", KEYS[1])
return #session_hashes
