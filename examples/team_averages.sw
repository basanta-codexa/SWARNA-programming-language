# Group rows and average a column without hand-written maps or loops.
let rows = read_csv("examples/scores.csv", {
    name: String,
    team: String,
    score: Float,
})

let averages = rows.group_by("team").mean("score")
print(averages)
