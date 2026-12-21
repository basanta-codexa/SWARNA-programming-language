# Standard library

SWARNA has no package manager yet, so the built-ins below are the standard
library. They are available in every file without an import, and their names
cannot be redefined.

The type checker knows each signature, so a wrong argument type or count is a
compile-time error with a hint. The interpreter and the VM implement the same
functions; the engine parity tests run every example on both engines.

## Output and input

| Function | Signature | Notes |
| --- | --- | --- |
| `print` | `print(value, ...)` | Prints one or more values separated by a space, then a newline. Returns Unit. |
| `input` | `input() -> String` | Reads one line from stdin. |

## Text

| Function | Signature | Notes |
| --- | --- | --- |
| `len` | `len(value) -> Int` | Length of a String, List, or Map. |
| `trim` | `trim(text: String) -> String` | Removes leading and trailing whitespace. |
| `upper` | `upper(text: String) -> String` | Uppercases every character. |
| `lower` | `lower(text: String) -> String` | Lowercases every character. |
| `replace` | `replace(text: String, from: String, to: String) -> String` | Replaces every occurrence of `from`. |
| `starts_with` | `starts_with(text: String, prefix: String) -> Bool` | |
| `ends_with` | `ends_with(text: String, suffix: String) -> Bool` | |
| `find` | `find(text: String, part: String) -> Int` | Index of the first match, or `-1`. |
| `contains` | `contains(text: String, part: String) -> Bool` | |
| `split` | `split(text: String, separator: String) -> List[String]` | The separator must not be empty. |
| `join` | `join(parts: List[String], separator: String) -> String` | |

## Numbers

| Function | Signature | Notes |
| --- | --- | --- |
| `abs` | `abs(value: Int \| Float) -> Int \| Float` | Absolute value. |
| `min` | `min(a, b)` | Smaller of two Int or Float values. |
| `max` | `max(a, b)` | Larger of two Int or Float values. |
| `sqrt` | `sqrt(value: Int \| Float) -> Float` | The value must be non-negative. |
| `floor` | `floor(value: Int \| Float) -> Int` | |
| `ceil` | `ceil(value: Int \| Float) -> Int` | |
| `round` | `round(value: Int \| Float) -> Int` | |
| `int` | `int(value) -> Int` | Converts a Bool, number, or numeric String to Int. |
| `float` | `float(value) -> Float` | Converts a Bool, number, or numeric String to Float. |
| `str` | `str(value) -> String` | Renders any value as text. |
| `sum` | `sum(values: List[Int] \| List[Float])` | Total of a numeric list; returns Int or Float to match. Returns Unknown when the list's element type is unknown (`Unknown`), except for a direct empty list literal, which is Int. |

## Lists

| Function | Signature | Notes |
| --- | --- | --- |
| `append` | `append(values: List[T], value: T)` | Mutates the list in place and returns Unit. |
| `first` | `first(values: List[T]) -> T` | Fails on an empty list. |
| `last` | `last(values: List[T]) -> T` | Fails on an empty list. |
| `reverse` | `reverse(values: List[T]) -> List[T]` | Returns a new list; the original is unchanged. |
| `range` | `range(stop)` / `range(start, stop)` / `range(start, stop, step)` | Returns `List[Int]`. Rejects ranges longer than the configured maximum range size (default 1,000,000) before allocating. |

## Maps

| Function | Signature | Notes |
| --- | --- | --- |
| `get` | `get(mapping: Map[K, V], key: K, default: V) -> V` | Returns the default when the key is missing. |
| `len` | `len(mapping) -> Int` | Number of entries. |

Indexing (`mapping[key]`) fails when the key is missing; `get` is the safe form.

A map with `String` keys also supports field access: `row.score` is the same as
`row["score"]` and fails with a clear diagnostic when the key is missing. This
is what makes rows read with `read_csv` pleasant to use.

## Table helpers

`read_csv` returns a `List[Map[String, T]]` — one map per row. Lists of rows and
the grouped maps they produce have built-in methods for the common table work:

| Call | Returns | Notes |
| --- | --- | --- |
| `rows.group_by("team")` | `Map[String, List[Map[String, T]]]` | Groups rows by a String column, keeping first-seen order. |
| `rows.sort_by("score")` | `List[Map[String, T]]` | Sorts rows by a column. Pass `true` as a second argument to sort descending. |
| `rows.sum_by("score")` | `Float` | Adds a numeric column. |
| `groups.mean("score")` | `Map[String, Float]` | Averages a numeric column of each group. |

```swarna
let rows = read_csv("scores.csv", { name: String, team: String, score: Float })
let averages = rows.group_by("team").mean("score")
print(averages)          # {"Blue": 90.0, "Red": 82.0}
print(rows.sort_by("score", true)[0].name)
```

`examples/team_averages.sw` is the shortest version of this program.

## Files

| Function | Signature | Notes |
| --- | --- | --- |
| `read_file` | `read_file(path: String) -> String` | Reads a whole file as text. |
| `read_csv` | `read_csv(path: String, schema: { name: Type, ... }) -> List[Map[String, T]]` | Reads a CSV file with a header row and converts each cell to the schema type (`Int`, `Float`, `String`, or `Bool`). |
| `write_file` | `write_file(path: String, text: String)` | Creates or replaces a file. |
| `write_csv` | `write_csv(path: String, rows: List[Map[String, T]], columns: List[String] = ...)` | Writes a header and one line per row. The header comes from the first row unless `columns` is passed. Values may be `String`, `Int`, `Float`, or `Bool`; commas, quotes, and newlines are escaped. |
| `append_file` | `append_file(path: String, text: String)` | Adds to the end of a file. |
| `exists` | `exists(path: String) -> Bool` | |

File errors are runtime errors with a stable code, not crashes.

## Dates

Dates are ISO-8601 strings (`YYYY-MM-DD`), so `==`, `<`, and `sort_by` already
work on them. These functions validate input and handle calendar arithmetic:

| Function | Signature | Notes |
| --- | --- | --- |
| `today` | `today() -> String` | Today's local date. |
| `parse_date` | `parse_date(text: String) -> String` | Validates `YYYY-MM-DD` and returns it unchanged. |
| `add_days` | `add_days(date: String, days: Int) -> String` | Adds or subtracts whole days across months and years. |
| `days_between` | `days_between(start: String, end: String) -> Int` | Signed difference in days. |
| `format_date` | `format_date(date: String, pattern: String) -> String` | Formats with `strftime` patterns such as `%d %B %Y`. |

```swarna
print(today())                                   # 2026-12-10
print(add_days("2026-12-10", 5))                 # 2026-12-15
print(days_between("2026-12-01", "2026-12-10"))  # 9
print(format_date("2026-12-10", "%d %B %Y"))     # 10 December 2026
```

## JSON

JSON is the built-in `Json` enum:

```text
Json.Null
Json.Bool(Bool)
Json.Number(Float)
Json.Text(String)
Json.Array(List[Json])
Json.Object(Map[String, Json])
```

| Function | Signature | Notes |
| --- | --- | --- |
| `parse_json` | `parse_json(text: String) -> Json` | Invalid JSON is a runtime error. |
| `to_json` | `to_json(value: Json) -> String` | Compact JSON text. |

Numbers become `Json.Number(Float)`, so `92` round-trips as `92.0`. Use
`floor`, `ceil`, or `round` when you need an `Int`.

## See also

- [Tutorial](TUTORIAL.md) for worked examples.
- [Modules](MODULES.md) for sharing your own functions between files.
