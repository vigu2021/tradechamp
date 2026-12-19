-- Take back one login attempt from a counter, only if the counter still exists.
-- A plain DECR on an expired counter would create a new one at -1, with no expiry.
if redis.call("EXISTS", KEYS[1]) == 1 then
  return redis.call("DECR", KEYS[1])
end
return 0
