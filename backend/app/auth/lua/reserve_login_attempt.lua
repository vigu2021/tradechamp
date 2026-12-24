-- Count one login attempt, unless a limit refuses it.
--
-- KEYS: the IP, email-and-IP and email counters.
-- ARGV: their three limits, then the window in seconds.
--
-- Returns {allowed, waits, window ends}, the last two with one number per counter:
--   allowed: 1 or 0.
--   waits: ms until the counter resets, or 0 if it isn't full.
--   window ends: the time in ms when the counter resets, or 0 if this attempt wasn't counted in it.
local IP, EMAIL_AND_IP, EMAIL = 1, 2, 3
local WINDOW_SECONDS = ARGV[4]
local ALLOWED, REFUSED = 1, 0

local window_ends = {0, 0, 0}

local function is_full(counter)
  local attempts = tonumber(redis.call("GET", KEYS[counter]) or "0")
  local limit = tonumber(ARGV[counter])
  return attempts >= limit
end

local function count(counter)
  redis.call("INCR", KEYS[counter])
  redis.call("EXPIRE", KEYS[counter], WINDOW_SECONDS, "NX")
  window_ends[counter] = redis.call("PEXPIRETIME", KEYS[counter])
end

local function wait(counter)
  if is_full(counter) then
    return redis.call("PTTL", KEYS[counter])
  end
  return 0
end

local function answer(allowed)
  return {allowed, {wait(IP), wait(EMAIL_AND_IP), wait(EMAIL)}, window_ends}
end

-- The IP is over its limit: refuse, and count nothing.
if is_full(IP) then
  return answer(REFUSED)
end
count(IP)

-- The email is over one of its limits: refuse, with only the IP counted.
if is_full(EMAIL_AND_IP) or is_full(EMAIL) then
  return answer(REFUSED)
end
count(EMAIL_AND_IP)
count(EMAIL)

return answer(ALLOWED)
