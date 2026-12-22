from __future__ import annotations

import math
import operator
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Callable

from swarna.compiler.bytecode.instructions import Instruction, Op
from swarna.compiler.bytecode.program import CompiledProgram, FunctionInfo
from swarna.compiler.diagnostics import SwarnaNameError, SwarnaRuntimeError, SwarnaTypeError, SwarnaZeroDivisionError, display_name
from swarna.compiler.limits import (
    DEFAULT_MAX_RANGE_SIZE,
    limit_from_env,
)
from swarna.runtime.builtins import call_builtin
from swarna.runtime.collections import MISSING, call_collection_method
from swarna.runtime.csv import read_csv_data
from swarna.runtime.files import read_text_file
from swarna.compiler.values import (
    MAP_MUTATION_HINT,
    MAP_MUTATION_MESSAGE,
    UNIT,
    Cell,
    Value,
    annotation_has_float,
    append_value,
    arithmetic_overflow,
    coerce_to_annotation,
    format_literal,
    first_value,
    format_value,
    int_to_float,
    last_value,
    range_value,
    require_finite_float,
    slice_value,
    struct_get,
    struct_with_field,
    sum_value,
    runtime_type_name,
    value_type_name,
    EnumValue,
    FunctionValue,
    StructValue,
    require_enum,
)


@dataclass
class ForFrame:
    name: str
    iterator: Iterator[Value]
    had_previous: bool
    previous_value: Value | None
    previous_constant: bool


@dataclass
class MatchFrame:
    name: str
    had_previous: bool
    previous_value: Value | None
    previous_constant: bool


@dataclass
class TryHandler:
    target: int
    catch_end: int
    stack_depth: int
    iterator_depth: int


@dataclass
class CatchScope:
    saved_env: dict[str, Value]
    saved_constant: set[str]
    start: int
    end: int


class VM:
    def __init__(
        self,
        max_steps: int | None = None,
        max_range_size: int | None = None,
    ) -> None:
        self.stack: list[Value] = []
        self.env: dict[str, Value] = {}
        self.constant: set[str] = set()
        self.output: list[Value] = []
        self.print_hook: Callable[[Value], None] | None = None
        self.global_env: dict[str, Value] = self.env
        self.global_constant: set[str] = self.constant
        self.functions: dict[str, FunctionInfo] = {}
        self.coercion_functions: set[str] = set()
        self.iterators: list[ForFrame] = []
        self.handlers: list[TryHandler] = []
        self.catch_scopes: list[CatchScope] = []
        self.match_frames: list[MatchFrame] = []
        self.call_depth = 0
        self.max_call_depth = 200
        self.max_steps = (
            max_steps
            if max_steps is not None
            else limit_from_env("SWARNA_MAX_STEPS")
        )
        if max_range_size is None:
            max_range_size = limit_from_env("SWARNA_MAX_RANGE_SIZE")
        self.max_range_size = (
            max_range_size
            if max_range_size is not None
            else DEFAULT_MAX_RANGE_SIZE
        )
        self.steps = 0

    def _pop(self, ins: Instruction) -> Value:
        try:
            return self.stack.pop()
        except IndexError:
            raise SwarnaRuntimeError(
                f"Stack underflow on {ins.op.name}",
                ins.span,
                hint="The bytecode compiler produced an invalid stack operation.",
            ) from None

    @staticmethod
    def _set_struct_path(
        struct: Value,
        path: tuple[str, ...],
        value: Value,
        span=None,
    ) -> StructValue:
        """Return a copy of a struct with a nested field replaced."""

        def rebuild(current: Value, index: int) -> StructValue:
            name = path[index]
            if index == len(path) - 1:
                return struct_with_field(current, name, value, span)
            nested = struct_get(current, name, span)
            return struct_with_field(current, name, rebuild(nested, index + 1), span)

        return rebuild(struct, 0)

    def _restore_for_frame(self, frame: ForFrame) -> None:
        if frame.had_previous:
            self.env[frame.name] = frame.previous_value
            if frame.previous_constant:
                self.constant.add(frame.name)
            else:
                self.constant.discard(frame.name)
        else:
            self.env.pop(frame.name, None)
            self.constant.discard(frame.name)

    def _cleanup_iterators(self, depth: int) -> None:
        while len(self.iterators) > depth:
            self._restore_for_frame(self.iterators.pop())

    def _restore_match_frame(self, frame: MatchFrame) -> None:
        if frame.had_previous:
            self.env[frame.name] = frame.previous_value
            if frame.previous_constant:
                self.constant.add(frame.name)
            else:
                self.constant.discard(frame.name)
        else:
            self.env.pop(frame.name, None)
            self.constant.discard(frame.name)

    def _cleanup_match_frames(self, depth: int) -> None:
        while len(self.match_frames) > depth:
            self._restore_match_frame(self.match_frames.pop())

    def _binary(self, ins: Instruction, operation: Callable[[Any, Any], Any]) -> None:
        stack = self.stack
        try:
            b = stack.pop()
            a = stack.pop()
        except IndexError:
            raise SwarnaRuntimeError(
                f"Stack underflow on {ins.op.name}",
                ins.span,
                hint="The bytecode compiler produced an invalid stack operation.",
            ) from None
        try:
            result = operation(a, b)
        except SwarnaTypeError:
            raise
        except OverflowError:
            arithmetic_overflow(ins.span)
        except TypeError as e:
            raise SwarnaTypeError(
                str(e),
                ins.span,
                hint="The operands have incompatible types.",
                category="type-mismatch",
            ) from e
        if ins.op in (Op.ADD, Op.SUB, Op.MUL, Op.MOD):
            result = require_finite_float(result, ins.span)
        stack.append(result)

    def run(self, program: CompiledProgram | list[Instruction]) -> dict[str, Value]:
        if isinstance(program, list):
            program = CompiledProgram(tuple(program))
        self.global_env = self.env
        self.global_constant = self.constant
        self.stack = []
        self.functions = program.functions
        self.coercion_functions = {
            name
            for name, function in program.functions.items()
            if any(
                annotation is not None and annotation_has_float(annotation)
                for annotation in function.parameter_annotations
            )
        }
        self.iterators = []
        self.handlers = []
        self.catch_scopes = []
        self.match_frames = []
        self.call_depth = 0
        self.steps = 0
        try:
            self._execute(program.instructions, allow_return=False)
        finally:
            self._cleanup_iterators(0)
            self._cleanup_match_frames(0)
            self.handlers = []
            self.catch_scopes = []
        return {
            name: (value.value if isinstance(value, Cell) else value)
            for name, value in self.env.items()
        }

    def _read_binding(self, name: str) -> Value:
        """Read a binding, unwrapping captured cells."""

        value = self.env[name]
        if isinstance(value, Cell):
            return value.value
        return value

    def _store_binding(self, name: str, value: Value) -> None:
        """Write a binding, updating captured cells in place."""

        binding = self.env[name]
        if isinstance(binding, Cell):
            binding.value = value
        else:
            self.env[name] = value

    def _discard_catch_scopes(self, ip: int, handler_target: int | None) -> None:
        """Restore environments of catch blocks an error is leaving.

        A catch scope is kept when the error is being handled inside it; it is
        discarded when the handler lies outside its instruction range.
        """
        while self.catch_scopes:
            scope = self.catch_scopes[-1]
            if not (scope.start <= ip <= scope.end):
                break
            if handler_target is not None and scope.start <= handler_target <= scope.end:
                break
            self.catch_scopes.pop()
            self.env = scope.saved_env
            self.constant = scope.saved_constant

    def _unwind_to_handler(self, message: str) -> int:
        handler = self.handlers.pop()
        self.stack = self.stack[: handler.stack_depth]
        self._cleanup_iterators(handler.iterator_depth)
        self.catch_scopes.append(
            CatchScope(
                saved_env=self.env,
                saved_constant=self.constant,
                start=handler.target,
                end=handler.catch_end,
            )
        )
        self.env = dict(self.env)
        self.constant = set(self.constant)
        self.stack.append(message)
        return handler.target

    def _execute(self, instructions: tuple[Instruction, ...], *, allow_return: bool) -> Value | None:
        ip = 0
        code_size = len(instructions)
        call = self._call
        binary = self._binary
        pop = self._pop
        jump = self._jump_target
        while ip < code_size:
            ins = instructions[ip]
            ip += 1
            if self.max_steps is not None:
                self.steps += 1
                if self.steps > self.max_steps:
                    raise SwarnaRuntimeError(
                        f"Execution step limit of {self.max_steps} exceeded",
                        ins.span,
                        hint=(
                            "Raise the limit with --max-steps or "
                            "SWARNA_MAX_STEPS if the program should run longer."
                        ),
                        category="runtime-limit",
                    )
            try:
                op = ins.op
                if op == Op.CALL:
                    call(ins)
                    continue
                if op == Op.SUB:
                    binary(ins, operator.sub)
                    continue
                if op == Op.ADD:
                    binary(ins, operator.add)
                    continue
                if op == Op.JUMP_IF_FALSE:
                    condition = pop(ins)
                    if not bool(condition):
                        ip = jump(ins, code_size)
                    continue
                if op == Op.LT:
                    binary(ins, operator.lt)
                    continue
                if op == Op.RETURN:
                    if not allow_return:
                        raise SwarnaRuntimeError(
                            "RETURN outside a function",
                            ins.span,
                            hint="The bytecode compiler produced an invalid return.",
                        )
                    return pop(ins)
                if ins.op == Op.CONST:
                    self.stack.append(ins.arg)
                elif ins.op == Op.LOAD_NAME:
                    name = ins.arg
                    if name not in self.env:
                        if name in self.functions:
                            raise SwarnaNameError(
                                f"Function '{name}' must be called",
                                ins.span,
                                hint="Add parentheses and arguments, or bind the result to a name.",
                            )
                        raise SwarnaNameError(
                            f"Undefined name '{name}'",
                            ins.span,
                            hint="Declare it first with `let name = value` or `const name = value`.",
                            category="undefined-name",
                        )
                    self.stack.append(self._read_binding(name))
                elif ins.op == Op.STORE_NAME:
                    value = self._pop(ins)
                    name = ins.arg
                    if name not in self.env:
                        if name in self.functions:
                            raise SwarnaNameError(
                                f"Cannot assign to function '{name}'",
                                ins.span,
                                hint="Call the function and assign its result to a variable.",
                            )
                        raise SwarnaNameError(
                            f"Undefined name '{name}'",
                            ins.span,
                            hint="Declare it first with `let name = value` or `const name = value`.",
                            category="undefined-name",
                        )
                    if name in self.constant:
                        raise SwarnaRuntimeError(
                            f"Cannot assign to const binding '{name}'",
                            ins.span,
                            hint="Change the binding to `let` if it needs to be reassigned.",
                        )
                    self._store_binding(name, value)
                elif ins.op == Op.DECLARE_NAME:
                    self.env[ins.arg] = self._pop(ins)
                    self.constant.discard(ins.arg)
                elif ins.op == Op.STORE_CONST:
                    self.env[ins.arg] = self._pop(ins)
                    self.constant.add(ins.arg)
                elif ins.op == Op.COERCE:
                    self.stack.append(
                        coerce_to_annotation(self._pop(ins), ins.arg, ins.span)
                    )
                elif ins.op == Op.DUP:
                    if not self.stack:
                        raise SwarnaRuntimeError(
                            "Stack underflow on DUP",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    self.stack.append(self.stack[-1])
                elif ins.op == Op.MUL:
                    self._binary(ins, operator.mul)
                elif ins.op == Op.DIV:
                    b = self._pop(ins)
                    a = self._pop(ins)
                    if b == 0:
                        raise SwarnaZeroDivisionError(
                            "division by zero",
                            ins.span,
                            hint="The divisor must be non-zero.",
                        )
                    try:
                        result = a / b
                    except OverflowError:
                        arithmetic_overflow(ins.span)
                    except TypeError as e:
                        raise SwarnaTypeError(
                            str(e),
                            ins.span,
                            hint="The operands have incompatible types.",
                            category="type-mismatch",
                        ) from e
                    self.stack.append(require_finite_float(result, ins.span))
                elif ins.op == Op.IDIV:
                    b = self._pop(ins)
                    a = self._pop(ins)
                    if type(a) is not int or type(b) is not int:
                        raise SwarnaTypeError(
                            "'//' requires Int operands",
                            ins.span,
                            hint="Use `/` for true division or convert the operands to Int.",
                            category="type-mismatch",
                        )
                    if b == 0:
                        raise SwarnaZeroDivisionError(
                            "integer division by zero",
                            ins.span,
                            hint="The divisor must be non-zero.",
                        )
                    self.stack.append(a // b)
                elif ins.op == Op.MOD:
                    b = self._pop(ins)
                    a = self._pop(ins)
                    if b == 0:
                        raise SwarnaZeroDivisionError(
                            "modulo by zero",
                            ins.span,
                            hint="The divisor must be non-zero.",
                        )
                    try:
                        result = a % b
                    except OverflowError:
                        arithmetic_overflow(ins.span)
                    except TypeError as e:
                        raise SwarnaTypeError(
                            str(e),
                            ins.span,
                            hint="The operands have incompatible types.",
                            category="type-mismatch",
                        ) from e
                    self.stack.append(require_finite_float(result, ins.span))
                elif ins.op == Op.NEG:
                    value = self._pop(ins)
                    try:
                        self.stack.append(-value)
                    except TypeError as e:
                        raise SwarnaTypeError(
                            str(e),
                            ins.span,
                            hint="Unary `-` requires a number.",
                        ) from e
                elif ins.op == Op.NOT:
                    self.stack.append(not bool(self._pop(ins)))
                elif ins.op == Op.BOOL:
                    if not self.stack:
                        raise SwarnaRuntimeError(
                            "Stack underflow on BOOL",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    self.stack[-1] = bool(self.stack[-1])
                elif ins.op == Op.EQ:
                    self._binary(ins, operator.eq)
                elif ins.op == Op.NEQ:
                    self._binary(ins, operator.ne)
                elif ins.op == Op.LTE:
                    self._binary(ins, operator.le)
                elif ins.op == Op.GT:
                    self._binary(ins, operator.gt)
                elif ins.op == Op.GTE:
                    self._binary(ins, operator.ge)
                elif ins.op == Op.JOIN_PRINT:
                    count = ins.arg
                    if not isinstance(count, int) or count < 2 or len(self.stack) < count:
                        raise SwarnaRuntimeError(
                            "Invalid JOIN_PRINT instruction",
                            ins.span,
                            hint="The bytecode compiler produced an invalid print operation.",
                        )
                    values = [self._pop(ins) for _ in range(count)]
                    values.reverse()
                    self.stack.append(", ".join(format_value(value) for value in values))
                elif ins.op == Op.PRINT:
                    value = self._pop(ins)
                    self.output.append(value)
                    if self.print_hook is not None:
                        self.print_hook(value)
                elif ins.op == Op.PRINT_EXPR:
                    value = self._pop(ins)
                    self.output.append(value)
                    if self.print_hook is not None:
                        self.print_hook(value)
                    self.stack.append(UNIT)
                elif ins.op == Op.JUMP:
                    ip = self._jump_target(ins, code_size)
                elif ins.op == Op.POP:
                    self._pop(ins)
                elif ins.op == Op.BUILD_LIST:
                    count = ins.arg
                    if not isinstance(count, int) or count < 0:
                        raise SwarnaRuntimeError(
                            "Invalid BUILD_LIST count",
                            ins.span,
                            hint="The bytecode compiler produced an invalid list instruction.",
                        )
                    if len(self.stack) < count:
                        raise SwarnaRuntimeError(
                            "Stack underflow on BUILD_LIST",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    elements = [self._pop(ins) for _ in range(count)]
                    elements.reverse()
                    self.stack.append(elements)
                elif ins.op == Op.BUILD_MAP:
                    count = ins.arg
                    if not isinstance(count, int) or count < 0:
                        raise SwarnaRuntimeError(
                            "Invalid BUILD_MAP count",
                            ins.span,
                            hint="The bytecode compiler produced an invalid map instruction.",
                        )
                    if len(self.stack) < count * 2:
                        raise SwarnaRuntimeError(
                            "Stack underflow on BUILD_MAP",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    items = [self._pop(ins) for _ in range(count * 2)]
                    items.reverse()
                    result: dict[Value, Value] = {}
                    for offset in range(0, count * 2, 2):
                        key, value = items[offset], items[offset + 1]
                        try:
                            hash(key)
                        except TypeError:
                            raise SwarnaTypeError(
                                f"Map keys must be Int, Float, String, or Bool, "
                                f"got {value_type_name(key)}",
                                ins.span,
                                hint="Use a scalar key.",
                            ) from None
                        result[key] = value
                    self.stack.append(result)
                elif ins.op == Op.SLICE:
                    end = self._pop(ins)
                    start = self._pop(ins)
                    collection = self._pop(ins)
                    self.stack.append(slice_value(collection, start, end, ins.span))
                elif ins.op == Op.INDEX:
                    index = self._pop(ins)
                    collection = self._pop(ins)
                    if isinstance(collection, dict):
                        try:
                            self.stack.append(collection[index])
                        except KeyError:
                            raise SwarnaRuntimeError(
                                f"Key {format_literal(index)} is not in the map",
                                ins.span,
                                hint="Check the key, or use a key that exists.",
                            ) from None
                        except TypeError:
                            raise SwarnaTypeError(
                                f"Map keys must be Int, Float, String, or Bool, "
                                f"got {value_type_name(index)}",
                                ins.span,
                                hint="Use a scalar key.",
                            ) from None
                    elif isinstance(collection, str):
                        if type(index) is not int:
                            raise SwarnaTypeError(
                                "String index must be Int",
                                ins.span,
                                hint="Use an integer index, such as `text[0]`.",
                            )
                        try:
                            self.stack.append(collection[index])
                        except IndexError:
                            raise SwarnaRuntimeError(
                                f"Index {index} is out of range for a string of length {len(collection)}",
                                ins.span,
                                hint="Use an index from 0 to len(text) - 1, or a negative index from -len(text) to -1.",
                            ) from None
                    elif isinstance(collection, list):
                        if type(index) is not int:
                            raise SwarnaTypeError(
                                "List index must be Int",
                                ins.span,
                                hint="Use an integer index, such as `values[0]`.",
                            )
                        try:
                            self.stack.append(collection[index])
                        except IndexError:
                            raise SwarnaRuntimeError(
                                f"Index {index} is out of range for a list of length {len(collection)}",
                                ins.span,
                                hint="Use an index from 0 to len(list) - 1, or a negative index from -len(list) to -1.",
                            ) from None
                    else:
                        raise SwarnaTypeError(
                            f"Cannot index {value_type_name(collection)}",
                            ins.span,
                            hint="Only lists, maps, and strings can be indexed.",
                        )
                elif ins.op == Op.STORE_INDEX:
                    value = self._pop(ins)
                    index = self._pop(ins)
                    collection = self._pop(ins)
                    name = ins.arg
                    if name in self.functions:
                        raise SwarnaNameError(
                            f"Cannot assign to function '{name}'",
                            ins.span,
                            hint="Call the function and assign its result to a variable.",
                        )
                    if name not in self.env:
                        raise SwarnaNameError(
                            f"Undefined name '{name}'",
                            ins.span,
                            hint="Declare it first with `let name = value` or `const name = value`.",
                            category="undefined-name",
                        )
                    if name in self.constant:
                        raise SwarnaRuntimeError(
                            f"Cannot assign to const binding '{name}'",
                            ins.span,
                            hint="Change the binding to `let` if it needs to be reassigned.",
                        )
                    if isinstance(collection, list):
                        if type(index) is not int:
                            raise SwarnaTypeError(
                                "List index must be Int",
                                ins.span,
                                hint="Use an Int index, such as `values[0]`.",
                            )
                        try:
                            collection[index] = value
                        except IndexError:
                            raise SwarnaRuntimeError(
                                f"Index {index} is out of range for a list of length {len(collection)}",
                                ins.span,
                                hint="Use an index within the list's bounds.",
                            ) from None
                        continue
                    if not isinstance(collection, dict):
                        raise SwarnaTypeError(
                            f"Cannot assign to {value_type_name(collection)}",
                            ins.span,
                            hint="Only maps support index assignment.",
                        )
                    try:
                        collection[index] = value
                    except TypeError:
                        raise SwarnaTypeError(
                            f"Map keys must be Int, Float, String, or Bool, "
                            f"got {value_type_name(index)}",
                            ins.span,
                            hint="Use a scalar key.",
                        ) from None
                elif ins.op == Op.STRUCT_NEW:
                    name, field_names, *rest = ins.arg
                    type_arguments = rest[0] if rest else ()
                    values = [self._pop(ins) for _ in field_names]
                    values.reverse()
                    self.stack.append(
                        StructValue(
                            name,
                            dict(zip(field_names, values)),
                            tuple(type_arguments),
                        )
                    )
                elif ins.op == Op.STRUCT_GET:
                    struct = self._pop(ins)
                    self.stack.append(struct_get(struct, ins.arg, ins.span))
                elif ins.op == Op.STRUCT_SET:
                    value = self._pop(ins)
                    root_value = self._pop(ins)
                    name, path = ins.arg
                    if name not in self.env:
                        raise SwarnaNameError(
                            f"Undefined name '{name}'",
                            ins.span,
                            hint="Declare the struct binding first.",
                            category="undefined-name",
                        )
                    if name in self.constant:
                        raise SwarnaRuntimeError(
                            f"Cannot assign to field of const binding '{name}'",
                            ins.span,
                            hint="Change the binding to `let` if the field needs to change.",
                        )
                    self._store_binding(
                        name, self._set_struct_path(root_value, path, value, ins.span)
                    )
                elif ins.op == Op.ENUM_NEW:
                    enum_name, variant, has_payload = ins.arg
                    payload = self._pop(ins) if has_payload else None
                    self.stack.append(EnumValue(enum_name, variant, payload))
                elif ins.op == Op.ENUM_TAG:
                    enum_value = require_enum(self._pop(ins), ins.span)
                    self.stack.append(enum_value.variant)
                elif ins.op == Op.ENUM_PAYLOAD:
                    enum_value = require_enum(self._pop(ins), ins.span)
                    self.stack.append(
                        enum_value.payload if enum_value.payload is not None else UNIT
                    )
                elif ins.op == Op.ENUM_MATCH_FAIL:
                    self._pop(ins)
                    raise SwarnaRuntimeError(
                        "No match arm handled this enum variant",
                        ins.span,
                        hint="Handle every variant or add a `_` arm.",
                        category="non-exhaustive-match",
                    )
                elif ins.op == Op.BIND_NAME:
                    value = self._pop(ins)
                    name = ins.arg
                    self.match_frames.append(
                        MatchFrame(
                            name=name,
                            had_previous=name in self.env,
                            previous_value=self.env.get(name),
                            previous_constant=name in self.constant,
                        )
                    )
                    self.env[name] = value
                    self.constant.discard(name)
                elif ins.op == Op.UNBIND_NAME:
                    if not self.match_frames:
                        raise SwarnaRuntimeError(
                            "Stack underflow on UNBIND_NAME",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    self._restore_match_frame(self.match_frames.pop())
                elif ins.op == Op.MAP_GET:
                    default = self._pop(ins)
                    key = self._pop(ins)
                    collection = self._pop(ins)
                    if not isinstance(collection, dict):
                        raise SwarnaTypeError(
                            f"`get` expects a Map, got {value_type_name(collection)}",
                            ins.span,
                            hint="Pass a map as the first argument.",
                        )
                    try:
                        if key in collection:
                            self.stack.append(collection[key])
                        else:
                            self.stack.append(default)
                    except TypeError:
                        raise SwarnaTypeError(
                            f"Map keys must be Int, Float, String, or Bool, "
                            f"got {value_type_name(key)}",
                            ins.span,
                            hint="Use a scalar key.",
                        ) from None
                elif ins.op == Op.LEN:
                    value = self._pop(ins)
                    if isinstance(value, (list, dict, str)):
                        self.stack.append(len(value))
                    else:
                        raise SwarnaTypeError(
                            f"`len` expects a List, Map, or String, got {value_type_name(value)}",
                            ins.span,
                            hint="Pass a list, map, or string to `len`.",
                        )
                elif ins.op == Op.BUILTIN:
                    name, argc = ins.arg
                    arguments = [self._pop(ins) for _ in range(argc)]
                    arguments.reverse()
                    self.stack.append(call_builtin(name, arguments, ins.span))
                elif ins.op == Op.READ_FILE:
                    path = self._pop(ins)
                    if type(path) is not str:
                        raise SwarnaTypeError(
                            f"`read_file` expects a String path, got {value_type_name(path)}",
                            ins.span,
                            hint='Pass a file path as a string, such as `read_file("notes.txt")`.',
                        )
                    self.stack.append(read_text_file(path, ins.span))
                elif ins.op == Op.READ_CSV:
                    path = self._pop(ins)
                    if type(path) is not str:
                        raise SwarnaTypeError(
                            f"`read_csv` expects a String path, got {value_type_name(path)}",
                            ins.span,
                            hint='Pass a file path as a string, such as `read_csv("scores.csv", ...)`.',
                        )
                    schema = ins.arg
                    if not isinstance(schema, tuple):
                        raise SwarnaRuntimeError(
                            "Invalid READ_CSV schema",
                            ins.span,
                            hint="The bytecode compiler produced an invalid CSV instruction.",
                        )
                    text = read_text_file(path, ins.span)
                    self.stack.append(read_csv_data(text, path, schema))
                elif ins.op == Op.RANGE:
                    arg_count = ins.arg
                    if arg_count not in (1, 2, 3):
                        raise SwarnaRuntimeError(
                            "Invalid RANGE argument count",
                            ins.span,
                            hint="The bytecode compiler produced an invalid range instruction.",
                        )
                    if len(self.stack) < arg_count:
                        raise SwarnaRuntimeError(
                            "Stack underflow on RANGE",
                            ins.span,
                            hint="The bytecode compiler produced an invalid stack operation.",
                        )
                    values = [self._pop(ins) for _ in range(arg_count)]
                    values.reverse()
                    for value in values:
                        if type(value) is not int:
                            raise SwarnaTypeError(
                                f"`range` arguments must be Int, got {value_type_name(value)}",
                                ins.span,
                                hint="Use Int values for range bounds and step.",
                                category="type-mismatch",
                            )
                    if arg_count == 1:
                        start, stop, step = 0, values[0], 1
                    elif arg_count == 2:
                        start, stop, step = values[0], values[1], 1
                    else:
                        start, stop, step = values[0], values[1], values[2]
                    if step == 0:
                        raise SwarnaRuntimeError(
                            "`range` step must not be 0",
                            ins.span,
                            hint="Use a non-zero step, such as `1` or `-1`.",
                        )
                    self.stack.append(
                        range_value(
                            start,
                            stop,
                            step,
                            self.max_range_size,
                            ins.span,
                        )
                    )
                elif ins.op == Op.INPUT:
                    line = sys.stdin.readline()
                    if line == "":
                        raise SwarnaRuntimeError(
                            "No input available",
                            ins.span,
                            hint="Provide input on stdin when using `input()`.",
                        )
                    self.stack.append(line.rstrip("\r\n"))
                elif ins.op == Op.TO_INT:
                    value = self._pop(ins)
                    if type(value) is bool:
                        self.stack.append(1 if value else 0)
                    elif type(value) is int:
                        self.stack.append(value)
                    elif type(value) is float:
                        if not math.isfinite(value):
                            raise SwarnaRuntimeError(
                                f"Cannot convert non-finite Float {format_literal(value)} to Int",
                                ins.span,
                                hint="Convert only finite Float values to Int.",
                                category="type-mismatch",
                            )
                        self.stack.append(int(value))
                    elif type(value) is str:
                        text = value.strip()
                        try:
                            self.stack.append(int(text))
                        except ValueError:
                            raise SwarnaRuntimeError(
                                f"Cannot convert String {format_literal(value)} to Int",
                                ins.span,
                                hint='Use an explicit whole-number string such as "42" (decimal integer form).',
                                category="type-mismatch",
                            ) from None
                    else:
                        raise SwarnaTypeError(
                            f"Cannot convert {value_type_name(value)} to Int",
                            ins.span,
                            hint="Use `int(...)` with an Int, Float, Bool, or whole-number String.",
                            category="type-mismatch",
                        )
                elif ins.op == Op.TO_FLOAT:
                    value = self._pop(ins)
                    if type(value) is bool:
                        result = 1.0 if value else 0.0
                    elif type(value) is int:
                        result = int_to_float(value, ins.span)
                    elif type(value) is float:
                        result = value
                    elif type(value) is str:
                        text = value.strip()
                        try:
                            result = float(text)
                        except ValueError:
                            raise SwarnaRuntimeError(
                                f"Cannot convert String {format_literal(value)} to Float",
                                ins.span,
                                hint='Use a finite numeric string such as "3.14" or "1e3", or convert explicitly with the appropriate form.',
                                category="type-mismatch",
                            ) from None
                    else:
                        raise SwarnaTypeError(
                            f"Cannot convert {value_type_name(value)} to Float",
                            ins.span,
                            hint="Use `float(...)` with an Int, Float, Bool, or numeric String.",
                            category="type-mismatch",
                        )
                    if not math.isfinite(result):
                        raise SwarnaRuntimeError(
                            f"Cannot convert {value_type_name(value)} {format_literal(value)} to a finite Float",
                            ins.span,
                            hint="SWARNA `Float` values must be finite. Use a finite numeric value.",
                            category="type-mismatch",
                        )
                    self.stack.append(result)
                elif ins.op == Op.TO_STR:
                    value = self._pop(ins)
                    self.stack.append(format_value(value))
                elif ins.op in (Op.UPPER, Op.LOWER):
                    value = self._pop(ins)
                    if type(value) is not str:
                        raise SwarnaTypeError(
                            f"String function expects a String, got {value_type_name(value)}",
                            ins.span,
                            hint="Pass a String value.",
                            category="type-mismatch",
                        )
                    self.stack.append(value.upper() if ins.op == Op.UPPER else value.lower())
                elif ins.op == Op.CONTAINS:
                    part = self._pop(ins)
                    text = self._pop(ins)
                    if type(text) is not str or type(part) is not str:
                        raise SwarnaTypeError(
                            "Function 'contains' expects String arguments",
                            ins.span,
                            hint="Pass two String values to `contains`.",
                            category="type-mismatch",
                        )
                    self.stack.append(part in text)
                elif ins.op == Op.SPLIT:
                    separator = self._pop(ins)
                    text = self._pop(ins)
                    if type(text) is not str or type(separator) is not str:
                        raise SwarnaTypeError(
                            "Function 'split' expects String arguments",
                            ins.span,
                            hint="Pass two String values to `split`.",
                            category="type-mismatch",
                        )
                    if separator == "":
                        raise SwarnaRuntimeError(
                            "Function 'split' separator cannot be empty",
                            ins.span,
                            hint="Pass a non-empty separator, such as \",\".",
                        )
                    self.stack.append(text.split(separator))
                elif ins.op == Op.APPEND:
                    value = self._pop(ins)
                    collection = self._pop(ins)
                    self.stack.append(append_value(collection, value, ins.span))
                elif ins.op in (Op.FIRST, Op.LAST):
                    collection = self._pop(ins)
                    helper = first_value if ins.op == Op.FIRST else last_value
                    self.stack.append(helper(collection, ins.span))
                elif ins.op == Op.SUM:
                    collection = self._pop(ins)
                    self.stack.append(sum_value(collection, ins.span))
                elif ins.op == Op.ITER_START:
                    iterable = self._pop(ins)
                    if not isinstance(iterable, (list, dict, str)):
                        raise SwarnaTypeError(
                            f"`for` expects a List, Map, or String, got {value_type_name(iterable)}",
                            ins.span,
                            hint="Use a list, map, or string after `in`.",
                        )
                    name = ins.arg
                    if not isinstance(name, str):
                        raise SwarnaRuntimeError(
                            "Invalid ITER_START name",
                            ins.span,
                            hint="The bytecode compiler produced an invalid for loop.",
                        )
                    self.iterators.append(
                        ForFrame(
                            name=name,
                            iterator=iter(iterable),
                            had_previous=name in self.env,
                            previous_value=self.env.get(name),
                            previous_constant=name in self.constant,
                        )
                    )
                elif ins.op == Op.ITER_NEXT:
                    if not self.iterators:
                        raise SwarnaRuntimeError(
                            "ITER_NEXT without ITER_START",
                            ins.span,
                            hint="The bytecode compiler produced an invalid for loop.",
                        )
                    frame = self.iterators[-1]
                    try:
                        item = next(frame.iterator)
                    except StopIteration:
                        self.iterators.pop()
                        self._restore_for_frame(frame)
                        ip = self._jump_target(ins, code_size)
                    except RuntimeError as error:
                        if "dictionary changed size during iteration" not in str(error):
                            raise
                        raise SwarnaRuntimeError(
                            MAP_MUTATION_MESSAGE,
                            ins.span,
                            hint=MAP_MUTATION_HINT,
                        ) from None
                    else:
                        self.env[frame.name] = item
                        self.constant.discard(frame.name)
                elif ins.op == Op.ITER_END:
                    if not self.iterators:
                        raise SwarnaRuntimeError(
                            "ITER_END without ITER_START",
                            ins.span,
                            hint="The bytecode compiler produced an invalid for loop.",
                        )
                    self._restore_for_frame(self.iterators.pop())
                elif ins.op == Op.THROW:
                    value = self._pop(ins)
                    if type(value) is not str:
                        raise SwarnaTypeError(
                            f"`throw` expects a String message, got {value_type_name(value)}",
                            ins.span,
                            hint='Throw a string message, for example `throw "something went wrong"`.',
                        )
                    raise SwarnaRuntimeError(value, ins.span)
                elif ins.op == Op.SETUP_TRY:
                    target, catch_end = self._try_targets(ins, code_size)
                    self.handlers.append(
                        TryHandler(
                            target=target,
                            catch_end=catch_end,
                            stack_depth=len(self.stack),
                            iterator_depth=len(self.iterators),
                        )
                    )
                elif ins.op == Op.POP_TRY:
                    if self.handlers:
                        self.handlers.pop()
                elif ins.op == Op.END_CATCH:
                    if self.catch_scopes:
                        scope = self.catch_scopes.pop()
                        self.env = scope.saved_env
                        self.constant = scope.saved_constant
                elif ins.op == Op.FN_VALUE:
                    function = self.functions.get(ins.arg)
                    if function is None:
                        raise SwarnaRuntimeError(
                            f"Undefined function value '{ins.arg}'",
                            ins.span,
                            hint="The bytecode compiler produced an invalid function value.",
                        )
                    captures: list[tuple[str, Cell]] = []
                    parameter_names = set(function.parameters)
                    for name, value in list(self.env.items()):
                        if name in parameter_names or name in self.functions:
                            continue
                        cell = value if isinstance(value, Cell) else Cell(value)
                        if not isinstance(value, Cell):
                            self.env[name] = cell
                        captures.append((name, cell))
                    self.stack.append(
                        FunctionValue(
                            parameters=function.parameters,
                            parameter_annotations=function.parameter_annotations,
                            return_annotation=function.return_annotation,
                            body=None,
                            function_id=ins.arg,
                            span=ins.span,
                            captures=tuple(captures),
                        )
                    )
                elif ins.op == Op.CALL_VALUE:
                    self._call_value(ins)
                elif ins.op == Op.METHOD_CALL:
                    self._method_call(ins)
                elif ins.op == Op.HALT:
                    if allow_return:
                        raise SwarnaRuntimeError(
                            "Function ended without returning a value",
                            ins.span,
                            hint="The bytecode compiler produced an invalid function.",
                        )
                    return None
                else:
                    raise SwarnaRuntimeError(
                        f"Unsupported opcode: {ins.op}",
                        ins.span,
                        hint="The bytecode compiler produced an unsupported instruction.",
                    )
            except SwarnaRuntimeError as error:
                handler_target = self.handlers[-1].target if self.handlers else None
                self._discard_catch_scopes(ip, handler_target)
                if self.handlers:
                    ip = self._unwind_to_handler(error.message)
                else:
                    raise
        if allow_return:
            raise SwarnaRuntimeError(
                "Function ended without returning a value",
                instructions[-1].span if instructions else None,
                hint="The bytecode compiler produced an invalid function.",
            )
        return None

    def _call(self, ins: Instruction) -> None:
        target = ins.arg
        if not isinstance(target, tuple) or len(target) != 2:
            raise SwarnaRuntimeError(
                "Invalid CALL target",
                ins.span,
                hint="The bytecode compiler produced an invalid call.",
            )
        name, argument_count = target
        if not isinstance(name, str) or not isinstance(argument_count, int) or argument_count < 0:
            raise SwarnaRuntimeError(
                "Invalid CALL target",
                ins.span,
                hint="The bytecode compiler produced an invalid call.",
            )
        function = self.functions.get(name)
        if function is None:
            value = self.env.get(name)
            if isinstance(value, Cell):
                value = value.value
            if isinstance(value, FunctionValue):
                self._call_function_value(value, argument_count, ins)
                return
            raise SwarnaNameError(
                f"Undefined function '{name}'",
                ins.span,
                hint="Declare it first with `fn name(...) { ... }`.",
            )
        self._call_with_arguments(function, argument_count, ins)

    def _call_value(self, ins: Instruction) -> None:
        argument_count = ins.arg
        if not isinstance(argument_count, int) or argument_count < 0:
            raise SwarnaRuntimeError(
                "Invalid CALL_VALUE target",
                ins.span,
                hint="The bytecode compiler produced an invalid call.",
            )
        if len(self.stack) < argument_count + 1:
            raise SwarnaRuntimeError(
                "Stack underflow on CALL_VALUE",
                ins.span,
                hint="The bytecode compiler produced an invalid stack operation.",
            )
        arguments = [self._pop(ins) for _ in range(argument_count)]
        arguments.reverse()
        callee = self._pop(ins)
        if not isinstance(callee, FunctionValue):
            raise SwarnaTypeError(
                f"Cannot call type '{value_type_name(callee)}'",
                ins.span,
                hint="Only function values can be called.",
                category="not-callable",
            )
        self.stack.extend(arguments)
        self._call_function_value(callee, argument_count, ins)

    def _method_call(self, ins: Instruction) -> None:
        target = ins.arg
        if not isinstance(target, tuple) or len(target) != 2:
            raise SwarnaRuntimeError(
                "Invalid METHOD_CALL target",
                ins.span,
                hint="The bytecode compiler produced an invalid call.",
            )
        name, argument_count = target
        if not isinstance(name, str) or not isinstance(argument_count, int) or argument_count < 0:
            raise SwarnaRuntimeError(
                "Invalid METHOD_CALL target",
                ins.span,
                hint="The bytecode compiler produced an invalid call.",
            )
        if len(self.stack) < argument_count + 1:
            raise SwarnaRuntimeError(
                "Stack underflow on METHOD_CALL",
                ins.span,
                hint="The bytecode compiler produced an invalid stack operation.",
            )
        arguments = [self._pop(ins) for _ in range(argument_count)]
        arguments.reverse()
        receiver = self._pop(ins)
        builtin = call_collection_method(name, receiver, arguments, ins.span)
        if builtin is not MISSING:
            self.stack.append(builtin)
            return
        type_name = runtime_type_name(receiver)
        function = self.functions.get(f"@method:{type_name}:{name}")
        if function is None:
            raise SwarnaRuntimeError(
                f"Type '{display_name(type_name)}' has no method '{name}'",
                ins.span,
                hint="Declare the method in an impl block, or call a different method.",
                category="unknown-method",
            )
        self._call_with_arguments(
            function, argument_count + 1, ins, (), [receiver, *arguments]
        )

    def _call_function_value(
        self, value: FunctionValue, argument_count: int, ins: Instruction
    ) -> None:
        function_id = value.function_id
        function = self.functions.get(function_id) if function_id else None
        if function is None:
            raise SwarnaRuntimeError(
                "Invalid function value",
                ins.span,
                hint="The function value was not created by this program.",
            )
        self._call_with_arguments(function, argument_count, ins, value.captures)

    def _call_with_arguments(
        self,
        function: FunctionInfo,
        argument_count: int,
        ins: Instruction,
        captures: tuple[tuple[str, Cell], ...] = (),
        arguments: list[Value] | None = None,
    ) -> None:
        if argument_count != len(function.parameters):
            raise SwarnaRuntimeError(
                f"Function '{function.name}' expects {len(function.parameters)} arguments, got {argument_count}",
                ins.span,
                hint="Pass the number of arguments in the function declaration.",
            )
        if arguments is None:
            stack = self.stack
            if len(stack) < argument_count:
                raise SwarnaRuntimeError(
                    "Stack underflow on CALL",
                    ins.span,
                    hint="The bytecode compiler produced an invalid stack operation.",
                )
            start = len(stack) - argument_count
            arguments = stack[start:]
            del stack[start:]
        if function.name in self.coercion_functions:
            param_anns = function.parameter_annotations
            coerced = []
            for index, value in enumerate(arguments):
                ann = param_anns[index] if index < len(param_anns) else None
                if ann is not None and annotation_has_float(ann):
                    coerced.append(coerce_to_annotation(value, ann, ins.span))
                else:
                    coerced.append(value)
            arguments = coerced
        self.stack.append(self._call_function(function, arguments, ins, captures))

    def _call_function(
        self,
        function: FunctionInfo,
        arguments: list[Value],
        call_ins: Instruction,
        captures: tuple[tuple[str, Cell], ...] = (),
    ) -> Value:
        if self.call_depth >= self.max_call_depth:
            raise SwarnaRuntimeError(
                f"Maximum call depth of {self.max_call_depth} exceeded",
                call_ins.span,
                hint="Check for infinite recursion.",
            )
        saved_stack = self.stack
        saved_env = self.env
        saved_constant = self.constant
        if captures:
            local_env: dict[str, Value] = {name: cell for name, cell in captures}
            local_constant: set[str] = set()
        else:
            local_env = dict(self.global_env)
            local_constant = set(self.global_constant)
        for parameter, value in zip(function.parameters, arguments):
            local_env[parameter] = value
            if parameter == "self" and function.name.startswith("@method:"):
                local_constant.add(parameter)
            else:
                local_constant.discard(parameter)
        iterator_depth = len(self.iterators)
        match_depth = len(self.match_frames)
        saved_handlers = self.handlers
        saved_catch_scopes = self.catch_scopes
        self.stack = []
        self.env = local_env
        self.constant = local_constant
        self.handlers = []
        self.catch_scopes = []
        self.call_depth += 1
        try:
            try:
                result = self._execute(function.instructions, allow_return=True)
            except RecursionError:
                raise SwarnaRuntimeError(
                    f"Maximum call depth of {self.max_call_depth} exceeded",
                    call_ins.span,
                    hint="Check for infinite recursion.",
                ) from None
            ret_ann = getattr(function, "return_annotation", None)
            if ret_ann is not None and annotation_has_float(ret_ann):
                result = coerce_to_annotation(result, ret_ann, call_ins.span)
            if result is None:
                raise SwarnaRuntimeError(
                    f"Function '{function.name}' did not return a value",
                    function.span,
                    hint="The bytecode compiler produced an invalid function.",
                )
            return result
        finally:
            if self.iterators:
                self._cleanup_iterators(iterator_depth)
            if self.match_frames:
                self._cleanup_match_frames(match_depth)
            self.handlers = saved_handlers
            self.catch_scopes = saved_catch_scopes
            self.call_depth -= 1
            self.stack = saved_stack
            self.env = saved_env
            self.constant = saved_constant

    @staticmethod
    def _jump_target(ins: Instruction, code_size: int) -> int:
        """Jump targets are absolute instruction indices and must be in bounds."""
        target = ins.arg
        if isinstance(target, tuple):
            target = target[0]
        if not isinstance(target, int) or not (0 <= target < code_size):
            raise SwarnaRuntimeError(
                f"Invalid jump target: {target!r}",
                ins.span,
                hint="The bytecode compiler produced an invalid jump.",
            )
        return target

    @classmethod
    def _try_targets(cls, ins: Instruction, code_size: int) -> tuple[int, int]:
        """Return the catch entry and the END_CATCH index of a SETUP_TRY."""
        target = cls._jump_target(ins, code_size)
        arg = ins.arg
        catch_end = arg[1] if isinstance(arg, tuple) and len(arg) == 2 else code_size
        if not isinstance(catch_end, int) or not (target <= catch_end <= code_size):
            raise SwarnaRuntimeError(
                f"Invalid catch range: {arg!r}",
                ins.span,
                hint="The bytecode compiler produced an invalid try/catch range.",
            )
        return target, catch_end
