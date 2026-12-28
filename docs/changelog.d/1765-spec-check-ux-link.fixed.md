**`cplat spec check` now rejects a plan that does not name its UX design (#1765).** A spec with a `ux.md` and a `plan.md` passed the check even when neither `design.md` nor `plan.md` named `ux.md`, so coders could miss the UX design; whether the link was there was chance. The check now reports that error. Done and superseded specs get no new error.
Caused by: #990
