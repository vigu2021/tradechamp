-- Count one login attempt, IP first. An IP already over its limit is refused without touching the email's counter,
-- so it can't keep counting attempts against other people's emails and lock them out. Each window starts at its first
-- attempt. KEYS[1] the email counter, KEYS[2] the IP counter. ARGV: max per email, max per IP, window in seconds.
-- Returns {1 if allowed else 0, the IP counter's expiry time in ms}.
local ip_attempts = redis.call("INCR", KEYS[2])
redis.call("EXPIRE", KEYS[2], ARGV[3], "NX")
local ip_window_ends_at_ms = redis.call("PEXPIRETIME", KEYS[2])
if ip_attempts > tonumber(ARGV[2]) then
  return {0, ip_window_ends_at_ms}
end

local email_attempts = redis.call("INCR", KEYS[1])
redis.call("EXPIRE", KEYS[1], ARGV[3], "NX")
if email_attempts > tonumber(ARGV[1]) then
  return {0, ip_window_ends_at_ms}
end
return {1, ip_window_ends_at_ms}
