import unittest

from swarna.compiler.diagnostics import SwarnaSemanticError
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import Type, TypeChecker


def check(source: str) -> TypeChecker:
    checker = TypeChecker()
    checker.check(Parser(Lexer(source)).parse_program())
    return checker


class TestIfBranchEnvironments(unittest.TestCase):
    def test_if_branch_does_not_see_sibling_declaration(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'x'"):
            check("if true { let x = 1 } else { x = 2 }")

    def test_else_branch_does_not_see_then_declaration(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'x'"):
            check("if true { let x = 1 } else { print(x) }")

    def test_compatible_if_declarations_merge(self):
        checker = check("if true { let x = 1 } else { let x = 2 } print(x)")
        self.assertIs(checker.env["x"].type, Type.INT)

    def test_if_declarations_unify_numeric_types(self):
        checker = check("if true { let x = 1 } else { let x = 2.0 } print(x)")
        self.assertIs(checker.env["x"].type, Type.FLOAT)

    def test_if_declarations_must_agree_on_mutability(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError, "incompatible mutability"
        ):
            check("if true { const x = 1 } else { let x = 2 } print(x)")

    def test_incompatible_if_declarations_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "Branches declare 'x' with incompatible types Int and String",
        ):
            check('if true { let x = 1 } else { let x = "s" } print(x)')

    def test_if_branch_map_refinement_merges_with_implicit_else(self):
        checker = check('let m = {} if true { m["a"] = 1 } print(m["a"])')
        self.assertEqual(
            checker.env["m"].type, Type.map_of(Type.STRING, Type.INT)
        )

    def test_conflicting_if_map_refinements_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "incompatible types Map\\[String, Int\\] and Map\\[String, String\\]",
        ):
            check('let m = {} if true { m["a"] = 1 } else { m["a"] = "s" }')


class TestIfExpressionBranchEnvironments(unittest.TestCase):
    def test_if_expression_branches_are_independent(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'y'"):
            check("let z = if true { let y = 1 y } else { y }")

    def test_compatible_if_expression_declarations_merge(self):
        checker = check(
            "let z = if true { let y = 1 y } else { let y = 2 y } print(y)"
        )
        self.assertIs(checker.env["y"].type, Type.INT)
        self.assertIs(checker.env["z"].type, Type.INT)

    def test_incompatible_if_expression_declarations_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "Branches declare 'y' with incompatible types Int and String",
        ):
            check('let z = if true { let y = 1 0 } else { let y = "s" 0 }')

    def test_conflicting_if_expression_map_refinements_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "incompatible types Map\\[String, Int\\] and Map\\[String, String\\]",
        ):
            check(
                'let m = {} let z = if true { m["a"] = 1 0 } '
                'else { m["a"] = "s" 0 }'
            )


class TestMatchBranchEnvironments(unittest.TestCase):
    def test_match_arm_does_not_see_sibling_declaration(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'y'"):
            check(
                "enum E { A, B } let z = match E.A { "
                "A => if true { let y = 1 y } else { 2 }, B => y }"
            )

    def test_compatible_match_arm_declarations_merge(self):
        checker = check(
            "enum E { A, B } let z = match E.A { "
            "A => if true { let y = 1 y } else { let y = 2 y }, "
            "B => if true { let y = 3 y } else { let y = 4 y } } print(y)"
        )
        self.assertIs(checker.env["y"].type, Type.INT)

    def test_incompatible_match_arm_declarations_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "Branches declare 'y' with incompatible types Int and String",
        ):
            check(
                "enum E { A, B } let z = match E.A { "
                "A => if true { let y = 1 0 } else { let y = 2 0 }, "
                'B => if true { let y = "s" 0 } else { let y = "t" 0 } }'
            )

    def test_pattern_binding_does_not_leave_outer_type_shadowed(self):
        checker = check(
            'let v = "outer" enum Box { V(Int) } '
            "let n = match Box.V(1) { V(v) => v } print(v)"
        )
        self.assertIs(checker.env["v"].type, Type.STRING)

    def test_pattern_binding_is_not_declared_after_match(self):
        checker = check(
            "enum Box { V(Int) } let n = match Box.V(1) { V(v) => v } "
            "let v = 2 print(v)"
        )
        self.assertIs(checker.env["v"].type, Type.INT)


class TestTryCatchBranchEnvironments(unittest.TestCase):
    def test_try_branch_does_not_see_catch_binding(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'e'"):
            check("try { print(e) } catch e { print(e) }")

    def test_catch_branch_does_not_see_try_declaration(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'x'"):
            check('try { let x = 1 throw "e" } catch e { print(x) }')

    def test_compatible_try_and_catch_declarations_merge(self):
        checker = check("try { let x = 1 } catch e { let x = 2 } print(x)")
        self.assertIs(checker.env["x"].type, Type.INT)

    def test_incompatible_try_and_catch_declarations_are_rejected(self):
        with self.assertRaisesRegex(
            SwarnaSemanticError,
            "Branches declare 'x' with incompatible types Int and String",
        ):
            check('try { let x = 1 } catch e { let x = "s" }')

    def test_catch_binding_does_not_merge_into_outer_scope(self):
        with self.assertRaisesRegex(SwarnaSemanticError, "Undefined name 'e'"):
            check('try { throw "boom" } catch e { print(e) } print(e)')

    def test_catch_binding_restores_shadowed_outer_type(self):
        checker = check(
            'let e = 1 try { throw "boom" } catch e { print(e) } print(e)'
        )
        self.assertIs(checker.env["e"].type, Type.INT)


class TestBranchErrorRecovery(unittest.TestCase):
    def test_branch_error_does_not_leak_partial_declaration(self):
        checker = TypeChecker()
        errors = checker.check_all(
            Parser(Lexer("if true { let bad = missing } let bad = 1")).parse_program()
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("Undefined name 'missing'", str(errors[0]))


if __name__ == "__main__":
    unittest.main()
