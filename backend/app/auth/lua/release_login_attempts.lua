-- After a successful login, in one step: clear the email's attempts and take back this attempt from the IP.
-- KEYS[1] the email counter, KEYS[2] the IP counter. ARGV[1] the IP counter's expiry time when the attempt was counted.
redis.call("DEL", KEYS[1])

-- Take the attempt back only if the IP counter is still the window it was counted in. If that window ended,
-- the counter is gone (a plain DECR would create one at -1, with no expiry) or belongs to a new window whose
-- attempts must stay counted.
if redis.call("PEXPIRETIME", KEYS[2]) == tonumber(ARGV[1]) then
  redis.call("DECR", KEYS[2])
end
return 0
