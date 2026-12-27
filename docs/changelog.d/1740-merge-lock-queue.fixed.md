**Merges that wait for the merge lock get it first come, first served (#1740).** Each waiting merge takes a place in a queue and the lock goes to the oldest live entry, so a ready pull request is no longer overtaken again and again. Entries of gone processes are dropped, the fast lane and the release hold work as before, and the `waiting for the merge lock` line names the place.
Caused by: none
