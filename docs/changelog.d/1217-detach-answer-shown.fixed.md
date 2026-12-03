**`cplat component ship start --detach --answer` prints the answer it was given (#1217).** The detaching call printed the last
answer stored in the run state, which was the answer of the previous resume: the new answer travels only in the headless
process's environment and is stored once that process starts. Now the hand-off prints `answer passed to the run: <answer>`, never
an earlier answer, and says `answer not passed` when the run is still running and asks nothing.
Caused by: #753
