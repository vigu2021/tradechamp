-- Take back one login attempt from the IP counter, only if it is still the window the attempt was counted in.
-- ARGV[1] is the counter's expiry time when the attempt was counted. If that window ended, the counter is gone
-- (a plain DECR would create one at -1, with no expiry) or belongs to a new window whose attempts must stay counted.
if redis.call("PEXPIRETIME", KEYS[1]) == tonumber(ARGV[1]) then
  return redis.call("DECR", KEYS[1])
end
return 0
