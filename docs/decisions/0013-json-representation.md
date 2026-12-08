# ADR 0013: JSON uses an explicit `Json` enum

**Status:** Accepted; implemented in 0.7.0

**Date:** 2026-12-08

**Deciders:** project maintainer

## Context

Data scripts need to read and write JSON. The language is statically typed and
already has enums with payloads, exhaustive `match`, lists, maps, and modules.
The open question was how a JSON document should map onto SWARNA types.

Three properties matter:

1. Any valid JSON document, including nested arrays and objects, must be
   representable.
2. A value's shape must be visible in its type, so a program cannot treat a
   number as an object without handling the failure.
3. The representation must work identically in the interpreter and the VM and
   must not require a new runtime type system.

## Decision

JSON is represented by one built-in enum:

```swarna
enum Json {
    Null,
    Bool(Bool),
    Number(Float),
    Text(String),
    Array(List[Json]),
    Object(Map[String, Json])
}
```

`Json` is always in scope. `Json.Variant` construction, type annotations such
as `fn label(value: Json) -> String`, and `match` patterns use the ordinary
enum rules. Programs cannot redeclare a type named `Json`.

Two built-ins convert between text and this representation:

```swarna
fn parse_json(text: String) -> Json
fn to_json(value: Json) -> String
```

`parse_json` accepts UTF-8 JSON text and returns the matching `Json` tree.
Invalid syntax, including the non-standard `NaN` and `Infinity` constants, is a
runtime error with a line and column. `to_json` serializes a `Json` value to
compact UTF-8 JSON text.

## Consequences

- **Every shape is explicit.** Extracting a field requires matching
  `Json.Object` and then indexing the map. Forgetting a case is a compile-time
  or match error rather than a surprising runtime coercion.
- **Numbers are `Float`.** JSON does not distinguish integers from other
  numbers. `1` parses as `Json.Number(1.0)` and serializes as `1.0`. Use
  `floor`, `ceil`, or `round` when an `Int` is required.
- **Objects preserve document order.** `Json.Object` uses the existing
  insertion-ordered map, so serialization keeps the order produced by parsing
  or by the program.
- **No untyped `Any` or dynamic map type is introduced.** The static type
  system stays closed, and JSON support does not become an escape hatch around
  it.
- **Conversion is manual at the boundary.** A program that wants a struct must
  read fields from the `Json.Object` map and construct the struct itself. A
  schema-driven decoder can be added later without changing this
  representation.
- **Both engines share the conversion code.** The enum is checker metadata and
  the conversion lives in `runtime/json_support.py`, so `Op.BUILTIN` gives the
  interpreter and the VM the same behavior.

## Alternatives considered

**A dynamic `json` map type.** Rejected: it would require a new dynamic value
category, weaken static checking, and duplicate what enums already express.

**Separate runtime-only JSON values.** Rejected: values must be printable,
matchable, storable in collections, and usable across function boundaries.

**A struct with optional fields.** Rejected: JSON arrays and nested objects
need recursion through the same type, which an enum payload expresses directly.

**Schema-driven decoding from the start.** Deferred: `read_csv` already shows
that schema-driven input is useful, but a JSON decoder needs a schema format
and error policy of its own. `parse_json` plus `match` is the smaller, honest
first step.
