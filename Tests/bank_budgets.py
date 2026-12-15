"""Shared Bank $2B free-space budget for feature suites.

BANK2B_FREE_FLOOR is a growth tripwire, not the ceiling: the build prints
`Bank2B Free Space: N bytes` (Items/all_items.asm, measured to the hard
ceiling $2BE000, which the build asserts separately).  Suites assert
`free >= BANK2B_FREE_FLOOR` instead of copying their own number.

Rebaseline only with the consuming commit named in the comment below.

Bisect: 506 B before ab8202ba8 (b102 Discord ports + Zora bird pin, -66 B),
then 440 B, then 491 B after Goldstar fix 90104dda7 (+51 B).
"""

BANK2B_FREE_FLOOR = 491
