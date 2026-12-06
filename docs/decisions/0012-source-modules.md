# ADR 0012: Source modules and flat imports

**Status:** Accepted; implementation in progress

**Date:** 2026-12-06

**Deciders:** project maintainer

## Context

Blueprint §7.1 proposes source modules such as `module math` with
`import math` and qualified `math.square(5.0)`. §7.2 requires a resolver,
exports, initialization order, cycle detection, and actionable diagnostics.
Task 9 asks for module grammar to be specified before implementation.

The current language has no imports, no visibility, and executes one source
file. A parser instance only recognizes `Name { ... }` as struct construction
when `Name` was declared earlier in the same file, so an imported type must be
known before the importing file is parsed. The checker and both execution
engines consume one merged `Program`.

Qualified access would require dotted names in type annotations, struct
construction, enum construction, patterns, and impl blocks, plus module values.
That is a larger change than the first module milestone needs.

## Decision

1. **A module is a source file.** A module named `math` is the sibling file
   `math.sw`. Module names are identifiers: ASCII letters, digits, and
   underscores, not starting with a digit. Subdirectories and path fragments
   are out of scope for v1, which also rules out path traversal.

2. **Imports are flat and declared with `from`.** Only these forms exist:

   ```swarna
   from math import square
   from math import square, Point, Status
   from math import *
   ```

   The first two import selected public names. `*` imports every public name.
   `import math` and qualified access such as `math.square(5.0)` are not part
   of v1. Imports must appear at the top of a file, before any other statement.

3. **Visibility is explicit and private by default.** `pub` may prefix a
   top-level `fn`, `struct`, `enum`, `let`, or `const`. Only `pub` declarations
   can be imported. Methods in an `impl` block are reachable through values of
   their type; `impl` itself is not exported and does not take `pub`. Imported
   names are not re-exported.

4. **Imports are resolved from the importing file's directory.** `math.sw`
   imported by `app/main.sw` must be `app/math.sw`. A missing module, an
   unknown name, or a private name is a resolver diagnostic.

5. **Initialization is dependency-first and once.** Top-level statements in a
   module run once, after its own dependencies, before the importer's remaining
   top-level statements. A module imported through several paths is loaded and
   executed once per run. There is no persistent module cache in v1.

6. **Cycles are errors.** The resolver reports the full cycle, for example
   `a -> b -> a`, at the import that closes it.

7. **Names are resolved before checking.** The resolver loads and parses every
   reachable module, then merges them into one `Program`. Declarations from
   non-entry modules are renamed with a stable `module$name` prefix. Imports
   rewrite references to the exported prefixed names. Local bindings shadow
   imports and module-level names normally. This keeps the checker,
   interpreter, and VM unchanged and preserves interpreter/VM parity.

8. **Imports are top-level only.** An import inside a function or block is a
   semantic error, not a local module load.

9. **New diagnostic codes.** `E0240` unknown module, `E0241` unknown or private
   import, `E0242` duplicate import name, `E0243` circular import, `E0244`
   misplaced import, and `E0245` invalid module name.

10. **Deferred.** Qualified names, selective re-exports, package manifests,
    lockfiles, remote registries, dynamic plugins, binary modules, and
    incremental invalidation are later milestones. REPL imports are deferred
    until the REPL can keep loaded module state; file, stdin, `check`, `vm`, and
    bytecode runs support imports first.

## Consequences

Modules become an ordinary file-organization tool for functions, constants,
structs, and enums. Because the resolver produces a single renamed program,
both engines and all existing analysis reuse their current paths. Diagnostics
gain a source name so an error in `math.sw` points at `math.sw`, not at a line
in the entry file.

Flat imports avoid dotted-name grammar but can collide. The resolver reports
collisions instead of silently shadowing. Name mangling means runtime and
compiler internals see names such as `math$square`; users never write those
names.

## Compatibility impact

`from`, `import`, and `pub` become reserved keywords, so a program that used
them as identifiers must rename them. Files without imports behave exactly as
before. Existing single-file tests and entry points are unchanged.

## Alternatives considered

- **Qualified `import math` + `math.square`.** Rejected for v1 because it needs
  dotted types, construction, patterns, impl targets, and module values. Flat
  imports give a complete, testable feature now and can be extended later.
- **Textual inclusion of module files.** Rejected because private declarations
  would leak, duplicate names would collide, and cycle detection would be
  unreliable.
- **Separate runtime environments per module.** Rejected for v1 because the VM
  resolves globals by name and would need a module-linking opcode. Mangling
  keeps one global program and existing parity guarantees.
- **`use math::square` syntax.** Rejected to avoid adding a `::` token and a
  second separator style when `from ... import ...` already matches the
  blueprint's selective-import candidate.

## Verification

Implementation must add parser, resolver, CLI, parity, and multi-file tests:
missing module, private import, wildcard import, selective import, imported
struct and enum, duplicate names, misplaced import, circular import, and
dependency-first output. The full suite runs on Python 3.10, 3.13, and 3.14.

## References

- Blueprint §7.1–§7.4 and Task 9
- `compiler/parser/parser.py` struct/enum construction tracking
- `compiler/semantic/checker.py` single-program checking
- `runtime/interpreter.py` and `runtime/vm.py` name-based globals
- ADR 0001 (CLI grammar), ADR 0011 (CLI aliases)
