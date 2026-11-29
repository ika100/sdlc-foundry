The dispatcher loop no longer dies when it restarts itself on new platform code: the restart names bash by its absolute path, since `os.execv` does not search `PATH` (#1146).

Caused by: #1124
