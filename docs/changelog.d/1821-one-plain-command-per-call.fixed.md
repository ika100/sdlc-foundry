**Tester and coder agents know which shell calls an unattended run refuses (#1821).** Their prompts now ask for one plain command per call, without `cd`, `;`, `&&` or variables, and tell them to redo a refused call as single commands instead of giving up. Before, a tester could report the whole shell as denied after two refused chains, and the run stopped.
Caused by: unknown
