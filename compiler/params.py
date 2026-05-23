import random

from .const import PASSWORD

N: int = len(PASSWORD)
R: int = 3
P: int = 241
MIX_COEFF: int = 3
STRIDES: list[int] = [1, 5, 3]
A_COEFF: list[int] = ([3, 5, 7, 11] * (N // 4 + 1))[:N]

random.seed(42)
B_COEFF: list[int] = [random.randint(0, P - 1) for _ in range(N)]
K_KEYS: list[list[int]] = [
    [random.randint(0, P - 1) for _ in range(N)] for _ in range(R)
]


def compute_hash(vals: list[int]) -> list[int]:
    state = [(A_COEFF[i] * vals[i] + B_COEFF[i]) % P for i in range(N)]
    for r in range(R):
        old_st = state[:]
        stride = STRIDES[r]
        state = [
            (old_st[i] + MIX_COEFF * old_st[(i + stride) % N] + K_KEYS[r][i]) % P
            for i in range(N)
        ]
    return state
