fn risky(n: Int) -> Int {
    if n == 0 {
        throw "zero"
    }
    n
}

try {
    print(risky(2))
    print(risky(0))
} catch message {
    print($"caught: {message}")
}
print("done")
