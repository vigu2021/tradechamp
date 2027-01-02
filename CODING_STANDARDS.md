# Coding standards

How code here should read. Reviewers hold every change to it; authors read it before calling code finished. It holds mostly what needs judgement: Ruff, Biome, the type checkers and the architecture tests check the rest.

The test for each function: someone new to the codebase can follow it from top to bottom, once, without working anything out in their head.

## Shape

- **Newspaper order:** in every file, public things on top and private helpers (`_name`) at the bottom, so a file reads top-down from the headline to the details. Inside a class, public methods before private ones. A function sits above the helpers it calls. Only a value that another one needs while the file loads goes above it.
- **One step per line:** a line prepares something, runs something or uses its result. Returning a call directly is fine. A calculation gets its own named line when it takes thought to follow inside the call.
- **Steps in a function:** split the steps into blocks separated by a blank line, using early returns (or raises) instead of nested or chained conditions.
- **Same job, same shape:** functions that do the same kind of work look alike. In a `crud.py`: prepare the query, run it, return the result. A simple lookup can return the call directly.
- **Helpers:** extract one when two places need it, or when the function is too long to follow without it. Otherwise keep the code inline, so it reads top to bottom.
- **Simplest form that works:** before accepting a clever construct (a query inside a query, an alias for one use), write the plain one, check that it returns the same, and keep it unless it is clearly worse.
- **Loops:** a loop with a known number of tries is a `for` loop, not `while True`.

## Names

- A name says what the thing is or does, clearly enough to understand where it's used without opening its file: `api-unavailable`, not `unavailable`; `browser-fetch.ts`, not `browser.ts`.
- One word per idea across the code, logs and docs. Two functions that do the same thing share the wording: `insert_instrument_unless_it_exists` and `insert_candles_unless_they_exist`, not `..._unless_saved`.
- A variable that holds a time or an amount says which one: `newest_candle_open_time`, not `newest`. A parameter can stay short (`start`, `end`) when its function makes clear which.
- Constants are `UPPER_CASE`, never with a leading `_`, even when only their own file uses them. The `_` prefix is for private functions, classes and objects (`_password_hasher`).

## Comments and docstrings

- Write one only for what the code can't show: a reason, an outside limit, a deliberate order, or an error it raises. Say it once, in one place, and keep it short.
- A block whose reason isn't obvious gets one line saying why it is there, as in the second example.
- When a calculation is hard to picture from its name and types, its docstring shows one worked example: `12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes.`
- Skip a docstring when the name and types already say it. When you change code, update or delete its comments.

## Examples

Each pair is from this repo: the first version worked, and the owner asked for the second because it is easier to read.

One step per line:

```python
return (await database_session.execute(statement)).scalar_one()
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

A plain update. Its rule is an `if` in the caller, and the conditions it didn't need are gone:

```python
has_candles = select(Candle.open_time).select_from(Candle).where(Candle.instrument_id == Instrument.id).correlate(Instrument).exists()
statement = (
    update(Instrument)
    .where(
        and_(
            Instrument.id == instrument_id,
            Instrument.is_active,
            has_candles,
            # Or every healthy instrument would be written once a minute.
            or_(Instrument.is_ready.is_(False), Instrument.load_problem.is_not(None)),
        )
    )
    .values(is_ready=True, load_problem=None)
)
```

```python
# jobs.py
newest_open_time = await read_newest_open_time(database_session, instrument.id)
if newest_open_time is None:
    # Binance has no prices for it yet.
    return

await crud.update_instrument_to_ready(database_session, instrument.id)

# crud.py
statement = update(Instrument).where(Instrument.id == instrument_id).values(is_ready=True, load_problem=None)
```

A name that says what comes back, so the line that uses it can be read without opening its file:

```tsx
<h1 className="sr-only">{fullName(instrument)} chart</h1>
```

```tsx
<h1 className="sr-only">{formatTradingPairAndMarket(instrument)} chart</h1>
```

No comment for what the name and type already say. Here `null` can only mean that there is no history yet:

```ts
/** Null while it has no candles. */
history: History | null;
```

```ts
history: History | null;
```

A loop that shows how often it runs:

```python
remaining_waits = iter(RETRY_WAITS_SECONDS)
while True:
    ...
    usual_wait_seconds = next(remaining_waits, None)
    if usual_wait_seconds is None:
        raise AppError(...)
```

```python
for failed_tries in range(MAX_TRIES):
    ...

raise AppError(...)
```

A condition with a name that says what it decides, so nobody has to work out when it is true:

```ts
if (direction === "out" || !hasEmptyPart) {
  this.canvas.zoomOneStep(direction, "right");
  return;
}
```

```ts
const mustKeepLeftEdge = direction === "in" && hasExtraSpaceOnRight;
if (!mustKeepLeftEdge) {
  this.canvas.zoomOneStep(direction, "right");
  return;
}
```
