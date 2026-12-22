import argparse
import sys
from pathlib import Path

from swarna.compiler.bytecode.program import CompiledProgram, FunctionInfo
from swarna.compiler.codegen.compiler import Compiler, GenericFunctionTemplate
from swarna.compiler.diagnostics import (
    DiagnosticError,
    SwarnaSemanticErrorGroup,
    render_diagnostic,
)
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.modules.resolver import reject_imports, resolve_source
from swarna.compiler.semantic.checker import Binding, FunctionSignature, Type, TypeChecker, type_from_annotation, type_of_value
from swarna.compiler.values import format_value
from swarna.runtime.interpreter import Interpreter
from swarna.runtime.vm import VM
from swarna import __version__


def _is_source_file(argument: str) -> bool:
    """Check for a source file without letting odd inline source raise here.

    On POSIX, `Path.is_file()` raises OSError for overlong path components;
    inline programs are often longer than a filename. Treat any such failure
    as "not a file" and let the normal source pipeline handle the text.
    """
    try:
        return Path(argument).is_file()
    except (OSError, ValueError):
        return False


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("expected a number of at least 1")
    return value


def _looks_like_path(argument: str) -> bool:
    """Guess whether a CLI argument names a file rather than inline source."""

    if not argument or any(char.isspace() for char in argument):
        return False
    if any(char in argument for char in "(){}[]=+-\"'#"):
        return False
    normalized = argument.replace("\\", "/")
    name = normalized.rsplit("/", 1)[-1]
    if "/" in normalized:
        return "." in name
    return bool(name) and (name[0].isalpha() or name[0] == "_") and "." in name


def lex_source(source: str) -> str:
    tokens = Lexer(source).tokenize()
    return "\n".join(f"{t.type.name} {t.value!r} ({t.line}:{t.column})" for t in tokens)


def parse_source(
    source: str, *, source_name: str | None = None, base_dir=None
) -> str:
    resolved = resolve_source(
        source, source_name=source_name, base_dir=base_dir
    )
    return repr(resolved.program)


def emit_bytecode_source(
    source: str, *, source_name: str | None = None, base_dir=None
) -> str:
    resolved = resolve_source(
        source, source_name=source_name, base_dir=base_dir
    )
    checker = TypeChecker()
    try:
        checker.check(resolved.program)
        compiled = Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
        ).compile(resolved.program)
    except DiagnosticError as error:
        resolved.attach_source(error)
        raise
    lines = [repr(i) for i in compiled.instructions]
    for function in compiled.functions.values():
        lines.append(f"FUNCTION {function.name}/{len(function.parameters)}")
        lines.extend(f"  {repr(i)}" for i in function.instructions)
    return "\n".join(lines)


def check_source(
    source: str, *, source_name: str | None = None, base_dir=None
) -> str:
    """Parse and type-check the source without executing it.

    Reports every semantic error the checker can find, not only the first.
    """

    resolved = resolve_source(
        source, source_name=source_name, base_dir=base_dir
    )
    try:
        errors = TypeChecker().check_all(resolved.program)
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise SwarnaSemanticErrorGroup(errors)
    except DiagnosticError as error:
        resolved.attach_source(error)
        raise
    return ""


def _print_diagnostics(
    source: str,
    error: DiagnosticError,
    *,
    source_name: str | None = None,
    explain: bool = False,
) -> None:
    """Render every diagnostic in an error, one after another."""

    for item in error.diagnostics():
        if source_name and item.source is None and item.source_name is None:
            item.source_name = source_name
        text = item.source if item.source is not None else source
        print(render_diagnostic(text, item, explain=explain), file=sys.stderr)


_ALIASES = {
    "run": "--run",
    "check": "--check",
    "repl": "--run",
    "lex": "--lex",
    "parse": "--parse",
    "bytecode": "--emit-bytecode",
    "emit-bytecode": "--emit-bytecode",
    "vm": "--vm",
    "lsp": "--lsp",
    "version": "--version",
    "help": "--help",
}


def _expand_aliases(argv: list[str]) -> list[str]:
    """Rewrite `swarna run file.sw` style aliases to the canonical flags."""

    if argv and argv[0] in _ALIASES:
        return [_ALIASES[argv[0]], *argv[1:]]
    return argv


def _is_constant(constants, name: str) -> bool:
    if isinstance(constants, dict):
        return constants.get(name, False)
    return name in constants


def _bindings_from_env(env: dict, constants) -> dict[str, Binding]:
    return {
        name: Binding(type_of_value(value), constant=_is_constant(constants, name))
        for name, value in env.items()
    }


def _sync_checker_env(checker: TypeChecker, env: dict, constants) -> None:
    """Mirror runtime bindings into a persistent checker.

    Existing checker bindings keep their static type (so an empty list or a
    generic struct does not lose its inferred arguments), while bindings that
    never reached the runtime are dropped so a failed submission cannot leave
    phantom names behind.
    """

    synced: dict[str, Binding] = {}
    for name, value in env.items():
        existing = checker.env.get(name)
        constant = _is_constant(constants, name)
        if existing is not None:
            synced[name] = Binding(
                existing.type, constant=constant, span=existing.span
            )
        else:
            synced[name] = Binding(type_of_value(value), constant=constant)
    checker.env = synced


def _bindings_from_interpreter(interpreter: Interpreter) -> dict[str, Binding]:
    return _bindings_from_env(interpreter.env, interpreter.constant)


def _signature_from_function(
    name: str,
    function,
    type_parameters: tuple[str, ...] = (),
) -> FunctionSignature:
    annotations = function.parameter_annotations
    if len(annotations) != len(function.parameters):
        annotations = tuple(None for _ in function.parameters)
    parameters = tuple(
        type_from_annotation(annotation, type_parameters)
        if annotation is not None
        else Type.UNKNOWN
        for annotation in annotations
    )
    return_type = (
        type_from_annotation(function.return_annotation, type_parameters)
        if function.return_annotation is not None
        else None
    )
    return FunctionSignature(
        name=name,
        parameters=parameters,
        return_type=return_type,
        span=function.span,
        type_parameters=type_parameters,
    )


def _functions_from_interpreter(interpreter: Interpreter) -> dict[str, FunctionSignature]:
    signatures: dict[str, FunctionSignature] = {}
    for name, function in interpreter.functions.items():
        signatures[name] = _signature_from_function(name, function)
    for name, (type_parameters, template) in interpreter.generic_functions.items():
        signatures[name] = _signature_from_function(
            name, template, tuple(type_parameters)
        )
    return signatures


def run_source(
    source: str,
    interpreter: Interpreter | None = None,
    function_signatures: dict[str, FunctionSignature] | None = None,
    *,
    checker: TypeChecker | None = None,
    source_name: str | None = None,
    base_dir=None,
    max_steps: int | None = None,
    max_range_size: int | None = None,
) -> str:
    if interpreter is None:
        interpreter = Interpreter()
    if max_steps is not None:
        interpreter.max_steps = max_steps
    if max_range_size is not None:
        interpreter.max_range_size = max_range_size
    if checker is None:
        functions = _functions_from_interpreter(interpreter)
        if function_signatures is not None:
            functions.update(function_signatures)
        checker = TypeChecker(_bindings_from_interpreter(interpreter), functions)
    else:
        _sync_checker_env(checker, interpreter.env, interpreter.constant)
        for name, signature in _functions_from_interpreter(interpreter).items():
            checker.functions.setdefault(name, signature)
        if function_signatures is not None:
            for name, signature in function_signatures.items():
                checker.functions.setdefault(name, signature)
    resolved = resolve_source(
        source,
        source_name=source_name,
        base_dir=base_dir,
        known_structs=set(checker.structs),
        known_enums=set(checker.enums),
    )
    program = resolved.program
    output_start = len(interpreter.output)
    try:
        checker.check(program)
        if function_signatures is not None:
            function_signatures.clear()
            function_signatures.update(checker.functions)
        interpreter.eval(
            program, checker.expression_types, checker.generic_instantiations
        )
    except DiagnosticError as error:
        resolved.attach_source(error)
        raise
    return "\n".join(format_value(value) for value in interpreter.output[output_start:])


def run_vm_source(
    source: str,
    print_hook=None,
    vm: VM | None = None,
    functions: dict[str, FunctionInfo] | None = None,
    function_signatures: dict[str, FunctionSignature] | None = None,
    *,
    checker: TypeChecker | None = None,
    generic_functions: dict[str, GenericFunctionTemplate] | None = None,
    source_name: str | None = None,
    base_dir=None,
    max_call_depth: int | None = None,
    max_steps: int | None = None,
    max_range_size: int | None = None,
) -> str:
    """Run source on the VM, optionally preserving state across calls."""

    target_vm = vm if vm is not None else VM()
    target_vm.print_hook = print_hook
    if max_call_depth is not None:
        target_vm.max_call_depth = max_call_depth
    if max_steps is not None:
        target_vm.max_steps = max_steps
    if max_range_size is not None:
        target_vm.max_range_size = max_range_size
    if checker is None:
        initial_bindings = (
            _bindings_from_env(vm.env, vm.constant) if vm is not None else {}
        )
        checker = TypeChecker(initial_bindings, dict(function_signatures or {}))
    else:
        _sync_checker_env(checker, target_vm.env, target_vm.constant)
        if function_signatures is not None:
            for name, signature in function_signatures.items():
                checker.functions.setdefault(name, signature)
    resolved = resolve_source(
        source,
        source_name=source_name,
        base_dir=base_dir,
        known_structs=set(checker.structs),
        known_enums=set(checker.enums),
    )
    program = resolved.program
    output_start = len(target_vm.output)
    try:
        checker.check(program)
        if function_signatures is not None:
            function_signatures.clear()
            function_signatures.update(checker.functions)

        compiler = Compiler(
            checker.expression_types,
            checker.generic_instantiations,
            checker.generic_call_targets,
            generic_declarations=generic_functions,
        )
        compiled = compiler.compile(program)
        if generic_functions is not None:
            generic_functions.clear()
            generic_functions.update(compiler.generic_declarations)
        all_functions = dict(functions or {})
        all_functions.update(compiled.functions)
        if functions is not None:
            functions.clear()
            functions.update(all_functions)

        target_vm.run(CompiledProgram(compiled.instructions, all_functions))
    except DiagnosticError as error:
        resolved.attach_source(error)
        raise
    return "\n".join(format_value(value) for value in target_vm.output[output_start:])


def _format_command(arguments: list[str]) -> int:
    from swarna.compiler.formatter import format_source

    parser = argparse.ArgumentParser(
        prog="swarna fmt",
        description="Format SWARNA source files in place.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report files that would change, and exit with status 1",
    )
    parser.add_argument(
        "paths",
        nargs="+",
        metavar="FILE",
        help="Source files to format, or - to read stdin and write stdout",
    )
    args = parser.parse_args(arguments)

    status = 0
    changed = False
    for raw_path in args.paths:
        if raw_path == "-":
            source = sys.stdin.read()
            source_name = None
            base_dir = None
        else:
            path = Path(raw_path)
            try:
                source = path.read_text(encoding="utf-8-sig")
            except OSError as error:
                print(f"error: {raw_path}: {error}", file=sys.stderr)
                status = 1
                continue
            source_name = str(path)
            base_dir = path.parent

        try:
            formatted = format_source(
                source, source_name=source_name, base_dir=base_dir
            )
        except DiagnosticError as error:
            print(render_diagnostic(source, error), file=sys.stderr)
            status = 1
            continue

        if args.check:
            if formatted != source:
                changed = True
                print(f"would reformat {raw_path}")
            continue
        if raw_path == "-":
            sys.stdout.write(formatted)
        elif formatted != source:
            path.write_text(formatted, encoding="utf-8")

    if status:
        return status
    return 1 if args.check and changed else 0


def _lint_command(arguments: list[str]) -> int:
    from swarna.compiler.linter import lint_source

    parser = argparse.ArgumentParser(
        prog="swarna lint",
        description="Report unused names and unreachable code.",
    )
    parser.add_argument(
        "--deny-warnings",
        action="store_true",
        help="Exit with status 1 when any warning is reported",
    )
    parser.add_argument(
        "paths",
        nargs="+",
        metavar="FILE",
        help="Source files to lint, or - to read stdin",
    )
    args = parser.parse_args(arguments)

    status = 0
    warned = False
    for raw_path in args.paths:
        if raw_path == "-":
            source = sys.stdin.read()
            source_name = None
            base_dir = None
        else:
            path = Path(raw_path)
            try:
                source = path.read_text(encoding="utf-8-sig")
            except OSError as error:
                print(f"error: {raw_path}: {error}", file=sys.stderr)
                status = 1
                continue
            source_name = str(path)
            base_dir = path.parent

        try:
            warnings = lint_source(
                source, source_name=source_name, base_dir=base_dir
            )
        except DiagnosticError as error:
            _print_diagnostics(source, error, source_name=source_name)
            status = 1
            continue

        for warning in warnings:
            warned = True
            text = warning.source if warning.source is not None else source
            print(render_diagnostic(text, warning), file=sys.stderr)

    if status:
        return status
    return 1 if args.deny_warnings and warned else 0


def main(argv: list[str] | None = None) -> int:
    raw_arguments = list(sys.argv[1:] if argv is None else argv)
    if raw_arguments and raw_arguments[0] in ("fmt", "format"):
        return _format_command(raw_arguments[1:])
    if raw_arguments and raw_arguments[0] == "lint":
        return _lint_command(raw_arguments[1:])
    arguments = _expand_aliases(raw_arguments)
    parser = argparse.ArgumentParser(
        prog="swarna",
        description="SWARNA language toolchain",
        epilog=(
            "Subcommand aliases: run, check, repl, lex, parse, bytecode, vm, "
            "version, help. For example, `swarna run main.sw` is the same as "
            "`swarna --run main.sw`. Use `swarna fmt FILE...` to format source "
            "files and `swarna lint FILE...` to report unused names and "
            "unreachable code."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lex", action="store_true", help="Print tokens for the input")
    mode.add_argument("--parse", action="store_true", help="Print AST for the input")
    mode.add_argument("--emit-bytecode", action="store_true", help="Print compiled bytecode for the input")
    mode.add_argument("--run", action="store_true", help="Run the input and print its output")
    mode.add_argument("--vm", action="store_true", help="Run the input on the bytecode VM")
    mode.add_argument("--check", action="store_true", help="Type-check the input without running it")
    mode.add_argument("--lsp", action="store_true", help="Run the SWARNA language server over stdio")
    parser.add_argument(
        "--explain",
        action="store_true",
        help="Expand errors with a plain-language explanation",
    )
    parser.add_argument(
        "--max-call-depth",
        type=_positive_int,
        default=None,
        metavar="N",
        help="Stop after N nested function calls (default: 200)",
    )
    parser.add_argument(
        "--max-steps",
        type=_positive_int,
        default=None,
        metavar="N",
        help="Stop after N evaluation steps (default: unlimited)",
    )
    parser.add_argument(
        "--max-range-size",
        type=_positive_int,
        default=None,
        metavar="N",
        help="Reject range() results longer than N elements (default: 1000000)",
    )
    parser.add_argument(
        "source",
        nargs="?",
        help="Inline source, or a path to a source file (runs by default if the file exists); if omitted, reads stdin or starts REPL",
    )
    args = parser.parse_args(arguments)

    if args.lsp:
        from swarna_lsp.server import serve

        return serve()

    source_name: str | None = None
    base_dir = None
    mode_explicit = bool(
        args.run
        or args.vm
        or args.parse
        or args.emit_bytecode
        or args.lex
        or args.check
    )

    def stream(value) -> None:
        print(format_value(value), flush=True)

    def cli_interpreter() -> Interpreter:
        interpreter = Interpreter()
        interpreter.print_hook = stream
        if args.max_call_depth is not None:
            interpreter.max_call_depth = args.max_call_depth
        if args.max_steps is not None:
            interpreter.max_steps = args.max_steps
        if args.max_range_size is not None:
            interpreter.max_range_size = args.max_range_size
        return interpreter

    def run_streaming(source: str, interpreter: Interpreter) -> str:
        run_source(
            source,
            interpreter,
            source_name=source_name,
            base_dir=base_dir,
            max_steps=args.max_steps,
            max_range_size=args.max_range_size,
        )
        return ""

    def render(source: str, interpreter: Interpreter | None = None) -> str:
        if args.check:
            check_source(source, source_name=source_name, base_dir=base_dir)
            return ""
        if args.vm:
            run_vm_source(
                source,
                stream,
                source_name=source_name,
                base_dir=base_dir,
                max_call_depth=args.max_call_depth,
                max_steps=args.max_steps,
                max_range_size=args.max_range_size,
            )
            return ""
        if args.run:
            run_streaming(source, interpreter or cli_interpreter())
            return ""
        if args.parse:
            return parse_source(source, source_name=source_name, base_dir=base_dir)
        if args.emit_bytecode:
            return emit_bytecode_source(
                source, source_name=source_name, base_dir=base_dir
            )
        return lex_source(source)

    if args.source is not None:
        source = args.source
        candidate = Path(args.source)
        is_file = _is_source_file(args.source)
        if not is_file and _looks_like_path(args.source):
            print(
                f"error: Could not read '{args.source}': file not found",
                file=sys.stderr,
            )
            return 1
        if is_file:
            try:
                source = candidate.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                print(
                    f"error: Could not read '{args.source}' as UTF-8 text",
                    file=sys.stderr,
                )
                return 1
            except OSError as e:
                print(f"error: Could not read '{args.source}': {e}", file=sys.stderr)
                return 1
            source_name = str(candidate)
            base_dir = candidate.parent

        run_file = is_file and not mode_explicit
        interpreter = cli_interpreter()
        try:
            output = run_streaming(source, interpreter) if run_file else render(source, interpreter)
        except DiagnosticError as e:
            _print_diagnostics(
                source, e, source_name=source_name, explain=args.explain
            )
            return 1
        except SyntaxError as e:
            prefix = f"{source_name}: " if source_name else ""
            print(f"error: {prefix}{e}", file=sys.stderr)
            return 1
        except (NameError, TypeError, ZeroDivisionError, RuntimeError, ValueError, OverflowError) as e:
            prefix = f"{source_name}: " if source_name else ""
            print(f"error: {prefix}{e}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("interrupted", file=sys.stderr)
            return 130
        if output:
            print(output)
        return 0

    if not sys.stdin.isatty():
        source = sys.stdin.read()
        try:
            output = render(source, cli_interpreter())
        except DiagnosticError as e:
            _print_diagnostics(source, e, explain=args.explain)
            return 1
        except SyntaxError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        except (NameError, TypeError, ZeroDivisionError, RuntimeError, ValueError, OverflowError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("interrupted", file=sys.stderr)
            return 130
        if output:
            print(output)
        return 0

    if args.check:
        print(
            "error: check requires a source file or inline source",
            file=sys.stderr,
        )
        return 2

    interpreter = cli_interpreter()
    function_signatures: dict[str, FunctionSignature] = {}
    interpreter_checker = TypeChecker()
    vm = VM()
    if args.max_call_depth is not None:
        vm.max_call_depth = args.max_call_depth
    if args.max_steps is not None:
        vm.max_steps = args.max_steps
    if args.max_range_size is not None:
        vm.max_range_size = args.max_range_size
    vm_functions: dict[str, FunctionInfo] = {}
    vm_signatures: dict[str, FunctionSignature] = {}
    vm_checker = TypeChecker()
    vm_generic_functions: dict[str, GenericFunctionTemplate] = {}
    explain = args.explain
    print(
        "SWARNA (minimal) — enter a line, :lex/:parse/:bytecode/:run/:vm prefixes optional, "
        ":explain toggles full explanations, :q to quit"
    )
    while True:
        try:
            line = input("swarna> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line.strip() in {":q", ":quit", ":exit"}:
            return 0
        if not line.strip():
            continue
        if line.strip() == ":explain":
            explain = not explain
            print(f"explanations {'on' if explain else 'off'}")
            continue
        action = "vm" if args.vm else "run" if args.run else "parse" if args.parse else "bytecode" if args.emit_bytecode else "lex"
        source = line
        if line.startswith(":parse "):
            action, source = "parse", line[7:]
        elif line.startswith(":bytecode "):
            action, source = "bytecode", line[10:]
        elif line.startswith(":run "):
            action, source = "run", line[5:]
        elif line.startswith(":vm "):
            action, source = "vm", line[4:]
        elif line.startswith(":lex "):
            action, source = "lex", line[5:]
        try:
            if action != "lex":
                reject_imports(source)
            if action == "parse":
                print(parse_source(source))
            elif action == "bytecode":
                print(emit_bytecode_source(source))
            elif action == "run":
                run_source(
                    source,
                    interpreter,
                    function_signatures,
                    checker=interpreter_checker,
                )
            elif action == "vm":
                run_vm_source(
                    source,
                    stream,
                    vm,
                    vm_functions,
                    vm_signatures,
                    checker=vm_checker,
                    generic_functions=vm_generic_functions,
                )
            else:
                print(lex_source(source))
        except DiagnosticError as e:
            _print_diagnostics(source, e, explain=explain)
        except SyntaxError as e:
            print(f"error: {e}", file=sys.stderr)
        except (NameError, TypeError, ZeroDivisionError, RuntimeError, ValueError, OverflowError) as e:
            print(f"error: {e}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\ninterrupted", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
