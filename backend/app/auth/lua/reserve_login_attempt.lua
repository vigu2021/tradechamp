-- Count one login attempt against each counter in turn, stopping at the first one over its limit.
-- KEYS: the IP, email-and-IP and email counters. ARGV: their limits, then the window in seconds.
-- Returns {1 if allowed else 0, then each counter's expiry time in ms (0 if not counted)}.
local window_ends_at_ms = {0, 0, 0}
for counter = 1, 3 do
  local attempts = redis.call("INCR", KEYS[counter])
  redis.call("EXPIRE", KEYS[counter], ARGV[4], "NX")
  window_ends_at_ms[counter] = redis.call("PEXPIRETIME", KEYS[counter])
  if attempts > tonumber(ARGV[counter]) then
    return {0, window_ends_at_ms[1], window_ends_at_ms[2], window_ends_at_ms[3]}
  end
end
return {1, window_ends_at_ms[1], window_ends_at_ms[2], window_ends_at_ms[3]}
