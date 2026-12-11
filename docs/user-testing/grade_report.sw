# Reference solution for the user-testing task. Do not show this to
# participants. Run it in the folder that contains grades.csv.
fn letter_grade(score: Float) -> String {
    if score >= 90.0 {
        "A"
    } else if score >= 80.0 {
        "B"
    } else if score >= 70.0 {
        "C"
    } else if score >= 60.0 {
        "D"
    } else {
        "F"
    }
}

let rows = read_csv("grades.csv", {
    student: String,
    assignment: String,
    score: Float,
})

let averages = rows.group_by("student").mean("score")
let total = 0.0

for student in averages {
    let average = averages[student]
    total += average
    print($"{student}: {round(average * 10.0) / 10.0} ({letter_grade(average)})")
}

print($"class average: {round(total / float(len(averages)) * 10.0) / 10.0}")
