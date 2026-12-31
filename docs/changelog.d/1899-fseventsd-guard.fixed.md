- **The dispatcher starts no unit while `fseventsd` holds more than 10 GiB on macOS (#1899).** `fseventsd` grew to 58 GiB on a host that ran the dispatcher for days. The start is held as `host busy`, with the command to run (`sudo killall fseventsd`; cplat does not run it, it needs root). Other systems are not affected. Killed runs of the cplat tests also no longer leave their `cplat-suite-*` folders (#1666): the next run removes the folders whose lock is free. Not done: test containers of killed runs.

Caused by: unknown
