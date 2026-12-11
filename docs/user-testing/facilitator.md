# Facilitator run sheet

Keep this open during the session. The participant gets only
[task.md](task.md).

## Setup checklist

- [ ] Temporary folder contains `grades.csv` and `grades-broken.csv`.
- [ ] Participant can run SWARNA: playground open, binary on `PATH`, or source
      checkout ready.
- [ ] `grade_report.sw` runs end to end on both engines (your check only).
- [ ] Notes file is ready and named without the participant's real name.
- [ ] Console or terminal font is large enough for the participant to read.
- [ ] No real student data is visible anywhere on screen.

## Opening script

> Thanks for helping. I am testing a small language for data tasks. I want to
> see where it helps and where it gets in the way, so please think aloud and be
> blunt. I am testing the language, not you. I will take notes and may quote
> you without your name. Is that okay?

Then:

> Here is the task. You have about fifteen minutes. The tutorial and standard
> library are open if you want them. I cannot help with the task itself, but
> tell me if something in the setup is broken.

Start a timer when they open the file.

## Observation checklist

Copy this into the notes and fill it in as you watch.

**Environment**

- Path: playground / binary / source
- Engine: interpreter / VM / both
- Time to first run:
- Any setup intervention:

**First five minutes**

- What did they read first? (task, tutorial, standard library, example)
- First action:
- First confusion, exact words:
- Did they look for a way to read a CSV? How?
- Did they try a Python habit? Which one?

**During the task**

- Time to first successful output:
- Did they use `read_csv` with a schema, or read the file another way?
- Did they find `group_by` and `mean`, or write their own loop?
- Where did they spend the longest?
- Did they ask for confirmation? What did they ask?
- Did they read an error message, or change code first?
- Did they recover without help? How long did it take?

**The broken file**

- Did the diagnostic name the file, row, column, and value?
- Did they read the hint?
- Did they fix the cell directly, or change the program?
- Exact words after the error:

**Wrap-up**

- Task result: complete / partial / stopped
- Total time:
- The one change they asked for first:
- Would they use it for a real task? For what?

## Prompts that do not teach

Use these instead of hints:

- "What are you looking at right now?"
- "What do you expect that line to do?"
- "What would you try next?"
- "Does the message tell you where to look?"
- "You have been here a few minutes. Where are you stuck?"

Do not say: "use `read_csv`", "add a type annotation", "that is a map", or
"look at line 12." If they ask whether something is correct, ask what they
think and write the question down.

## When to stop

Stop the task early if:

- the environment is broken and cannot be fixed in two minutes;
- the participant is distressed or no longer willing to think aloud;
- twenty minutes have passed. The debrief is more valuable than a finished
  program.

Mark the session as stopped and record why. Do not count a stopped session as
a failed participant.

## Immediately after

1. Fill in [feedback.md](feedback.md) while the session is fresh.
2. Write the anonymized summary as a GitHub issue labeled `user-testing`.
3. Delete generated files and reset the temporary folder.
4. If a fix is obvious and small, open a separate issue; do not fix it during
   the session.
