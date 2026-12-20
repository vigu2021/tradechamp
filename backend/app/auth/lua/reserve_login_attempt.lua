-- Count one login attempt. An IP at its limit refuses without counting anything; otherwise the IP counts it.
-- Then, if the email-and-IP or the email counter is at its limit, refuse without counting either; else count both.
-- KEYS: the IP, email-and-IP and email counters. ARGV: their limits, then the window in seconds.
-- Returns {1 if allowed else 0, then each counter's expiry time in ms (0 if not counted)}.
local IP, EMAIL_AND_IP, EMAIL = 1, 2, 3
local window_ends_at_ms = {0, 0, 0}

local function at_limit(counter)
  return tonumber(redis.call("GET", KEYS[counter]) or "0") >= tonumber(ARGV[counter])
end

local function count(counter)
  redis.call("INCR", KEYS[counter])
  redis.call("EXPIRE", KEYS[counter], ARGV[4], "NX")
  window_ends_at_ms[counter] = redis.call("PEXPIRETIME", KEYS[counter])
end

if at_limit(IP) then
  return {0, unpack(window_ends_at_ms)}
end
count(IP)

if at_limit(EMAIL_AND_IP) or at_limit(EMAIL) then
  return {0, unpack(window_ends_at_ms)}
end
count(EMAIL_AND_IP)
count(EMAIL)
return {1, unpack(window_ends_at_ms)}
