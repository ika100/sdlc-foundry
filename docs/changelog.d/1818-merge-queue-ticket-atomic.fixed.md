A merge waiting for the merge lock no longer loses its place in the queue when another waiter reads its ticket while it is still being written (flaky `test_waiters_get_the_lock_in_the_order_they_started`, #1818).

Caused by: #1748
