# Coding standards

How code here should read. Reviewers hold every change to it; authors read it before calling code finished. It holds only what needs judgement: Ruff, Biome, the type checkers and the architecture tests check the rest.

The test for each function: someone new to the codebase can follow it from top to bottom, once, without working anything out in their head.

## Shape

- **Newspaper order:** in every file, public things on top and private helpers (`_name`) at the bottom, so a file reads top-down from the headline to the details. Inside a class, public methods before private ones. A function sits above the helpers it calls.
- **One step per line:** a line prepares something, runs something or returns something. A calculation gets its own named line before the call that uses it.
- **Steps in a function:** split the steps into blocks separated by a blank line, using early returns (or raises) instead of nested or chained conditions.
- **Same job, same shape:** functions that do the same kind of work look alike. In a `crud.py`: prepare the query, run it, return the result.
- **Helpers:** extract one when two places need it, or when the function is too long to follow without it. Otherwise keep the code inline, so it reads top to bottom.
- **Simplest form that works:** before accepting a clever construct (a query inside a query, an alias for one use), try the plain one and compare the results.

## Names

- A name says what the thing is or does, clearly enough to understand where it's used without opening its file: `api-unavailable`, not `unavailable`; `browser-fetch.ts`, not `browser.ts`.
- One word per idea across the code, logs and docs. Two functions that do the same thing share the wording: `insert_instrument_unless_it_exists` and `insert_candles_unless_they_exist`, not `..._unless_saved`.
- A time or an amount says which one it is: `newest_candle_open_time`, not `newest`.
- Constants are `UPPER_CASE`, never with a leading `_`, even when only their own file uses them. The `_` prefix is for private functions, classes and objects (`_password_hasher`).

## Comments and docstrings

- Write one for what the code can't show: a reason, an outside limit, a deliberate order, or an error it raises. Say it once, in one place, and keep it short.
- A block whose reason isn't obvious gets one line saying why it is there, as in the second example.
- A helper that calculates shows one worked example in its docstring: `12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes.`
- Skip a docstring when the name and types already say it. When you change code, update or delete its comments.

## Examples

Each pair is from this repo: the first version worked, and the owner asked for the second because it is easier to read.

One step per line:

```python
return (await database_session.execute(find_instrument)).scalar_one()
```

```python
rows = await database_session.execute(statement)

return rows.scalar_one()
```

A calculation with a name and a reason, instead of hidden in the call:

```python
return await crud.select_timeframe_candles(..., start=newest_open_time - (max_count - 1) * timeframe_length, end=end)
```

```python
# The newest candle is the one holding the last finished minute, and is already one of `max_count`.
newest_candle_open_time = _round_down_to_interval(end - MINUTE_LENGTH, timeframe_length)
oldest_candle_open_time = newest_candle_open_time - (max_count - 1) * timeframe_length

return await crud.select_timeframe_candles(..., start=oldest_candle_open_time, end=end)
```
