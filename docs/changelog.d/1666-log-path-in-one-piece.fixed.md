**"Show the log" prints the log path in one piece (#1666).** `cplat next --show log:<item>` broke a path wider than 80 columns in the middle of the file name, so it could not be copied. An absolute path now stays whole, on the line of its label.
Caused by: #823
