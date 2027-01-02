# Count the todos with GET /todos/count

## Problem

A caller that only needs to know how many todos exist has to download the whole list with `GET /todos` and count it.
A small endpoint that returns the number saves that.

## Acceptance criteria

- Given three todos, when a caller sends `GET /todos/count`, then the response is `200` with the JSON body `{"count": 3}` and `Content-Type: application/json`.
- Given no todos, when a caller sends `GET /todos/count`, then the response is `200` with the JSON body `{"count": 0}`.
- Given the count route, when a caller sends `PATCH /todos/count` with a valid body (`{"done": true}`) or `DELETE /todos/count`, then the answer is `404` with the existing `todo_not_found` error, exactly as for any unknown id, and the existing endpoints do not change.

## Out of scope

- Filtering (by done state or title), paging, or any change to the other endpoints.
- A deployment, configuration or schema change.
