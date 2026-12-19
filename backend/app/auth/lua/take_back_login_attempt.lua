-- Take one login attempt back. KEYS: the IP, email-and-IP and email counters. ARGV: each counter's expiry time when
-- the attempt was counted, then 1 to clear the email-and-IP counter instead (after a success).
--
-- Only from a counter still in that window: once it ends, the counter is gone (DECR would make it -1, with no expiry)
-- or belongs to a new window.
for counter = 1, 3 do
  if redis.call("PEXPIRETIME", KEYS[counter]) == tonumber(ARGV[counter]) then
    if counter == 2 and ARGV[4] == "1" then
      redis.call("DEL", KEYS[counter])
    else
      redis.call("DECR", KEYS[counter])
    end
  end
end
return 0
