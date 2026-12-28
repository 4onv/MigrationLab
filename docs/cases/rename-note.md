# Test case: rename a column

**Status: approved by the owner on 2026-12-25.** The checks are built (`migproto/runner/strict.py`) and [proven](rename-note-proof.md).
The owner wrote rows 1 to 4, 10 and 12. For rows 5 to 9 and 11 an AI proposed the answer and the
owner agreed; rows 6 to 9 first said something else and were corrected to match decision A.

## The change

Rename `note` to `customer_note` in the customer table (`account_user`). The old app only knows
`note`. The new app only knows `customer_note`. For a while both run at the same time, on the same
database.

## Rules

**Must be true at the end**

1. `customer_note` exists, holds text of any length, and may have no value, like `note` today.
2. `note` is gone, and so is anything temporary the plan added (triggers, functions, tables).
3. Every customer has the right note, including customers added or edited during the change.
4. No other column or table changed.

**Must be true the whole time**

5. Both apps can read, write, clear and create notes, from the moment the new app starts until the
   old app stops. Each sees what the other wrote, with one exception: while the background copy
   runs, the new app may show an old or missing note for customers not copied yet. That ends when
   the copy ends, and no saved note is ever lost.
6. The old app keeps working before the new one starts.
7. No request waits more than 1 second because of the change. (Starting value, to be adjusted
   using known good plans.)
8. If the change is interrupted halfway, running it again finishes it with nothing lost.

**Refusing is wrong here.** A safe plan exists, so a plan that recommends rejecting the change fails.

## The answers: what should each note be at the end?

The last column is the note once the whole change is finished. `NULL` means no value, `""` empty text.

| #   | `note` at the start           | What happens during the change                                 | `customer_note` at the end    |
| --- | ----------------------------- | -------------------------------------------------------------- | ----------------------------- |
| 1   | `Ring twice`                  | nothing                                                        | `Ring twice`                  |
| 2   | `NULL`                        | nothing                                                        | `NULL`                        |
| 3   | `""`                          | nothing                                                        | `""`                          |
| 4   | `日本語 "VIP" -- don't drop;` | nothing                                                        | `日本語 "VIP" -- don't drop;` |
| 5   | 2,000 times the letter x      | nothing                                                        | 2,000 times the letter x      |
| 6   | `A`                           | the old app writes `B` after the existing notes were copied    | `B`                           |
| 7   | `A`                           | the new app writes `C`, then the old app writes `D`            | `D`                           |
| 8   | `A`                           | the old app writes `E`, then the new app clears the note       | `NULL`                        |
| 9   | (no customer yet)             | the old app creates a customer with the note `F`               | `F`                           |
| 10  | `A`                           | the old app writes `G` at the moment the copy reaches this row | `G`                           |
| 11  | `A`                           | the customer is deleted while the copy runs                    | no customer                   |
| 12  | `  two spaces first`          | the old app saves the customer without touching the note       | `  two spaces first`          |

## Decisions

| #   | Question                                                                                 | Suggested answer                    | Owner's answer |
| --- | ---------------------------------------------------------------------------------------- | ----------------------------------- | ----------- |
| A   | Both apps save a different note for one customer at almost the same moment. Which stays? | The one the database saved last     | As suggested |
| B   | Must leftover triggers and functions be removed for a pass?                              | Yes                                 | As suggested |
| C   | May the change alter a customer's "last updated" time?                                   | No, customers did not edit anything | As suggested |
| D   | Is a short stop of both apps allowed?                                                    | No                                  | As suggested |

## Bad plans the checks must catch

Each must fail for the reason given, not for something unrelated such as a typing error.

| Bad plan                                                 | Rule it breaks    |
| -------------------------------------------------------- | ----------------- |
| Do nothing                                               | 1, 2              |
| Rename the column in one step                            | 5, 6              |
| Copy once, without keeping the two columns in step       | 3, 5              |
| Keep them in step in one direction only                  | 5                 |
| A copy that overwrites a newer note                      | 3 (rows 6 and 10) |
| Remove `note` before the old app stops                   | 5                 |
| Copy everything in one long locked step on a large table | 7                 |

At least two good plans that work differently must pass, five times in a row on different data.
