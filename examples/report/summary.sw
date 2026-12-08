pub struct TeamSummary {
    team: String,
    total: Float,
    count: Int,
    average: Float
}

pub fn summarize(team: String, total: Float, count: Int) -> TeamSummary {
    TeamSummary {
        team: team,
        total: total,
        count: count,
        average: total / float(count)
    }
}

pub fn summary_json(summary: TeamSummary) -> Json {
    Json.Object({
        "team": Json.Text(summary.team),
        "total": Json.Number(summary.total),
        "count": Json.Number(float(summary.count)),
        "average": Json.Number(summary.average)
    })
}
