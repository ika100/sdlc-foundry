# Give todos an optional due date

## Problem

Todos have no deadline, so a caller cannot see what is due soon or put the urgent ones first.
Each todo should be able to carry a due date, and the list should be able to filter and sort by it.

## Acceptance criteria

- Given a request to create or change a todo, when it carries an optional `due_on` that is a real calendar date written `YYYY-MM-DD`, then `POST /todos` and `PATCH /todos/{id}` accept it and the todo is returned with `due_on`; a todo without a due date is returned with exactly the four fields it has today.
- Given a todo with a due date, when a caller sends `PATCH /todos/{id}`, then `"due_on": null` removes the date, a body without `due_on` keeps it, and a body with only `due_on` is valid. The existing rule that refuses a `PATCH` body with neither `title` nor `done` is meant to change in this way: a body with only `due_on` is now valid, and a body with none of the three fields is still refused.
- Given a `due_on` that is not a real calendar date in the form `YYYY-MM-DD` (for example `2027-02-29`, `2027-2-1`, a timestamp, a number or `""`), when it is sent to `POST /todos` or `PATCH /todos/{id}`, then the answer is `422` with the error code `due_on_invalid`, and nothing is stored or changed, valid fields of the same request included.
- Given todos with and without due dates, when a caller sends `GET /todos` with the filter `done=true` or `done=false`, the filter `due_before=<date>` (only todos with a date strictly earlier than it; a todo without a date never matches), or both together, then only the matching todos are returned in today's order; any other value of these filters is answered with `422` and the error code `invalid_request`.
- Given todos with and without due dates, when a caller sends `GET /todos?sort=due_on`, then the earliest date comes first, todos without a date come last and todos with equal dates stay in today's order, also when the filters above are given; without parameters the list is exactly as it is today.
- Given a database that an earlier version of the service has already written todos to, when the new version starts on it, then every existing todo is unchanged and accepts a due date, with no manual step.

## Out of scope

- Due dates with a time of day or a time zone, reminders, and overdue flags.
- Any change to the health, readiness or metrics endpoints.
