**`cplat system wait` no longer turns RED while the platform's pull-secret job is still due (#1746).** A refused image pull of a pod without `imagePullSecrets` now gets 150 s, not 60 s, so the once-a-minute job can attach the secret and recreate the pod first. A missing tag is still RED after 60 s.
Caused by: none
