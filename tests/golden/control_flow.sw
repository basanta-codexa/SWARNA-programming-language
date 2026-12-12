fn classify(n: Int) -> String {
    if n < 0 {
        "negative"
    } elif n == 0 {
        "zero"
    } else {
        "positive"
    }
}

for n in [-1, 0, 1] {
    print(classify(n))
}

let total = 0
let index = 0
while index < 5 {
    index += 1
    if index == 3 {
        continue
    }
    total += index
}
print(total)
