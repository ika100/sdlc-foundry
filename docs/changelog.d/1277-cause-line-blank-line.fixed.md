The release check no longer fails when a fixed entry's `Caused by:` line sits after a blank line, and pr-check refuses that blank line in a new fragment (#1277). Two such fragments made the 5.36.0 check report `Caused by: unknown repeats a paragraph`.
Caused by: unknown
