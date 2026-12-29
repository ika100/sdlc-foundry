**`system ship next --wait` and `repo result` no longer take an earlier spec's finished ship for the new one (#1827).** A ship state in a repo clone now counts only when it names the spec `repo start` recorded; any other counts as not started, so the driver keeps waiting instead of ending on a parent mismatch.

Caused by: unknown
