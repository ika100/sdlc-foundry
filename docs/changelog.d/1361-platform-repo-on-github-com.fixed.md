**`cplat feedback --submit` files on github.com from a repo on a GitHub Enterprise host (#1361).** It ran `gh issue create -R
ika100/sdlc-foundry`, which gh looked up on the repo's GitHub Enterprise host and failed with `Could not resolve to a Repository`.
Issues for the platform repository (feedback and automatic issues) now always go to github.com; without a github.com login
`cplat feedback` says to run `gh auth login -h github.com` and prints the prefilled browser link. The run store also keeps its own
host (github.com, or `CPLAT_RUNS_HOST`) while `cplat next` points gh at the GitHub Enterprise host of origin, so its reads no longer
go there; run-record links use the store's host.
Caused by: unknown
