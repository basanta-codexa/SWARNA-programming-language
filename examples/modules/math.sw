pub fn square(x: Int) -> Int {
    x * x
}

pub fn average(values: List[Int]) -> Float {
    if len(values) == 0 {
        0.0
    } else {
        float(sum(values)) / float(len(values))
    }
}

pub struct Point {
    x: Int,
    y: Int
}

impl Point {
    fn distance_squared(self, other: Point) -> Int {
        square(self.x - other.x) + square(self.y - other.y)
    }
}
