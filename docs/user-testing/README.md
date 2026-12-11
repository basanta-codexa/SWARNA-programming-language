# User testing

The next feature should come from watching someone try a real task, not from
adding to the feature list. This folder is the kit for that: a grade-report
task, a run sheet, an observation checklist, and a feedback form.

The goal is ten sessions with people who are not already SWARNA users:

- three teachers, tutors, or teaching assistants (the primary user);
- four classmates or new programmers;
- three analysts or engineers who write scripts but do not maintain a language.

Each session takes about 25 minutes. The point is to find where people stop,
not to demonstrate the language. If a participant struggles, that is the
result.

## Materials

| File | Use |
| --- | --- |
| [task.md](task.md) | Hand this to the participant. It describes the grade task. |
| [facilitator.md](facilitator.md) | Your run sheet and observation checklist. |
| [feedback.md](feedback.md) | Post-session questions. Copy them into your notes. |
| [grades.csv](grades.csv) | Clean sample data: three assignments for four students. |
| [grades-broken.csv](grades-broken.csv) | The same data with one score replaced by `n/a`. |
| [grade_report.sw](grade_report.sw) | A working reference solution. Do not show it to participants. |

## Before the session

Pick one way for the participant to run SWARNA:

1. **Browser playground.** From the repository root run
   `python -m http.server -d playground 8000` and open
   <http://localhost:8000>. This needs no install and is the lowest-friction
   option. Use it if the participant is joining remotely.
2. **Standalone binary.** Download the build for their platform from the
   [v0.8.0 release](https://github.com/basanta-codexa/SWARNA-programming-language/releases/tag/v0.8.0).
3. **From source.** Follow the source install in the
   [README](../../README.md#installation) and use `python -m swarna run FILE`.

Create a temporary folder with `grades.csv` and `grades-broken.csv` in it, and
start the participant's shell or playground there. Check that
`grade_report.sw` runs on both the interpreter and the VM before the session.
Delete any output files between sessions.

Ask for permission to take notes and to quote anonymized comments. Do not
record names, faces, or real student data. The sample CSV is synthetic.

## Session outline

| Time | Step |
| --- | --- |
| 0-3 min | Welcome, consent, and a one-sentence description: "SWARNA is a small language for data tasks with errors that point at the problem." |
| 3-5 min | Let the participant open the tutorial or standard library. Answer no questions about the task itself. |
| 5-20 min | The participant attempts [task.md](task.md) while thinking aloud. You observe and take notes. |
| 20-23 min | Point them at `grades-broken.csv` and ask them to make the program run again. |
| 23-25 min | Debrief with [feedback.md](feedback.md). Stop at 25 minutes even if the task is unfinished. |

## Rules during the task

- Ask the participant to say what they are looking at and what they expect.
- Do not teach syntax, name a function, or point at a line. The diagnostic is
  part of what is being tested.
- If they ask "is this right?", answer "what do you think?" and write down the
  question.
- If they are stuck for five minutes with no progress, ask them to say where
  they are stuck, then let them stop. A stop is a finding.
- Only intervene for a broken environment (server down, wrong folder, missing
  binary). Note the intervention.
- Write exact quotes for confusion. "I don't know where the file is" is more
  useful than "file handling was confusing."

## What to record

Use one copy of [feedback.md](feedback.md) per session. In addition, record:

- path used (playground, binary, source) and engine (interpreter or VM);
- time to first successful run, and whether the task was completed;
- the first confusing moment, with the participant's words;
- whether the `n/a` diagnostic identified the file, row, column, and value;
- what they tried before reading the error, and what they did after;
- any Python habit they brought with them (`for i in range`, `open`, `try`);
- the one change they asked for first.

Keep raw notes private. After each session, open a GitHub issue with the
`user-testing` label containing only the anonymized summary. Do not attach the
CSV or anything that identifies a person.

## Recruitment

Short message for a teacher or tutor:

> I am testing a small programming language for grade reports. Could I watch
> you spend 20 minutes on a sample grade task and tell me where it gets
> confusing? You do not need to prepare anything, and the data is fake. I am
> testing the language, not you.

Short message for a classmate:

> I built a language for data scripts and I need honest first impressions.
> Could you try a 20-minute CSV task while I take notes? No prior knowledge
> needed, and I will not help you solve it.

## After ten sessions

Tally the sessions in a table:

| Participant | Background | Completed | Time to run | First blocker | Diagnostic helped? | Would reuse? |
| --- | --- | --- | --- | --- | --- | --- |

Then:

1. Group the blockers by cause: discovery, syntax, types, standard library,
   error wording, or environment.
2. Turn every repeated blocker into an issue, with the quote and the smallest
   change that would have unblocked the person.
3. Update the roadmap in [POSITIONING.md](../POSITIONING.md) with what the
   sessions changed. If the evidence contradicts the plan, change the plan.
4. Re-run one session after the fixes. A fix is not done until a new person
   gets past the old blocker without help.

The target is ten completed sessions, not ten compliments. Record the
unflattering ones; they are the reason to run the study.
