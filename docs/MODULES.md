# Source modules

SWARNA programs can be split across sibling `.sw` files. A module named
`math` is the file `math.sw` in the same directory as the importing file.
Imports are flat, dependency-first, and declared before any other statement.

This page covers the module feature shipped in 0.6.0. The design rationale is
in [ADR 0012](decisions/0012-source-modules.md).

## Exporting names

Declarations are private by default. Add `pub` to a top-level `fn`, `struct`,
`enum`, `let`, or `const` to make it importable:

```swarna
# math.sw
pub fn square(x: Int) -> Int { x * x }
pub let answer = 42
pub struct Point { x: Int, y: Int }
pub enum Status { Ready, Waiting }

fn helper() -> Int { 1 }   # private: usable inside math.sw only
```

`impl` blocks do not take `pub`. Methods are reached through values of their
type. Imported names are not re-exported: importing `math` does not make
`square` available to another file that imports you.

## Importing names

Only the `from ... import ...` forms exist:

```swarna
from math import square
from math import square, Point, Status
from math import *
```

- The first two import selected public names.
- `*` imports every public name.
- `import math` and qualified access such as `math.square(3)` are not part of
  this version.
- Repeating a name, or importing a name that collides with a declaration in
  the same file, is an error.

Imports must be at the top of the file, before any other statement. They are
also top-level only; an import inside a function or block is rejected.

```swarna
# main.sw
from math import square, Point

let point = Point { x: 3, y: 4 }
print(square(point.x), point.y)
```

```bash
swarna run main.sw
# 9, 4
```

## Initialization order

A module's top-level statements run once, after its own dependencies run, and
before the importer's remaining top-level statements. A module imported through
several paths is loaded and executed once per run.

```swarna
# setup.sw
print("setup")
pub fn value() -> Int { 7 }

# main.sw
from setup import value
print(value())
```

```text
setup
7
```

`swarna run`, `swarna check`, `swarna vm`, `swarna bytecode`, file input, and
stdin input all resolve modules. The REPL rejects imports because it cannot
keep loaded module state yet; run a file instead.

Modules are resolved relative to the importing file's directory. Stdin and
inline source use the current working directory.

## Diagnostics

Module errors use stable codes:

| Code | Meaning |
| --- | --- |
| `E0240` | Unknown module |
| `E0241` | Unknown or private imported name |
| `E0242` | Duplicate import name |
| `E0243` | Circular import |
| `E0244` | Import in the wrong place (including REPL imports) |
| `E0245` | Invalid module name |

Diagnostics point at the file that contains the problem. An error in
`math.sw` names `math.sw` and shows that file's source line, even when the
run started from `main.sw`.

Circular imports report the whole cycle:

```text
error: Circular import: a -> b -> a
```

## Current limits

- Modules are files in one directory. Subdirectories, packages, and path
  fragments are not supported yet.
- There are no aliases, selective re-exports, package manifests, lockfiles, or
  remote registries.
- Qualified access and module values are future work.
- The language server resolves sibling imports for diagnostics and publishes
  each error against the file that owns it. Completion includes the public
  names imported from sibling modules; document symbols still describe only
  the open file.
