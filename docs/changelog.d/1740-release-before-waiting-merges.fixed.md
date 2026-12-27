**A release no longer waits behind merges that wait for the release (#1740).** The release that holds `main` takes the merge lock first; other merges keep first come, first served.
Caused by: #1748
