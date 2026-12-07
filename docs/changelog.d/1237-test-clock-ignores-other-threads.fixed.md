**The scripted test clock no longer moves when another thread sleeps (#1237).** A daemon thread left running by an earlier test advanced the shared fake clock by a runner-speed-dependent amount, so the wedged-controller test of #1168 failed on main CI. Only the thread that made the clock moves it now; this changes tests only.
Caused by: unknown
