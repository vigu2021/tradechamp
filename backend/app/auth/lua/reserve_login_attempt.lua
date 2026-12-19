-- Count one login attempt against each counter in turn. A counter already at its limit refuses without counting,
-- so counters only hold attempts that were let through.
-- KEYS: the IP, email-and-IP and email counters. ARGV: their limits, then the window in seconds.
-- Returns {1 if allowed else 0, then each counter's expiry time in ms (0 if not counted)}.
local window_ends_at_ms = {0, 0, 0}
for counter = 1, 3 do
  if tonumber(redis.call("GET", KEYS[counter]) or "0") >= tonumber(ARGV[counter]) then
    return {0, unpack(window_ends_at_ms)}
  end
  redis.call("INCR", KEYS[counter])
  redis.call("EXPIRE", KEYS[counter], ARGV[4], "NX")
  window_ends_at_ms[counter] = redis.call("PEXPIRETIME", KEYS[counter])
end
return {1, unpack(window_ends_at_ms)}
