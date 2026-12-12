import unittest
from dataclasses import FrozenInstanceError

from swarna.compiler.ast.nodes import TypeAnnotation
from swarna.compiler.diagnostics import SourceSpan
from swarna.compiler.hir.nodes import (
    HirAssign,
    HirBinary,
    HirBlock,
    HirCall,
    HirConvertIntToFloat,
    HirExpression,
    HirIndex,
    HirLiteral,
    HirProgram,
    HirStatement,
    HirVariable,
    unit_type,
)


SPAN = SourceSpan(1, 1)
INT = TypeAnnotation("Int", [])
FLOAT = TypeAnnotation("Float", [])


class TestHirNodes(unittest.TestCase):
    def test_nodes_are_frozen(self):
        node = HirLiteral(SPAN, INT, 1)
        with self.assertRaises(FrozenInstanceError):
            node.value = 2

    def test_expression_carries_span_and_resolved_type(self):
        node = HirLiteral(SPAN, FLOAT, 1.5)
        self.assertEqual(node.span, SPAN)
        self.assertEqual(node.type, FLOAT)

    def test_variable_carries_symbol_id(self):
        node = HirVariable(SPAN, INT, "x", 7)
        self.assertEqual(node.name, "x")
        self.assertEqual(node.symbol, 7)

    def test_call_distinguishes_builtin_from_user_function(self):
        builtin = HirCall(SPAN, INT, "upper", (HirLiteral(SPAN, INT, 1),), True)
        user = HirCall(SPAN, INT, "double", (), False, symbol=3)
        self.assertTrue(builtin.is_builtin)
        self.assertIsNone(builtin.symbol)
        self.assertFalse(user.is_builtin)
        self.assertEqual(user.symbol, 3)

    def test_conversion_and_index_are_expressions(self):
        literal = HirLiteral(SPAN, INT, 1)
        self.assertIsInstance(HirConvertIntToFloat(SPAN, FLOAT, literal), HirExpression)
        self.assertIsInstance(HirIndex(SPAN, INT, literal, literal), HirExpression)

    def test_statements_carry_span_and_unit_type(self):
        literal = HirLiteral(SPAN, INT, 1)
        statement = HirAssign(SPAN, unit_type(), "x", 1, literal)
        self.assertIsInstance(statement, HirStatement)
        self.assertEqual(statement.span, SPAN)
        self.assertEqual(statement.type, unit_type())
        self.assertEqual(unit_type().name, "Unit")

    def test_program_holds_a_tuple_of_statements(self):
        statement = HirBlock(SPAN, unit_type(), ())
        program = HirProgram(SPAN, unit_type(), (statement,))
        self.assertIsInstance(program.statements, tuple)
        self.assertEqual(program.statements, (statement,))

    def test_binary_node_keeps_operand_types(self):
        left = HirLiteral(SPAN, INT, 1)
        right = HirLiteral(SPAN, FLOAT, 2.0)
        node = HirBinary(SPAN, FLOAT, left, "+", right)
        self.assertEqual(node.left.type, INT)
        self.assertEqual(node.right.type, FLOAT)


if __name__ == "__main__":
    unittest.main()
