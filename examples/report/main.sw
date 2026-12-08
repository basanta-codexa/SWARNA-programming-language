from summary import summarize, summary_json

let rows = read_csv("examples/report/sales.csv", {
    team: String,
    amount: Float
})

let totals: Map[String, Float] = {}
let counts: Map[String, Int] = {}

for row in rows {
    let team = row["team"]
    totals[team] = get(totals, team, 0.0) + row["amount"]
    counts[team] = get(counts, team, 0) + 1
}

let teams: List[Json] = []
for team in totals {
    let summary = summarize(team, totals[team], counts[team])
    append(teams, summary_json(summary))
}

let report = Json.Object({
    "row_count": Json.Number(float(len(rows))),
    "teams": Json.Array(teams)
})

let output = to_json(report)
write_file("examples/report/report.json", output)
print(output)
