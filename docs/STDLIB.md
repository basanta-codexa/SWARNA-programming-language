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
| `sum` | `sum(values: List[Int] \| List[Float])` | Total of a numeric list; returns Int or Float to match. |

## Lists

| Function | Signature | Notes |
| --- | --- | --- |
| `append` | `append(values: List[T], value: T)` | Mutates the list in place and returns Unit. |
| `first` | `first(values: List[T]) -> T` | Fails on an empty list. |
| `last` | `last(values: List[T]) -> T` | Fails on an empty list. |
| `reverse` | `reverse(values: List[T]) -> List[T]` | Returns a new list; the original is unchanged. |
| `range` | `range(stop)` / `range(start, stop)` / `range(start, stop, step)` | Returns `List[Int]`. |

## Maps

| Function | Signature | Notes |
| --- | --- | --- |
| `get` | `get(mapping: Map[K, V], key: K, default: V) -> V` | Returns the default when the key is missing. |
| `len` | `len(mapping) -> Int` | Number of entries. |

Indexing (`mapping[key]`) fails when the key is missing; `get` is the safe form.

## Files

| Function | Signature | Notes |
| --- | --- | --- |
| `read_file` | `read_file(path: String) -> String` | Reads a whole file as text. |
| `read_csv` | `read_csv(path: String, schema: { name: Type, ... }) -> List[Map[String, T]]` | Reads a CSV file with a header row and converts each cell to the schema type (`Int`, `Float`, `String`, or `Bool`). |
| `write_file` | `write_file(path: String, text: String)` | Creates or replaces a file. |
| `append_file` | `append_file(path: String, text: String)` | Adds to the end of a file. |
| `exists` | `exists(path: String) -> Bool` | |

File errors are runtime errors with a stable code, not crashes.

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
