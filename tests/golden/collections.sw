let values = [3, 1, 2]
append(values, 4)
values[0] = 9
print(values)
print(first(values), last(values), sum(values))
print(values[1:3])

let scores: Map[String, Int] = {"Ada": 92, "Grace": 85}
scores["Linus"] = 77
print(scores)
print(get(scores, "missing", 0))
for name in scores {
    print(name)
}
