**The dispatcher starts a fix whose issue quotes a uv path (#1669).** The check that a detached process does not run on uv's temporary Python looked at every word of the command, also at the issue's text. An issue with such a path in its evidence ended at once with "the headless process could not be started". Only the words that run are checked now.
Caused by: #1157
