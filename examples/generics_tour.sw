# Generics: one definition, many concrete types.
#
# Type arguments can be explicit (`Box[String] { ... }`) or inferred from the
# values you pass (`Box { value: 42 }`). SWARNA monomorphizes each call site,
# so the interpreter and the VM both run concrete, type-specialized code.

struct Box[T] {
    value: T
}

fn identity[T](value: T) -> T {
    value
}

fn unwrap[T](box: Box[T]) -> T {
    box.value
}

let number = Box { value: 42 }
let label = Box[String] { value: "SWARNA" }

print(unwrap(number))
print(unwrap(label))
print(identity(3.5))
print(identity("inferred"))
