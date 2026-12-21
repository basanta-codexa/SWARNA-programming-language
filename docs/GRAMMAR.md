# SWARNA Grammar

**Version:** 0.9.0

This is an EBNF description of the syntax accepted by the parser. It is
descriptive, not a parser generator grammar. The [language
specification](LANGUAGE_SPEC.md) defines the meaning of the constructs.

## 1. Notation

- `{ x }` means zero or more repetitions of `x`.
- `[ x ]` means optional `x`.
- `x | y` means either `x` or `y`.
- `"text"` is a literal token.
- Names in angle brackets, such as `<identifier>`, refer to lexical tokens.
- Semicolons are optional statement separators. Empty statements are allowed.

## 2. Lexical grammar

```ebnf
<letter>          = "A".."Z" | "a".."z" ;
<digit>           = "0".."9" ;
<identifier>      = ( <letter> | "_" ) { <letter> | <digit> | "_" } ;
<integer>         = <digit> { <digit> } ;
<float>           = <digit> { <digit> } "." <digit> { <digit> } ;
<string>          = '"' { <escape> | <string-char> } '"' ;
<interpolated>    = '$' '"' { <interpolated-char> } '"' ;
<escape>          = "\\" ( '"' | "\\" | "n" | "t" ) ;
<string-char>     = ? any character except '"', "\\", newline, or carriage return ? ;
<comment>         = "#" { ? any character except newline ? } [ newline ] ;
<whitespace>      = ? any Unicode whitespace ? ;
```

Identifiers are ASCII only. Integer literals may contain at most 4300 digits.
Float literals require at least one digit before and after the dot. Exponent
notation is not part of the grammar.

An interpolated string contains literal text, escapes, `{{`, `}}`, and
`{ expression }` holes. A hole may contain nested braces and string literals,
but it must contain exactly one expression. Interpolated strings cannot span
physical lines.

### 2.1 Keywords

```text
let const true false if else elif while for in break continue return
throw try catch fn from import pub struct enum impl match and or not
```

`print` is reserved as a statement form.

### 2.2 Operators and punctuation

```text
= == != ! < <= > >= && || + - * / // % += -= *= /= //= %=
( ) { } [ ] ; : , . -> =>
```

## 3. Programs and statements

```ebnf
<program>         = { <statement> [ ";" ] } EOF ;

<statement>       = <import>
                  | <public-declaration>
                  | <binding>
                  | <if-statement>
                  | <while-statement>
                  | <for-statement>
                  | <break-statement>
                  | <continue-statement>
                  | <return-statement>
                  | <throw-statement>
                  | <try-statement>
                  | <function-declaration>
                  | <struct-declaration>
                  | <enum-declaration>
                  | <impl-declaration>
                  | <match-statement>
                  | <print-statement>
                  | <assignment>
                  | <expression-statement> ;

<import>          = "from" <identifier> "import" ( "*" | <identifier> { "," <identifier> } ) ;
<public-declaration> = "pub" ( <binding> | <function-declaration>
                             | <struct-declaration> | <enum-declaration> ) ;

<binding>         = ( "let" | "const" ) <identifier> [ ":" <type> ] "=" <expression> ;

<break-statement> = "break" ;
<continue-statement> = "continue" ;
<return-statement> = "return" [ <expression> ] ;
<throw-statement> = "throw" <expression> ;

<print-statement> = "print" "(" [ <expression> { "," <expression> } [ "," ] ] ")" ;

<match-statement> = <match-expression> ;

<expression-statement> = <expression> ;

<assignment>      = <assignment-target> ( "=" | "+=" | "-=" | "*="
                                        | "/=" | "//=" | "%=" ) <expression> ;
<assignment-target> = <identifier> { <index-suffix> | <field-suffix> } ;
```

Assignments are statements. A compound assignment is equivalent to reading the
target, applying the corresponding binary operator, and assigning the result.

### 3.1 Control flow

```ebnf
<if-statement>    = "if" <expression> <block>
                    { "elif" <expression> <block> }
                    [ "else" ( <block> | <if-statement> ) ] ;

<while-statement> = "while" <expression> <block> ;

<for-statement>   = "for" <identifier> "in" <expression> <block> ;

<try-statement>   = "try" <block> "catch" <identifier> <block> ;

<block>           = "{" { <statement> [ ";" ] } "}" ;
```

`elif` is equivalent to `else if`. A statement-form `if` may omit `else`.
A `block` is a statement block; its value is `()`.

### 3.2 Declarations

```ebnf
<function-declaration> = "fn" <identifier> [ <type-parameters> ]
                         "(" [ <parameter-list> ] ")"
                         [ "->" <type> ] <block-expression> ;

<type-parameters> = "[" <identifier> { "," <identifier> } [ "," ] "]" ;
<type-arguments>  = "[" <type> { "," <type> } [ "," ] "]" ;

<parameter-list>  = <parameter> { "," <parameter> } [ "," ] ;
<parameter>       = <identifier> [ ":" <type> ] ;

<struct-declaration> = "struct" <identifier> [ <type-parameters> ]
                       "{" { <field> [ "," ] } "}" ;
<field>           = <identifier> ":" <type> ;

<enum-declaration> = "enum" <identifier>
                     "{" { <variant> [ "," ] } "}" ;
<variant>         = <identifier> [ "(" <type> ")" ] ;

<impl-declaration> = "impl" <identifier> "{" { <function-declaration> [ ";" ] } "}" ;
```

Struct fields and enum variants may be separated by commas or by whitespace.
A trailing comma is allowed there and in type parameter lists, type argument
lists, parameter lists, calls, and print. Imports have no closing delimiter in
a newline-insensitive language, so a trailing comma is not accepted there.
Anonymous functions require typed parameters and a return type; named functions
do not.

Struct and enum declarations may appear anywhere at the top level. Construction
may appear before the declaration in the same file; imported declarations are
known before parsing as well.

## 4. Types

```ebnf
<type>            = <identifier> [ "[" <type> { "," <type> } [ "," ] "]" ] ;
```

A trailing comma is allowed in a type argument list. The built-in type names are
`Int`, `Float`, `Bool`, `String`, `Unit`, `List`, `Map`, and `Function`.
User-defined structs and enums use their declared names. Valid forms include:

```text
Int
List[Int]
Map[String, Float]
List[Map[String, Int]]
Function[Int, Int]
Box[String]
```

## 5. Expressions

```ebnf
<expression>      = <or-expression> ;

<or-expression>   = <and-expression> { ( "||" | "or" ) <and-expression> } ;
<and-expression>  = <comparison> { ( "&&" | "and" ) <comparison> } ;

<comparison>      = <additive> [ ( "==" | "!=" | "<" | "<=" | ">" | ">=" ) <additive> ] ;

<additive>        = <term> { ( "+" | "-" ) <term> } ;
<term>            = <factor> { ( "*" | "/" | "//" | "%" ) <factor> } ;
<factor>          = ( "-" | "!" | "not" ) <factor> | <postfix> ;

<postfix>         = <primary> { <call-suffix> | <index-suffix> | <field-suffix> } ;

<primary>         = <integer>
                  | <float>
                  | <string>
                  | <interpolated>
                  | "true"
                  | "false"
                  | "(" ")"
                  | "(" <expression> ")"
                  | <identifier>
                  | <struct-construction>
                  | <variant-construction>
                  | <if-expression>
                  | <match-expression>
                  | <anonymous-function>
                  | <list-literal>
                  | <map-literal> ;

<call-suffix>     = "(" [ <expression> { "," <expression> } [ "," ] ] ")" ;
<index-suffix>    = "[" <expression> "]" ;
<field-suffix>    = "." <identifier> ;
```

A call may include explicit type arguments when the callee is an identifier:

```ebnf
<typed-call>      = <identifier> <type-arguments>
                    "(" [ <expression> { "," <expression> } [ "," ] ] ")" ;
```

`<typed-call>` is an alternative form of `<postfix>` parsed only when the
bracketed text is a type argument list followed by `(`.

Comparisons are non-associative: `a < b < c` is a syntax error. Use
`(a < b) && (b < c)`.

### 5.1 Literals and construction

```ebnf
<list-literal>    = "[" [ <expression> { "," <expression> } [ "," ] ] "]" ;

<map-literal>     = "{" [ <map-entry> { "," <map-entry> } [ "," ] ] "}" ;
<map-entry>       = <expression> ":" <expression> ;

<struct-construction> = <identifier> [ <type-arguments> ]
                        "{" [ <field-init> { "," <field-init> } [ "," ] ] "}" ;
<field-init>      = <identifier> ":" <expression> ;

<variant-construction> = <identifier> "." <identifier>
                         [ "(" <expression> ")" ] ;
```

`{ ... }` at the start of a primary expression is a map literal, not a block.
Block expressions are only introduced by `fn`, `if`, `else`, `elif`, `match`
arms, and other constructs that explicitly require a block.

`<struct-construction>` is recognized only when the leading identifier names a
declared struct (including one declared later in the same file) and the next
token is `{`. `<variant-construction>` is recognized only when the leading
identifier names a declared enum and the next token is `.`.

### 5.2 `if` expression

```ebnf
<if-expression>   = "if" <expression> <block-expression>
                    "else" ( <block-expression> | <if-expression> ) ;
```

An `if` expression requires a final `else`. `elif` may be used in place of
`else if`:

```ebnf
<if-expression>   = "if" <expression> <block-expression>
                    { "elif" <expression> <block-expression> }
                    "else" <block-expression> ;
```

### 5.3 `match` expression

```ebnf
<match-expression> = "match" <expression>
                     "{" { <match-arm> [ "," ] } "}" ;
<match-arm>       = <pattern> "=>" <expression> ;
<pattern>         = "_"
                  | <identifier>
                  | <identifier> "(" <identifier> ")" ;
```

### 5.4 Anonymous functions

```ebnf
<anonymous-function> = "fn" "(" [ <parameter-list> ] ")"
                       "->" <type> <block-expression> ;
```

Every parameter of an anonymous function must have a type, and the return type
is required.

### 5.5 Block expressions

```ebnf
<block-expression> = "{" { <statement> [ ";" ] }
                     [ <expression> [ ";" ] ] "}" ;
```

A block expression evaluates its statements in order and produces the final
expression. If there is no final expression, it produces `()`. `return` may
exit the enclosing function early and may be followed by other statements; the
return value determines the block's type when a direct `return` is present.
Only one final expression is allowed; use `let` to name intermediate values.
A trailing `if` with a final `else` produces a value, while a trailing `if`
without a final `else` is a statement and the block produces `()`.

## 6. Complete operator table

From lowest to highest precedence:

| Precedence | Form | Associativity |
| --- | --- | --- |
| 1 | `a \|\| b`, `a or b` | Left |
| 2 | `a && b`, `a and b` | Left |
| 3 | `a == b`, `a != b`, `a < b`, `a <= b`, `a > b`, `a >= b` | Non-associative |
| 4 | `a + b`, `a - b` | Left |
| 5 | `a * b`, `a / b`, `a // b`, `a % b` | Left |
| 6 | `-a`, `!a`, `not a` | Right |
| 7 | `f(...)`, `a[i]`, `a[start:end]`, `a.field` | Left |

## 7. Parsing notes

- Semicolons separate statements and may be repeated.
- Newlines have no syntactic role.
- `else if` and `elif` are equivalent.
- `and`, `or`, and `not` are aliases for `&&`, `||`, and `!`.
- `if` at statement position produces a statement; `if` in an expression
  position produces an expression and requires `else`.
- A leading `{` in an expression position is always a map literal.
- A list index or slice must not be empty: `a[]` is invalid. `a[:]`, `a[1:]`,
  and `a[:2]` are valid slices.
- Map and list literals, calls, print, parameter lists, and type parameter and
  type argument lists allow trailing commas. Imports do not.
