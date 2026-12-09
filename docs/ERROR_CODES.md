# Error codes

Every SWARNA diagnostic carries a stable code. The language server sends it
as the LSP `code` field, and the `DiagnosticError` API exposes it, so editors
and scripts can match on it without parsing messages. The CLI does not print
codes in its human-readable output.

## Number scheme

| Range | Meaning |
| --- | --- |
| `E0x01` | General errors: unclassified, syntax, semantic, runtime |
| `E02xx` | Name, type, declaration, generic, and module errors |
| `E04xx` | Runtime errors raised while a program runs |
| `W01xx` | Linter warnings |

Codes never change meaning once released. New checks get new codes.

## Errors

| Code | Meaning |
| --- | --- |
| `E0001` | Unclassified error |
| `E0201` | Undefined name |
| `E0202` | Type mismatch |
| `E0203` | Unknown struct |
| `E0204` | Duplicate struct |
| `E0205` | Duplicate field |
| `E0206` | Unknown field |
| `E0207` | Missing field |
| `E0208` | Field type mismatch |
| `E0209` | Not a struct |
| `E0210` | Assignment to a field of a constant |
| `E0211` | Unknown enum |
| `E0212` | Duplicate variant |
| `E0213` | Duplicate match arm |
| `E0214` | Unreachable match arm |
| `E0215` | Non-exhaustive match |
| `E0216` | Payload mismatch |
| `E0217` | Duplicate enum |
| `E0218` | Not callable |
| `E0219` | Wrong number of arguments |
| `E0220` | Wrong argument type |
| `E0221` | Wrong return type |
| `E0222` | Assignment to an immutable capture |
| `E0223` | Unsupported capture |
| `E0224` | Duplicate method |
| `E0225` | Unknown method |
| `E0226` | Invalid method receiver |
| `E0227` | `self` used outside a method |
| `E0228` | Mutation through an immutable `self` |
| `E0229` | Unknown type variable |
| `E0230` | Wrong number of type arguments |
| `E0231` | Duplicate type parameter |
| `E0232` | Instantiation limit reached |
| `E0233` | Invalid generic declaration |
| `E0234` | Conflicting type inference |
| `E0235` | Unresolved type variable |
| `E0240` | Unknown module |
| `E0241` | Unknown import |
| `E0242` | Duplicate import |
| `E0243` | Circular import |
| `E0244` | Misplaced import |
| `E0245` | Invalid module name |
| `E0301` | Syntax error |
| `E0302` | Semantic error |
| `E0401` | Runtime error |
| `E0402` | Division by zero |

## Warnings

`swarna lint` reports these. They do not fail a run unless `--deny-warnings` is
passed. Prefix an intentionally unused name with `_`.

| Code | Meaning |
| --- | --- |
| `W0101` | Unused binding |
| `W0102` | Unused parameter |
| `W0103` | Unused import |
| `W0104` | Unreachable code |

## See also

- [Existing language behavior](EXISTING_LANGUAGE_BEHAVIOR.md) for how
  diagnostics are rendered.
- [Editor support](EDITOR_SUPPORT.md) for the LSP diagnostic mapping.
