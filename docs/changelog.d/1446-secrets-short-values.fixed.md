Templates: the secrets scan also skips passwords of one to four characters (`user:pw@`, `u:p@`), which a test writer uses as throwaway values and a real secret never is; the placeholder words stay, and a longer value is still reported. Shipped baselines carry the same filter.
Caused by: #1442
