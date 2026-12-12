struct Point {
    x: Int,
    y: Int
}

impl Point {
    fn length_squared(self) -> Int {
        self.x * self.x + self.y * self.y
    }
}

let point = Point { x: 3, y: 4 }
print(point.length_squared())

enum Result {
    Ok(Int),
    Failed(String)
}

fn describe(result: Result) -> String {
    match result {
        Ok(value) => $"ok {value}",
        Failed(reason) => $"failed {reason}"
    }
}

print(describe(Result.Ok(7)))
print(describe(Result.Failed("nope")))
