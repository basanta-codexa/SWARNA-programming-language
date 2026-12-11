# Grade report task

You are covering for a teacher who needs a grade report. The file
`grades.csv` has three assignments for each student:

```text
student,assignment,score
Ada,Quiz 1,92
...
```

Write a SWARNA program that prints:

- each student's average score, rounded to one decimal place;
- the letter grade for that average;
- the average across all students, also to one decimal place.

Use these cutoffs:

| Average | Grade |
| --- | --- |
| 90 or above | A |
| 80 to 89.9 | B |
| 70 to 79.9 | C |
| 60 to 69.9 | D |
| below 60 | F |

The order of the students does not matter. If you have time, print them from
highest average to lowest.

When the report works, run it again on `grades-broken.csv`. One score in that
file is incomplete. Use what SWARNA tells you to find the bad cell, replace it
with `94`, and run the report again.

## Ground rules

- Think aloud: say what you are looking at, what you expect, and what confuses
  you.
- The tutorial and standard library are available. Use them as you normally
  would.
- Ask the facilitator for help only if the environment is broken (the server
  will not start, the file is in the wrong folder, or a command is missing).
- You are testing the language, not being tested yourself. Stopping is a valid
  result.
