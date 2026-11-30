A unit's git step that fails on a stale `index.lock` no process holds (older than 30 s) now removes the lock, logs it and runs once more, instead of stalling until someone removes it by hand (#1155).

Caused by: unknown
