import unittest

from swarna.compiler.codegen.compiler import Compiler
from swarna.compiler.lexer.lexer import Lexer
from swarna.compiler.parser.parser import Parser
from swarna.compiler.semantic.checker import TypeChecker


def compile_source(source: str):
    program = Parser(Lexer(source)).parse_program()
    checker = TypeChecker()
    checker.check(program)
    return Compiler(
        checker.expression_types,
        checker.generic_instantiations,
        checker.generic_call_targets,
    ).compile(program)


class TestGenericCodegen(unittest.TestCase):
    def test_generic_declaration_is_not_emitted_directly(self):
        code = compile_source(
            "fn identity[T](x: T) -> T { x } identity[Int](1)"
        )
        self.assertNotIn("identity", code.functions)
        self.assertIn("@generic:identity:Int", code.functions)

    def test_call_targets_monomorphized_function(self):
        code = compile_source("fn id[T](x: T) -> T { x } id[Int](1)")
        self.assertIn("CALL ('@generic:id:Int', 1)", [repr(ins) for ins in code])

    def test_one_function_per_distinct_instantiation(self):
        code = compile_source("fn id[T](x: T) -> T { x } id(1) id(2.5) id(1)")
        self.assertEqual(
            set(code.functions), {"@generic:id:Int", "@generic:id:Float"}
        )

    def test_instantiated_parameter_annotation_is_float(self):
        code = compile_source("fn id[T](x: T) -> T { x } id[Float](1)")
        function = code.functions["@generic:id:Float"]
        self.assertEqual(function.parameter_annotations[0].name, "Float")


if __name__ == "__main__":
    unittest.main()
