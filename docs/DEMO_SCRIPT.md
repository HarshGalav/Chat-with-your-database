# 2-minute demo video script

Record at 1280×800 in light mode, browser zoom 110%. Keep a terminal ready for the last scene. Times are cumulative.

## 0:00–0:12 Hook

**Screen:** login page.
**Say:** "This is a chat-with-your-database app. You ask a question in plain English and get the answer as a table, a chart, and the exact SQL behind it. The interesting part is that it's safe to point an LLM at a real database."

**Do:** click **Try the demo**.

## 0:12–0:40 A real question

**Do:** click the example "How many loans are 90+ days overdue?"
**Say:** "You can watch it work: it picks the relevant tables, writes SQL, runs it, and summarizes only the rows that came back."
**Do:** when the answer lands, open **SQL**.
**Say:** "The answer is 3,215, and here is the query that produced it. No black box."

## 0:40–1:00 Charts and follow-ups

**Do:** type "Total loan principal disbursed per month", then Enter.
**Say:** "Charts are chosen by plain code from the column types, not by the model: a date and a number gives a line, a category and a number gives a bar."
**Do:** hover the line, toggle **Table**, click **CSV**.
**Say (if the one-line summary is off, as it can be with a 3B model):** "The summary is the weakest part on a small model, which is why the table and SQL are always right next to it."

## 1:00–1:25 Safety

**Do:** open **SQL**, then **Edit SQL**. Replace it with `DELETE FROM lending.loans` and click **Run**.
**Say:** "Edited SQL goes through the same checks as the model's SQL, and it's refused. That's one of four layers: a sqlglot validator that allows exactly one SELECT on allowlisted tables and functions, a read-only transaction with a 5-second timeout, and a database role that can only SELECT. There's a test proving the role blocks writes even with the validator bypassed, plus 78 attack tests."

## 1:25–1:40 Honesty

**Do:** ask "How many employees work at each branch?"
**Say:** "When the data can't answer, the goal is to say so rather than guess. The small local model doesn't always manage it, and the eval measures exactly how often."

## 1:40–2:00 Evidence

**Screen:** `eval/RESULTS.md` in the editor.
**Say:** "Everything runs on a free 3-billion-parameter model on an 8 GB laptop. I evaluated 80 questions with gold SQL, comparing result sets, not SQL text, and ran an ablation: schema only, plus comments, plus sample values, plus error retry. These numbers come straight from the saved run files. The code, tests and results are on GitHub."

**End card:** repo URL.

> Before recording, replace the numbers you say aloud with the ones in `eval/RESULTS.md`, and check each line above against what the app does on the day. Small models are not deterministic across versions.
