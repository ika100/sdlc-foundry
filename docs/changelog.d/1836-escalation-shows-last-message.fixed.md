**An escalation after a run without a pull request shows the session's own last message, not the run's prompt (#1836).** The log header of a headless session is now one line, so a multi-line prompt no longer counts as the session's message; usage-limit detection stops reading issue text too.
Caused by: unknown
