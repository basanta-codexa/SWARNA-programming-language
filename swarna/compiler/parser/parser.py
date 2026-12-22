import math
from dataclasses import replace

from swarna.compiler.ast.nodes import AnonymousFunction, AssignmentStatement, BinaryExpression, BlockExpression, BlockStatement, BoolLiteral, BreakStatement, CallExpression, ContinueStatement, EnumDeclaration, Expression, ExpressionStatement, FieldAccess, FieldAssignment, FloatLiteral, ForStatement, FunctionDeclaration, Identifier, IfExpression, IfStatement, ImplDeclaration, ImportStatement, IndexAssignmentStatement, IndexExpression, IntegerLiteral, LetStatement, ListLiteral, MapLiteral, MatchArm, MatchExpression, Parameter, PrintStatement, Program, ReturnStatement, Statement, StringLiteral, StructConstruction, StructDeclaration, ThrowStatement, TryCatchStatement, TypeAnnotation, UnaryExpression, UnitLiteral, Variant, VariantConstruction, VariantPattern, WhileStatement, WildcardPattern
from swarna.compiler.builtins import BUILTIN_ENUM_NAMES
from swarna.compiler.diagnostics import MAX_INT_DIGITS, SwarnaSyntaxError
from swarna.compiler.lexer.lexer import ESCAPE_SEQUENCES, Lexer
from swarna.compiler.lexer.tokens import TokenType
from swarna.compiler.limits import limit_from_env


COMPARISON_TOKENS = frozenset(
    {
        TokenType.EQEQ,
        TokenType.BANGEQ,
        TokenType.LT,
        TokenType.LTEQ,
        TokenType.GT,
        TokenType.GTEQ,
    }
)

# `target op= value` is shorthand for `target = target op value`.
COMPOUND_ASSIGNMENTS = {
    TokenType.PLUS_EQUAL: "+",
    TokenType.MINUS_EQUAL: "-",
    TokenType.STAR_EQUAL: "*",
    TokenType.SLASH_EQUAL: "/",
    TokenType.SLASHSLASH_EQUAL: "//",
    TokenType.PERCENT_EQUAL: "%",
}


def _nesting_depth(source: str) -> int:
    """Return the deepest bracket nesting outside strings and comments."""

    depth = 0
    deepest = 0
    in_string = False
    escaped = False
    index = 0
    while index < len(source):
        char = source[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "#":
            newline = source.find("\n", index)
            if newline == -1:
                break
            index = newline
        elif char in "([{":
            depth += 1
            if depth > deepest:
                deepest = depth
        elif char in ")]}":
            if depth > 0:
                depth -= 1
        index += 1
    return deepest


def _scan_declared_type_names(
    source: str, source_name: str | None
) -> tuple[set[str], set[str]]:
    """Find local struct and enum names before parsing.

    Construction syntax such as ``Point { x: 1 }`` is only recognized when the
    type name is already known. Scanning the file once lets declarations appear
    after the functions or bindings that construct them.
    """

    struct_names: set[str] = set()
    enum_names: set[str] = set()
    if "struct" not in source and "enum" not in source:
        return struct_names, enum_names
    scanner = Lexer(source, source_name)
    previous = None
    try:
        while True:
            token = scanner.next_token()
            if previous is not None:
                if (
                    previous.type == TokenType.KEYWORD_STRUCT
                    and token.type == TokenType.IDENTIFIER
                ):
                    struct_names.add(token.value)
                elif (
                    previous.type == TokenType.KEYWORD_ENUM
                    and token.type == TokenType.IDENTIFIER
                ):
                    enum_names.add(token.value)
            if token.type == TokenType.EOF:
                break
            previous = token
    except SwarnaSyntaxError:
        # The parser reports the syntax error with the usual source position.
        pass
    return struct_names, enum_names


def _if_statement_has_final_else(statement: IfStatement) -> bool:
    if statement.else_branch is None:
        return False
    statements = statement.else_branch.statements
    if len(statements) == 1 and isinstance(statements[0], IfStatement):
        return _if_statement_has_final_else(statements[0])
    return True


class Parser:
    def __init__(
        self,
        lexer: Lexer,
        struct_names: set[str] | None = None,
        enum_names: set[str] | None = None,
        max_nesting: int | None = None,
    ):
        self.lexer = lexer
        self.current = self.lexer.next_token()
        self.struct_names: set[str] = set(struct_names or ())
        self.enum_names: set[str] = set(enum_names or ()) | set(BUILTIN_ENUM_NAMES)
        local_structs, local_enums = _scan_declared_type_names(
            lexer.source, lexer.source_name
        )
        self.struct_names.update(local_structs)
        self.enum_names.update(local_enums)
        self.max_nesting = (
            max_nesting
            if max_nesting is not None
            else limit_from_env("SWARNA_MAX_NESTING")
        )

    def _save(self):
        return (
            self.current,
            self.lexer.position,
            self.lexer.line,
            self.lexer.column,
            self.lexer.current_char,
        )

    def _restore(self, state) -> None:
        self.current, self.lexer.position, self.lexer.line, self.lexer.column, self.lexer.current_char = state

    def _advance(self) -> None:
        self.current = self.lexer.next_token()

    def _expect(self, token_type: TokenType, message: str, hint: str | None = None) -> str:
        if self.current.type != token_type:
            raise SwarnaSyntaxError(message, self.current.span, hint=hint)
        value = self.current.value
        self._advance()
        return value

    def _expect_identifier(self, context: str, message: str, hint: str) -> str:
        if self.current.type != TokenType.IDENTIFIER and self.current.type.name.startswith("KEYWORD_"):
            raise SwarnaSyntaxError(
                f"'{self.current.value}' is a reserved keyword and cannot be used as {context}",
                self.current.span,
                hint=hint,
            )
        return self._expect(TokenType.IDENTIFIER, message, hint=hint)

    def parse_program(self) -> Program:
        program_span = self.current.span
        if self.max_nesting is not None:
            depth = _nesting_depth(self.lexer.source)
            if depth > self.max_nesting:
                raise SwarnaSyntaxError(
                    f"Program is nested {depth} levels deep, "
                    f"above the limit of {self.max_nesting}",
                    self.current.span,
                    hint=(
                        "Simplify deeply nested expressions, blocks, or types, "
                        "or raise SWARNA_MAX_NESTING."
                    ),
                )
        statements: list[Statement] = []
        try:
            while self.current.type != TokenType.EOF:
                statements.append(self.parse_statement())
                while self.current.type == TokenType.SEMICOLON:
                    self._advance()
        except RecursionError:
            raise SwarnaSyntaxError(
                "Program is nested too deeply to parse",
                self.current.span,
                hint=(
                    "Simplify deeply nested expressions, blocks, or types. "
                    "Splitting the program into functions or named values also helps."
                ),
            ) from None
        return Program(statements=statements, span=program_span)

    def parse_statement(self) -> Statement:
        if self.current.type == TokenType.KEYWORD_FROM:
            return self.parse_import_statement()
        if self.current.type == TokenType.KEYWORD_PUB:
            return self.parse_public_declaration()
        if self.current.type == TokenType.KEYWORD_LET:
            return self.parse_binding_statement(constant=False)
        if self.current.type == TokenType.KEYWORD_CONST:
            return self.parse_binding_statement(constant=True)
        if self.current.type == TokenType.KEYWORD_IF:
            return self.parse_if_statement()
        if self.current.type == TokenType.KEYWORD_WHILE:
            return self.parse_while_statement()
        if self.current.type == TokenType.KEYWORD_FOR:
            return self.parse_for_statement()
        if self.current.type == TokenType.KEYWORD_BREAK:
            token = self.current
            self._advance()
            return BreakStatement(span=token.span)
        if self.current.type == TokenType.KEYWORD_CONTINUE:
            token = self.current
            self._advance()
            return ContinueStatement(span=token.span)
        if self.current.type == TokenType.KEYWORD_RETURN:
            token = self.current
            self._advance()
            if self.current.type in (TokenType.SEMICOLON, TokenType.RBRACE, TokenType.EOF):
                value = UnitLiteral(span=token.span)
            else:
                value = self.parse_expression()
            return ReturnStatement(value=value, span=token.span)
        if self.current.type == TokenType.KEYWORD_THROW:
            token = self.current
            self._advance()
            value = self.parse_expression()
            return ThrowStatement(value=value, span=token.span)
        if self.current.type == TokenType.KEYWORD_TRY:
            return self.parse_try_catch_statement()
        if self.current.type == TokenType.KEYWORD_FN:
            return self.parse_function_declaration()
        if self.current.type == TokenType.KEYWORD_STRUCT:
            return self.parse_struct_declaration()
        if self.current.type == TokenType.KEYWORD_ENUM:
            return self.parse_enum_declaration()
        if self.current.type == TokenType.KEYWORD_IMPL:
            return self.parse_impl_declaration()
        if self.current.type == TokenType.KEYWORD_MATCH:
            token = self.current
            return ExpressionStatement(expression=self.parse_match_expression(), span=token.span)
        if self.current.type == TokenType.IDENTIFIER and self.current.value == "print":
            return self.parse_print_statement()
        if self.current.type == TokenType.IDENTIFIER:
            return self.parse_assignment_or_expression_statement()
        raise SwarnaSyntaxError(
            "Expected statement",
            self.current.span,
            hint="Expected `let`, `const`, `fn`, `struct`, `enum`, `impl`, `from`, `pub`, `if`, `while`, `for`, `break`, `continue`, `return`, `throw`, `try`, `print`, an assignment, or a function call.",
        )

    def parse_import_statement(self) -> ImportStatement:
        from_token = self.current
        self._expect(
            TokenType.KEYWORD_FROM,
            "Expected 'from'",
            hint="Import with `from math import square` or `from math import *`.",
        )
        module_token = self.current
        module_name = self._expect_identifier(
            "a module name",
            "Expected a module name after 'from'",
            "Module names are identifiers such as `math`; they name a sibling `.sw` file.",
        )
        self._expect(
            TokenType.KEYWORD_IMPORT,
            "Expected 'import' after the module name",
            hint="Write `from math import square` or `from math import *`.",
        )
        names: list[Identifier] | None = None
        if self.current.type == TokenType.STAR:
            self._advance()
        else:
            names = []
            while True:
                name_token = self.current
                name = self._expect_identifier(
                    "an imported name",
                    "Expected an imported name",
                    "List public names separated by commas, or use `*`.",
                )
                names.append(Identifier(name, span=name_token.span))
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    continue
                break
        return ImportStatement(
            module=Identifier(module_name, span=module_token.span),
            names=names,
            span=from_token.span,
        )

    def parse_public_declaration(self) -> Statement:
        pub_token = self.current
        self._advance()
        if self.current.type == TokenType.KEYWORD_LET:
            return replace(self.parse_binding_statement(constant=False), public=True)
        if self.current.type == TokenType.KEYWORD_CONST:
            return replace(self.parse_binding_statement(constant=True), public=True)
        if self.current.type == TokenType.KEYWORD_FN:
            return replace(self.parse_function_declaration(), public=True)
        if self.current.type == TokenType.KEYWORD_STRUCT:
            return replace(self.parse_struct_declaration(), public=True)
        if self.current.type == TokenType.KEYWORD_ENUM:
            return replace(self.parse_enum_declaration(), public=True)
        raise SwarnaSyntaxError(
            "'pub' must precede a declaration",
            pub_token.span,
            hint="Use `pub` before a top-level `fn`, `struct`, `enum`, `let`, or `const`.",
        )

    def parse_assignment_or_expression_statement(
        self,
    ) -> AssignmentStatement | IndexAssignmentStatement | ExpressionStatement:
        name_token = self.current
        name = Identifier(name_token.value, span=name_token.span)
        self._advance()
        expr: Expression = name
        if self.current.type == TokenType.LBRACKET:
            type_arguments = self._try_parse_type_arguments()
            if type_arguments is not None:
                expr = self.parse_call(name, type_arguments)
                if self.current.type == TokenType.EQUAL:
                    raise SwarnaSyntaxError(
                        "Invalid assignment target",
                        expr.span,
                        hint="Assignments must target a name, index, or field.",
                    )
        elif self.current.type == TokenType.LPAREN:
            expr = self.parse_call(name)
            if self.current.type == TokenType.EQUAL:
                raise SwarnaSyntaxError(
                    "Invalid assignment target",
                    expr.span,
                    hint="Assignments must target a name, index, or field.",
                )
        while self.current.type in (TokenType.LBRACKET, TokenType.DOT):
            if self.current.type == TokenType.LBRACKET:
                expr = self.parse_index(expr)
            else:
                expr = self.parse_field_access(expr)
        compound = COMPOUND_ASSIGNMENTS.get(self.current.type)
        if self.current.type == TokenType.EQUAL or compound is not None:
            if compound is not None:
                self._advance()
                value: Expression = BinaryExpression(
                    left=expr,
                    operator=compound,
                    right=self.parse_expression(),
                    span=name_token.span,
                )
            else:
                self._expect(
                    TokenType.EQUAL,
                    "Expected '=' in assignment",
                    hint="Assignments use `name = value`, `name += value`, `values[i] = value`, or `value.field = value`.",
                )
                value = self.parse_expression()
            if isinstance(expr, Identifier):
                return AssignmentStatement(name=expr, value=value, span=name_token.span)
            if isinstance(expr, IndexExpression):
                return IndexAssignmentStatement(
                    target=expr, value=value, span=name_token.span
                )
            if isinstance(expr, FieldAccess):
                return FieldAssignment(target=expr, value=value, span=name_token.span)
            raise SwarnaSyntaxError(
                "Invalid assignment target",
                expr.span,
                hint="Assignments must target a name, index, or field.",
            )
        if isinstance(expr, Identifier):
            raise SwarnaSyntaxError(
                "Expected statement",
                self.current.span,
                hint="Expected an assignment, a function call, or another statement.",
            )
        return ExpressionStatement(expression=expr, span=expr.span)

    def _parse_parameter_list(self, message: str, hint: str) -> list[Parameter]:
        self._expect(TokenType.LPAREN, message, hint=hint)
        parameters: list[Parameter] = []
        if self.current.type != TokenType.RPAREN:
            while True:
                parameters.append(self.parse_parameter())
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RPAREN:
                        break
                    continue
                break
        self._expect(
            TokenType.RPAREN,
            "Expected ')' after parameters",
            hint="Close the parameter list with `)`.",
        )
        return parameters

    def parse_anonymous_function(self) -> AnonymousFunction:
        fn_token = self.current
        self._advance()
        parameters = self._parse_parameter_list(
            "Expected '(' after 'fn'",
            "Anonymous functions use `fn(x: Int) -> Int { ... }`.",
        )
        for parameter in parameters:
            if parameter.type_name is None:
                raise SwarnaSyntaxError(
                    f"Anonymous function parameter '{parameter.name.name}' needs a type",
                    parameter.name.span,
                    hint="Write parameters as `name: Type`.",
                )
        self._expect(
            TokenType.ARROW,
            "Expected '->' after anonymous function parameters",
            hint="Anonymous functions require a return type, as in `fn(x: Int) -> Int { ... }`.",
        )
        return_type = self.parse_type_annotation(
            "Expected a return type after '->'",
            "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, `Map[K, V]`, or `Function[P, R]`.",
        )
        body = self.parse_block_expression()
        return AnonymousFunction(
            parameters=parameters,
            return_type=return_type,
            body=body,
            span=fn_token.span,
        )

    def _parse_type_parameters(self) -> tuple[str, ...]:
        self._expect(
            TokenType.LBRACKET,
            "Expected '[' before type parameters",
            hint="Write generic parameters as `fn name[T](...)`.",
        )
        names: list[str] = []
        while True:
            names.append(
                self._expect_identifier(
                    "a type parameter name",
                    "Expected type parameter name",
                    "Write type parameters as `T` or `K, V`, using non-keyword names.",
                )
            )
            if self.current.type == TokenType.COMMA:
                self._advance()
                if self.current.type == TokenType.RBRACKET:
                    break
                continue
            break
        self._expect(
            TokenType.RBRACKET,
            "Expected ']' after type parameters",
            hint="Close the type parameter list with `]`.",
        )
        return tuple(names)

    def _try_parse_type_arguments(
        self, follow: TokenType = TokenType.LPAREN
    ) -> tuple[TypeAnnotation, ...] | None:
        """Parse `name[Type, ...](...)` without consuming an index expression."""

        state = self._save()
        try:
            self._expect(TokenType.LBRACKET, "Expected '['", hint="")
            arguments: list[TypeAnnotation] = []
            while True:
                arguments.append(self.parse_type_annotation())
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RBRACKET:
                        break
                    continue
                break
            self._expect(TokenType.RBRACKET, "Expected ']'", hint="")
            if self.current.type != follow:
                self._restore(state)
                return None
            return tuple(arguments)
        except SwarnaSyntaxError:
            self._restore(state)
            return None

    def parse_function_declaration(self) -> FunctionDeclaration:
        fn_token = self.current
        self._expect(TokenType.KEYWORD_FN, "Expected 'fn'", hint="Write `fn name(...) { ... }`.")
        name_token = self.current
        name_value = self._expect_identifier(
            "a function name",
            "Expected a function name",
            "Write `fn name(...) { ... }` with a non-keyword name.",
        )
        name = Identifier(name_value, span=name_token.span)
        type_parameters: tuple[str, ...] = ()
        if self.current.type == TokenType.LBRACKET:
            type_parameters = self._parse_type_parameters()
        parameters = self._parse_parameter_list(
            "Expected '(' after function name",
            "Write the parameters in parentheses: `fn name(a: Int) { ... }`.",
        )
        return_type = None
        if self.current.type == TokenType.ARROW:
            self._advance()
            return_type = self.parse_type_annotation(
                "Expected a return type after '->'",
                "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, or `Map[K, V]`.",
            )
        body = self.parse_block_expression()
        return FunctionDeclaration(
            name=name,
            parameters=parameters,
            return_type=return_type,
            body=body,
            type_parameters=type_parameters,
            span=fn_token.span,
        )

    def parse_struct_declaration(self) -> StructDeclaration:
        keyword = self.current
        self._advance()
        name_token = self.current
        name_value = self._expect_identifier(
            "a struct name",
            "Expected struct name",
            "Write `struct Name { field: Type }` with a non-keyword name.",
        )
        name = Identifier(name_value, span=name_token.span)
        type_parameters: tuple[str, ...] = ()
        if self.current.type == TokenType.LBRACKET:
            type_parameters = self._parse_type_parameters()
        self.struct_names.add(name_value)
        self._expect(
            TokenType.LBRACE,
            "Expected '{' after struct name",
            hint="Struct fields go inside braces, as in `struct Point { x: Int }`.",
        )
        fields: list[Parameter] = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            field_token = self.current
            field_name = self._expect_identifier(
                "a field name",
                "Expected field name",
                "Write each field as `name: Type`.",
            )
            self._expect(
                TokenType.COLON,
                "Expected ':' after field name",
                hint="Fields need a type, as in `name: String`.",
            )
            type_name = self.parse_type_annotation(
                "Expected a field type",
                "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, `Map[K, V]`, or another struct name.",
            )
            fields.append(
                Parameter(
                    name=Identifier(field_name, span=field_token.span),
                    type_name=type_name,
                )
            )
            if self.current.type == TokenType.COMMA:
                self._advance()
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after struct fields",
            hint="Close the struct declaration with `}`.",
        )
        return StructDeclaration(
            name=name,
            fields=fields,
            type_parameters=type_parameters,
            span=keyword.span,
        )

    def parse_struct_construction(
        self, name: Identifier, type_arguments: tuple[TypeAnnotation, ...] = ()
    ) -> StructConstruction:
        self._expect(
            TokenType.LBRACE,
            "Expected '{' after struct name",
            hint="Construct a struct as `Name { field: value }`.",
        )
        fields: list[tuple[Identifier, Expression]] = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            field_token = self.current
            field_name = self._expect_identifier(
                "a field name",
                "Expected field name",
                "Write each field as `name: value`.",
            )
            self._expect(
                TokenType.COLON,
                "Expected ':' after field name",
                hint="Write fields as `name: value`.",
            )
            value = self.parse_expression()
            fields.append((Identifier(field_name, span=field_token.span), value))
            if self.current.type == TokenType.COMMA:
                self._advance()
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after struct fields",
            hint="Close the struct construction with `}`.",
        )
        return StructConstruction(
            name=name,
            fields=fields,
            type_arguments=type_arguments,
            span=name.span,
        )

    def parse_enum_declaration(self) -> EnumDeclaration:
        keyword = self.current
        self._advance()
        name_token = self.current
        name_value = self._expect_identifier(
            "an enum name",
            "Expected enum name after 'enum'",
            "Enum declarations use `enum Name { ... }`.",
        )
        name = Identifier(name_value, span=name_token.span)
        self.enum_names.add(name_value)
        self._expect(
            TokenType.LBRACE,
            "Expected '{' after enum name",
            hint="Enum declarations use `enum Name { Variant, ... }`.",
        )
        variants: list[Variant] = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            variant_token = self.current
            variant_name = self._expect_identifier(
                "a variant name",
                "Expected variant name",
                "Write variants as `Name` or `Name(Type)`.",
            )
            payload: TypeAnnotation | None = None
            if self.current.type == TokenType.LPAREN:
                self._advance()
                payload = self.parse_type_annotation()
                self._expect(
                    TokenType.RPAREN,
                    "Expected ')' after variant payload type",
                    hint="Variant payloads use `Variant(Type)`.",
                )
            variants.append(
                Variant(
                    name=Identifier(variant_name, span=variant_token.span),
                    payload=payload,
                    span=variant_token.span,
                )
            )
            if self.current.type == TokenType.COMMA:
                self._advance()
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after enum variants",
            hint="Close the enum declaration with `}`.",
        )
        return EnumDeclaration(name=name, variants=variants, span=keyword.span)

    def parse_impl_declaration(self) -> ImplDeclaration:
        keyword = self.current
        self._expect(
            TokenType.KEYWORD_IMPL,
            "Expected 'impl'",
            hint="Write `impl Type { fn method(self) -> Int { ... } }`.",
        )
        name_token = self.current
        name_value = self._expect_identifier(
            "a type name",
            "Expected type name after 'impl'",
            "Write `impl Type { ... }` with a declared struct or enum name.",
        )
        name = Identifier(name_value, span=name_token.span)
        self._expect(
            TokenType.LBRACE,
            "Expected '{' after impl type name",
            hint="Method declarations go inside braces, as in `impl Type { fn method(self) -> Int { ... } }`.",
        )
        methods: list[FunctionDeclaration] = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            if self.current.type != TokenType.KEYWORD_FN:
                raise SwarnaSyntaxError(
                    "Expected 'fn' in impl block",
                    self.current.span,
                    hint="Only method declarations go inside an impl block.",
                )
            methods.append(self.parse_function_declaration())
            while self.current.type == TokenType.SEMICOLON:
                self._advance()
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after impl methods",
            hint="Close the impl block with `}`.",
        )
        return ImplDeclaration(type_name=name, methods=methods, span=keyword.span)

    def parse_variant_construction(self, enum_name: Identifier) -> VariantConstruction:
        self._expect(
            TokenType.DOT,
            "Expected '.' after enum name",
            hint="Construct a variant as `Enum.Variant` or `Enum.Variant(value)`.",
        )
        variant_token = self.current
        variant_name = self._expect_identifier(
            "a variant name",
            "Expected variant name after '.'",
            "Write variants as `Enum.Variant` or `Enum.Variant(value)`.",
        )
        value: Expression | None = None
        if self.current.type == TokenType.LPAREN:
            self._advance()
            value = self.parse_expression()
            self._expect(
                TokenType.RPAREN,
                "Expected ')' after variant payload",
                hint="Close the variant payload with `)`.",
            )
        return VariantConstruction(
            enum_name=enum_name,
            variant_name=Identifier(variant_name, span=variant_token.span),
            value=value,
            span=enum_name.span,
        )

    def parse_match_expression(self) -> MatchExpression:
        keyword = self.current
        self._advance()
        subject = self.parse_expression()
        self._expect(
            TokenType.LBRACE,
            "Expected '{' after match subject",
            hint="Match expressions use `match value { Pattern => expr, ... }`.",
        )
        arms: list[MatchArm] = []
        while self.current.type not in (TokenType.RBRACE, TokenType.EOF):
            arm_span = self.current.span
            pattern = self.parse_pattern()
            self._expect(
                TokenType.FATARROW,
                "Expected '=>' after match pattern",
                hint="Match arms use `Pattern => expression`.",
            )
            value = self.parse_expression()
            arms.append(MatchArm(pattern=pattern, value=value, span=arm_span))
            if self.current.type == TokenType.COMMA:
                self._advance()
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after match arms",
            hint="Close the match expression with `}`.",
        )
        return MatchExpression(subject=subject, arms=arms, span=keyword.span)

    def parse_pattern(self) -> VariantPattern | WildcardPattern:
        if self.current.type == TokenType.IDENTIFIER and self.current.value == "_":
            token = self.current
            self._advance()
            return WildcardPattern(span=token.span)
        token = self.current
        variant_name = self._expect_identifier(
            "a match pattern",
            "Expected match pattern",
            "Use a variant name, `Variant(binding)`, or `_`.",
        )
        binding: Identifier | None = None
        if self.current.type == TokenType.LPAREN:
            self._advance()
            bind_token = self.current
            bind_name = self._expect_identifier(
                "a pattern binding",
                "Expected binding name in variant pattern",
                "Write payload patterns as `Variant(name)`.",
            )
            binding = Identifier(bind_name, span=bind_token.span)
            self._expect(
                TokenType.RPAREN,
                "Expected ')' after pattern binding",
                hint="Close the payload pattern with `)`.",
            )
        return VariantPattern(
            variant_name=Identifier(variant_name, span=token.span),
            binding=binding,
            span=token.span,
        )

    def parse_field_access(self, object: Expression) -> FieldAccess:
        dot = self.current
        self._advance()
        token = self.current
        field_name = self._expect_identifier(
            "a field name",
            "Expected field name after '.'",
            "Write field access as `value.field`.",
        )
        return FieldAccess(
            object=object,
            name=Identifier(field_name, span=token.span),
            span=dot.span,
        )

    def parse_parameter(self) -> Parameter:
        name_token = self.current
        name_value = self._expect_identifier(
            "a parameter name",
            "Expected parameter name",
            "Write a parameter as `name` or `name: Type`, using a non-keyword name.",
        )
        name = Identifier(name_value, span=name_token.span)
        type_name = None
        if self.current.type == TokenType.COLON:
            self._advance()
            type_name = self.parse_type_annotation(
                "Expected a type after ':'",
                "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, or `Map[K, V]`.",
            )
        return Parameter(name=name, type_name=type_name)

    def parse_type_annotation(
        self,
        message: str = "Expected a type",
        hint: str = "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, `Map[K, V]`, or `Function[P, R]`.",
    ) -> TypeAnnotation:
        type_token = self.current
        type_value = self._expect(
            TokenType.IDENTIFIER,
            message,
            hint=hint,
        )
        arguments: list[TypeAnnotation] = []
        if self.current.type == TokenType.LBRACKET:
            self._advance()
            if self.current.type == TokenType.RBRACKET:
                raise SwarnaSyntaxError(
                    f"Type '{type_value}' needs a type argument",
                    self.current.span,
                    hint="Write `List[Int]` or `Map[String, Float]`.",
                )
            while True:
                arguments.append(self.parse_type_annotation())
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RBRACKET:
                        break
                    continue
                break
            self._expect(
                TokenType.RBRACKET,
                "Expected ']' after type arguments",
                hint=f"Close the type with `]`, as in `{type_value}[Int]`.",
            )
        return TypeAnnotation(type_value, arguments, span=type_token.span)

    def parse_if_statement(self) -> IfStatement:
        if_token = self.current
        self._expect(TokenType.KEYWORD_IF, "Expected 'if'", hint="Write `if condition { ... }`.")
        return self._parse_if_statement_after_keyword(if_token)

    def _parse_if_statement_after_keyword(self, keyword_token) -> IfStatement:
        condition = self.parse_expression()
        then_branch = self.parse_block()
        else_branch = None
        if self.current.type == TokenType.KEYWORD_ELSE:
            else_token = self.current
            self._advance()
            if self.current.type == TokenType.KEYWORD_IF:
                else_branch = BlockStatement(statements=[self.parse_if_statement()], span=else_token.span)
            elif self.current.type == TokenType.KEYWORD_ELIF:
                elif_token = self.current
                self._advance()
                else_branch = BlockStatement(
                    statements=[self._parse_if_statement_after_keyword(elif_token)],
                    span=elif_token.span,
                )
            else:
                else_branch = self.parse_block()
        elif self.current.type == TokenType.KEYWORD_ELIF:
            elif_token = self.current
            self._advance()
            else_branch = BlockStatement(
                statements=[self._parse_if_statement_after_keyword(elif_token)],
                span=elif_token.span,
            )
        return IfStatement(
            condition=condition,
            then_branch=then_branch,
            else_branch=else_branch,
            span=keyword_token.span,
        )

    def parse_while_statement(self) -> WhileStatement:
        while_token = self.current
        self._expect(TokenType.KEYWORD_WHILE, "Expected 'while'", hint="Write `while condition { ... }`.")
        condition = self.parse_expression()
        body = self.parse_block()
        return WhileStatement(condition=condition, body=body, span=while_token.span)

    def parse_for_statement(self) -> ForStatement:
        for_token = self.current
        self._expect(
            TokenType.KEYWORD_FOR,
            "Expected 'for'",
            hint="Write `for item in values { ... }`.",
        )
        name_token = self.current
        name_value = self._expect_identifier(
            "a loop variable",
            "Expected a loop variable after 'for'",
            "Write `for item in values { ... }` with a non-keyword name.",
        )
        name = Identifier(name_value, span=name_token.span)
        self._expect(
            TokenType.KEYWORD_IN,
            "Expected 'in' after the loop variable",
            hint="Write `for item in values { ... }`.",
        )
        iterable = self.parse_expression()
        body = self.parse_block()
        return ForStatement(name=name, iterable=iterable, body=body, span=for_token.span)

    def parse_try_catch_statement(self) -> TryCatchStatement:
        try_token = self.current
        self._expect(TokenType.KEYWORD_TRY, "Expected 'try'", hint="Write `try { ... } catch e { ... }`.")
        try_block = self.parse_block()
        self._expect(TokenType.KEYWORD_CATCH, "Expected 'catch' after try block", hint="Add `catch name { ... }` to handle the error.")
        name_token = self.current
        name_value = self._expect_identifier(
            "a catch variable name",
            "Expected a catch variable name",
            "Name the caught error with a non-keyword name, as in `catch e { ... }`.",
        )
        catch_name = Identifier(name_value, span=name_token.span)
        catch_block = self.parse_block()
        return TryCatchStatement(try_block=try_block, catch_name=catch_name, catch_block=catch_block, span=try_token.span)

    def parse_if_expression(self) -> IfExpression:
        if_token = self.current
        self._expect(TokenType.KEYWORD_IF, "Expected 'if'", hint="Write `if condition { value } else { value }`.")
        return self._parse_if_expression_after_keyword(if_token)

    def _parse_if_expression_after_keyword(self, keyword_token) -> IfExpression:
        condition = self.parse_expression()
        then_value = self.parse_block_expression()
        if self.current.type == TokenType.KEYWORD_ELSE:
            self._advance()
            if self.current.type == TokenType.KEYWORD_IF:
                else_value = self.parse_if_expression()
            elif self.current.type == TokenType.KEYWORD_ELIF:
                elif_token = self.current
                self._advance()
                else_value = self._parse_if_expression_after_keyword(elif_token)
            else:
                else_value = self.parse_block_expression()
        elif self.current.type == TokenType.KEYWORD_ELIF:
            elif_token = self.current
            self._advance()
            else_value = self._parse_if_expression_after_keyword(elif_token)
        else:
            raise SwarnaSyntaxError(
                "if used as an expression requires a final else branch",
                self.current.span,
                hint="Add a final `else { ... }` so every path produces a value, or use `if` as a statement when no value is needed.",
            )
        return IfExpression(
            condition=condition,
            then_value=then_value,
            else_value=else_value,
            span=keyword_token.span,
        )

    def parse_block_expression(self) -> Expression:
        lbrace_token = self.current
        self._expect(
            TokenType.LBRACE,
            "Expected '{'",
            hint="A block value is written as `{ ... value }`.",
        )
        statements: list[Statement] = []
        returned_value: Expression | None = None
        while self.current.type == TokenType.SEMICOLON:
            self._advance()

        while True:
            if self.current.type == TokenType.RBRACE:
                self._advance()  # '}'
                value = (
                    returned_value
                    if returned_value is not None
                    else UnitLiteral(span=lbrace_token.span)
                )
                if not statements:
                    return value
                return BlockExpression(
                    statements=statements,
                    value=value,
                    span=lbrace_token.span,
                )

            if self.current.type == TokenType.KEYWORD_RETURN:
                return_stmt = self.parse_statement()
                statements.append(return_stmt)
                if returned_value is None:
                    returned_value = return_stmt.value
                while self.current.type == TokenType.SEMICOLON:
                    self._advance()
                continue

            if self.current.type == TokenType.KEYWORD_IF:
                state = self._save()
                try:
                    if_stmt = self.parse_if_statement()
                    while self.current.type == TokenType.SEMICOLON:
                        self._advance()
                    if (
                        self.current.type == TokenType.RBRACE
                        and _if_statement_has_final_else(if_stmt)
                    ):
                        self._restore(state)
                    else:
                        statements.append(if_stmt)
                        continue
                except SwarnaSyntaxError:
                    self._restore(state)

            if self.current.type in (
                TokenType.KEYWORD_LET,
                TokenType.KEYWORD_CONST,
                TokenType.KEYWORD_WHILE,
                TokenType.KEYWORD_FOR,
                TokenType.KEYWORD_BREAK,
                TokenType.KEYWORD_CONTINUE,
                TokenType.KEYWORD_THROW,
                TokenType.KEYWORD_TRY,
                TokenType.KEYWORD_FN,
            ):
                statements.append(self.parse_statement())
            elif self.current.type == TokenType.IDENTIFIER and self.current.value == "print":
                statements.append(self.parse_print_statement())
            else:
                expr = self.parse_expression()
                compound = COMPOUND_ASSIGNMENTS.get(self.current.type)
                if self.current.type == TokenType.EQUAL or compound is not None:
                    if not isinstance(expr, (Identifier, IndexExpression)):
                        raise SwarnaSyntaxError(
                            "Invalid assignment target",
                            expr.span,
                            hint="Assignments must target a name, as in `name = value`.",
                        )
                    self._advance()
                    if compound is not None:
                        value = BinaryExpression(
                            left=expr,
                            operator=compound,
                            right=self.parse_expression(),
                            span=expr.span,
                        )
                    else:
                        value = self.parse_expression()
                    if isinstance(expr, IndexExpression):
                        statements.append(
                            IndexAssignmentStatement(
                                target=expr, value=value, span=expr.span
                            )
                        )
                        while self.current.type == TokenType.SEMICOLON:
                            self._advance()
                        continue
                    statements.append(
                        AssignmentStatement(name=expr, value=value, span=expr.span)
                    )
                else:
                    if self.current.type == TokenType.RBRACE:
                        value = expr
                        break
                    if self.current.type == TokenType.SEMICOLON:
                        while self.current.type == TokenType.SEMICOLON:
                            self._advance()
                        if self.current.type == TokenType.RBRACE:
                            value = expr
                            break
                        statements.append(ExpressionStatement(expression=expr, span=expr.span))
                        continue
                    statements.append(ExpressionStatement(expression=expr, span=expr.span))
                    continue

            while self.current.type == TokenType.SEMICOLON:
                self._advance()

        while self.current.type == TokenType.SEMICOLON:
            self._advance()
        if self.current.type != TokenType.RBRACE:
            raise SwarnaSyntaxError(
                "Expected '}' after block value",
                self.current.span,
                hint="Only the last item in a block value can be an expression; use `let` to name intermediate values or `return` to exit early.",
            )
        self._advance()  # '}'
        if returned_value is not None:
            value = returned_value
        if not statements:
            return value
        return BlockExpression(
            statements=statements,
            value=value,
            span=value.span if value.span is not None else lbrace_token.span,
        )

    def parse_block(self) -> BlockStatement:
        lbrace_token = self.current
        self._expect(TokenType.LBRACE, "Expected '{'", hint="Blocks use `{ ... }`.")
        statements: list[Statement] = []
        while self.current.type != TokenType.RBRACE:
            if self.current.type == TokenType.EOF:
                raise SwarnaSyntaxError(
                    "Expected '}' before end of input",
                    self.current.span,
                    hint="Add a closing `}`.",
                )
            statements.append(self.parse_statement())
            while self.current.type == TokenType.SEMICOLON:
                self._advance()
        self._advance()  # '}'
        return BlockStatement(statements=statements, span=lbrace_token.span)

    def parse_print_statement(self) -> PrintStatement:
        print_token = self.current
        self._advance()  # 'print'
        if self.current.type == TokenType.EQUAL:
            raise SwarnaSyntaxError(
                "`print` is a reserved statement and cannot be assigned",
                print_token.span,
                hint="Use `print(value)` to write output, or choose another name for the variable.",
            )
        values = self._parse_call_arguments(
            "Expected '(' after print",
            "`print` takes one or more comma-separated values: `print(a, b)`.",
            "Expected ')' after print argument",
            "Separate values with commas, and close the call with `)`.",
        )
        return PrintStatement(values=tuple(values), span=print_token.span)

    def parse_binding_statement(self, constant: bool) -> LetStatement:
        keyword_token = self.current
        self._advance()  # 'let' or 'const'
        if not constant and self.current.type == TokenType.IDENTIFIER and self.current.value == "mut":
            raise SwarnaSyntaxError(
                "`let mut` was removed",
                self.current.span,
                hint="Use `let` for a mutable binding or `const` for an immutable one.",
            )
        name_token = self.current
        name = Identifier(
            self._expect_identifier(
                "a variable name",
                "Expected identifier",
                "Provide a non-keyword name after `let` or `const`.",
            ),
            span=name_token.span,
        )
        type_name = None
        if self.current.type == TokenType.COLON:
            self._advance()
            type_name = self.parse_type_annotation(
                "Expected a type after ':'",
                "Use `Int`, `Float`, `String`, `Bool`, `List[T]`, or `Map[K, V]`.",
            )
        self._expect(
            TokenType.EQUAL,
            "Expected '='",
            hint="Bindings use `let name = value` or `let name: Type = value`.",
        )
        value = self.parse_expression()
        return LetStatement(
            name=name,
            value=value,
            constant=constant,
            type_name=type_name,
            span=keyword_token.span,
        )

    def parse_expression(self) -> Expression:
        return self.parse_or()

    def parse_or(self) -> Expression:
        node = self.parse_and()
        while self.current.type in (TokenType.PIPEPIPE, TokenType.KEYWORD_OR):
            op_token = self.current
            self._advance()
            node = BinaryExpression(left=node, operator="||", right=self.parse_and(), span=op_token.span)
        return node

    def parse_and(self) -> Expression:
        node = self.parse_comparison()
        while self.current.type in (TokenType.AMPAMP, TokenType.KEYWORD_AND):
            op_token = self.current
            self._advance()
            node = BinaryExpression(left=node, operator="&&", right=self.parse_comparison(), span=op_token.span)
        return node

    def parse_comparison(self) -> Expression:
        node = self.parse_additive()
        if self.current.type in COMPARISON_TOKENS:
            op_token = self.current
            op = self.current.value
            self._advance()
            right = self.parse_additive()
            if self.current.type in COMPARISON_TOKENS:
                raise SwarnaSyntaxError(
                    "Comparison operators cannot be chained",
                    self.current.span,
                    hint="Write `(a < b) && (b < c)` to combine two comparisons.",
                )
            node = BinaryExpression(left=node, operator=op, right=right, span=op_token.span)
        return node

    def parse_additive(self) -> Expression:
        node = self.parse_term()
        while self.current.type in (TokenType.PLUS, TokenType.MINUS):
            op_token = self.current
            op = self.current.value
            self._advance()
            node = BinaryExpression(left=node, operator=op, right=self.parse_term(), span=op_token.span)
        return node

    def parse_term(self) -> Expression:
        node = self.parse_factor()
        while self.current.type in (TokenType.STAR, TokenType.SLASH, TokenType.SLASHSLASH, TokenType.PERCENT):
            op_token = self.current
            op = self.current.value
            self._advance()
            node = BinaryExpression(left=node, operator=op, right=self.parse_factor(), span=op_token.span)
        return node

    def parse_factor(self) -> Expression:
        if self.current.type in (TokenType.MINUS, TokenType.BANG, TokenType.KEYWORD_NOT):
            op_token = self.current
            op = "-" if self.current.type == TokenType.MINUS else "!"
            self._advance()
            return UnaryExpression(operator=op, operand=self.parse_factor(), span=op_token.span)
        node = self.parse_primary()
        while self.current.type in (TokenType.LBRACKET, TokenType.DOT, TokenType.LPAREN):
            if self.current.type == TokenType.LBRACKET:
                type_arguments = (
                    self._try_parse_type_arguments()
                    if isinstance(node, Identifier)
                    else None
                )
                if type_arguments is not None:
                    node = self.parse_call(node, type_arguments)
                else:
                    node = self.parse_index(node)
            elif self.current.type == TokenType.DOT:
                node = self.parse_field_access(node)
            else:
                node = self.parse_call(node)
        return node

    def parse_primary(self) -> Expression:
        if self.current.type == TokenType.INTEGER:
            token = self.current
            self._advance()
            try:
                if len(token.value) > MAX_INT_DIGITS:
                    raise ValueError("too many digits")
                value = int(token.value)
            except ValueError:
                raise SwarnaSyntaxError(
                    f"Integer literal is too large: {len(token.value)} digits",
                    token.span,
                    hint="Use a shorter literal, or build the value with arithmetic instead.",
                ) from None
            return IntegerLiteral(value, span=token.span)
        if self.current.type == TokenType.FLOAT:
            token = self.current
            self._advance()
            try:
                value = float(token.value)
            except (ValueError, OverflowError):
                raise SwarnaSyntaxError(
                    f"Float literal is not a valid number: {token.value}",
                    token.span,
                    hint="Use a decimal Float literal such as `1.5` or `1e3`.",
                ) from None
            if not math.isfinite(value):
                raise SwarnaSyntaxError(
                    f"Float literal is too large to represent as a finite Float: {token.value}",
                    token.span,
                    hint="Use a smaller value; SWARNA `Float` values must be finite.",
                )
            return FloatLiteral(value, span=token.span)
        if self.current.type == TokenType.STRING:
            token = self.current
            self._advance()
            return StringLiteral(token.value, span=token.span)
        if self.current.type == TokenType.INTERPOLATED_STRING:
            token = self.current
            self._advance()
            return self._build_interpolation(token)
        if self.current.type == TokenType.KEYWORD_TRUE:
            token = self.current
            self._advance()
            return BoolLiteral(True, span=token.span)
        if self.current.type == TokenType.KEYWORD_FALSE:
            token = self.current
            self._advance()
            return BoolLiteral(False, span=token.span)
        if self.current.type == TokenType.KEYWORD_IF:
            return self.parse_if_expression()
        if self.current.type == TokenType.KEYWORD_MATCH:
            return self.parse_match_expression()
        if self.current.type == TokenType.KEYWORD_FN:
            return self.parse_anonymous_function()
        if self.current.type == TokenType.LBRACKET:
            return self.parse_list_literal()
        if self.current.type == TokenType.LBRACE:
            return self.parse_map_literal()
        if self.current.type == TokenType.IDENTIFIER:
            token = self.current
            self._advance()
            callee = Identifier(token.value, span=token.span)
            type_arguments: tuple[TypeAnnotation, ...] = ()
            if (
                self.current.type == TokenType.LBRACKET
                and token.value in self.struct_names
            ):
                parsed = self._try_parse_type_arguments(TokenType.LBRACE)
                if parsed is not None:
                    type_arguments = parsed
            if (
                self.current.type == TokenType.LBRACE
                and token.value in self.struct_names
            ):
                return self.parse_struct_construction(callee, type_arguments)
            if (
                self.current.type == TokenType.DOT
                and token.value in self.enum_names
            ):
                return self.parse_variant_construction(callee)
            return callee
        if self.current.type == TokenType.LPAREN:
            lparen = self.current
            self._advance()
            if self.current.type == TokenType.RPAREN:
                self._advance()
                return UnitLiteral(span=lparen.span)
            node = self.parse_expression()
            self._expect(TokenType.RPAREN, "Expected ')'", hint="Add a closing `)`.")
            return node
        raise SwarnaSyntaxError(
            "Expected expression",
            self.current.span,
            hint="Expected a literal, list, name, function call, or parenthesized expression.",
        )

    def _build_interpolation(self, token) -> Expression:
        """Turn `$"...{expr}..."` into a concatenation of literals and `str(expr)`."""

        raw = token.value
        content_column = token.column + 2
        parts: list[Expression] = []
        literal: list[str] = []

        def flush() -> None:
            if literal:
                parts.append(StringLiteral("".join(literal), span=token.span))
                literal.clear()

        index = 0
        while index < len(raw):
            char = raw[index]
            if char == "\\":
                if index + 1 >= len(raw):
                    raise SwarnaSyntaxError(
                        "Unterminated escape sequence",
                        token.span,
                        hint='Use \\", \\\\, \\n, or \\t.',
                    )
                escape = raw[index + 1]
                if escape not in ESCAPE_SEQUENCES:
                    raise SwarnaSyntaxError(
                        f"Unknown escape sequence '\\{escape}'",
                        token.span,
                        hint='Use \\", \\\\, \\n, or \\t.',
                    )
                literal.append(ESCAPE_SEQUENCES[escape])
                index += 2
                continue
            if char == "{":
                if index + 1 < len(raw) and raw[index + 1] == "{":
                    literal.append("{")
                    index += 2
                    continue
                flush()
                end = self._interpolation_end(raw, index)
                if end is None:
                    raise SwarnaSyntaxError(
                        "Unclosed '{' in interpolated string",
                        token.span,
                        hint="Close the expression with `}`, or use `{{` for a literal brace.",
                    )
                fragment = raw[index + 1 : end]
                if not fragment.strip():
                    raise SwarnaSyntaxError(
                        "Empty expression in interpolated string",
                        token.span,
                        hint="Put a value between the braces, as in `$\"{name}\"`.",
                    )
                parts.append(
                    CallExpression(
                        callee=Identifier("str", span=token.span),
                        arguments=[self._parse_interpolation_fragment(fragment, token, content_column + index + 1)],
                        span=token.span,
                    )
                )
                index = end + 1
                continue
            if char == "}":
                if index + 1 < len(raw) and raw[index + 1] == "}":
                    literal.append("}")
                    index += 2
                    continue
                raise SwarnaSyntaxError(
                    "Unmatched '}' in interpolated string",
                    token.span,
                    hint="Use `}}` for a literal brace, or remove it.",
                )
            literal.append(char)
            index += 1
        flush()

        if not parts:
            return StringLiteral("", span=token.span)
        if len(parts) == 1:
            return parts[0]
        node = parts[0]
        for part in parts[1:]:
            node = BinaryExpression(left=node, operator="+", right=part, span=token.span)
        return node

    @staticmethod
    def _interpolation_end(raw: str, start: int) -> int | None:
        """Find the `}` matching the `{` at ``start``, skipping string literals."""

        depth = 1
        in_string = False
        index = start + 1
        while index < len(raw):
            char = raw[index]
            if in_string:
                if char == "\\":
                    index += 2
                    continue
                if char == '"':
                    in_string = False
                index += 1
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return index
            index += 1
        return None

    def _parse_interpolation_fragment(self, fragment: str, token, column: int) -> Expression:
        nested = Parser(
            Lexer(fragment, token.source_name, line=token.line, column=column),
            max_nesting=self.max_nesting,
        )
        expression = nested.parse_expression()
        if nested.current.type != TokenType.EOF:
            raise SwarnaSyntaxError(
                "Unexpected text in interpolated expression",
                nested.current.span,
                hint="Keep each `{...}` to a single expression.",
            )
        return expression

    def parse_list_literal(self) -> ListLiteral:
        lbracket_token = self.current
        self._expect(
            TokenType.LBRACKET,
            "Expected '['",
            hint="A list is written as `[1, 2, 3]`.",
        )
        elements: list[Expression] = []
        if self.current.type != TokenType.RBRACKET:
            while True:
                elements.append(self.parse_expression())
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RBRACKET:
                        break
                    continue
                break
        self._expect(
            TokenType.RBRACKET,
            "Expected ']' after list elements",
            hint="Close the list with `]`, or separate elements with commas.",
        )
        return ListLiteral(elements=elements, span=lbracket_token.span)

    def parse_map_literal(self) -> MapLiteral:
        lbrace_token = self.current
        self._expect(
            TokenType.LBRACE,
            "Expected '{'",
            hint='A map is written as `{ "key": value }`.',
        )
        entries: list[tuple[Expression, Expression]] = []
        if self.current.type != TokenType.RBRACE:
            while True:
                key = self.parse_expression()
                self._expect(
                    TokenType.COLON,
                    "Expected ':' after map key",
                    hint='Write a map entry as `"key": value`.',
                )
                value = self.parse_expression()
                entries.append((key, value))
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RBRACE:
                        break
                    continue
                break
        self._expect(
            TokenType.RBRACE,
            "Expected '}' after map entries",
            hint="Close the map with `}`, or separate entries with commas.",
        )
        return MapLiteral(entries=entries, span=lbrace_token.span)

    def parse_index(self, collection: Expression) -> IndexExpression:
        lbracket_token = self.current
        self._expect(
            TokenType.LBRACKET,
            "Expected '['",
            hint="Index a list as `values[index]`.",
        )
        if self.current.type == TokenType.RBRACKET:
            raise SwarnaSyntaxError(
                "List index is empty",
                self.current.span,
                hint="Put an Int index inside the brackets, for example `values[0]`.",
            )
        index = None if self.current.type == TokenType.COLON else self.parse_expression()
        end = None
        is_slice = self.current.type == TokenType.COLON
        if is_slice:
            self._advance()
            if self.current.type != TokenType.RBRACKET:
                end = self.parse_expression()
        self._expect(
            TokenType.RBRACKET,
            "Expected ']' after index",
            hint="Close the index with `]`.",
        )
        return IndexExpression(
            collection=collection,
            index=index,
            end=end,
            is_slice=is_slice,
            span=lbracket_token.span,
        )

    def _parse_call_arguments(
        self,
        open_message: str,
        open_hint: str,
        close_message: str,
        close_hint: str,
    ) -> list[Expression]:
        self._expect(TokenType.LPAREN, open_message, hint=open_hint)
        arguments: list[Expression] = []
        if self.current.type != TokenType.RPAREN:
            while True:
                arguments.append(self.parse_expression())
                if self.current.type == TokenType.COMMA:
                    self._advance()
                    if self.current.type == TokenType.RPAREN:
                        break
                    continue
                break
        self._expect(TokenType.RPAREN, close_message, hint=close_hint)
        return arguments

    def parse_call(
        self, callee: Expression, type_arguments: tuple[TypeAnnotation, ...] = ()
    ) -> CallExpression:
        lparen_token = self.current
        arguments = self._parse_call_arguments(
            "Expected '(' after function name",
            "Write a call as `name(arguments)`.",
            "Expected ')' after arguments",
            "Close the call with `)`.",
        )
        return CallExpression(
            callee=callee,
            arguments=arguments,
            type_arguments=type_arguments,
            span=callee.span if callee.span is not None else lparen_token.span,
        )
