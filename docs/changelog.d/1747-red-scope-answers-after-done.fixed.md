**The red check finds the baseline of an amended spec when answers to stops follow its `done` line (#1747).** The baseline is now the newest commit whose Changelog has the last `done` bullet with no `amended` bullet after it, so answer bullets between the two no longer make the check fail with "no commit ... ends its Changelog".
Caused by: unknown
