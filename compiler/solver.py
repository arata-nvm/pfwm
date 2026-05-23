from z3 import UGE, ULE, BitVec, BitVecVal, Or, Solver, URem, sat, unsat

from .params import A_COEFF, B_COEFF, K_KEYS, MIX_COEFF, STRIDES, N, P, R


def _build_constraints(chars: list, expected: list[int]) -> Solver:
    s = Solver()
    for c in chars:
        s.add(UGE(c, BitVecVal(32, 16)), ULE(c, BitVecVal(126, 16)))
    state = [
        URem(
            BitVecVal(A_COEFF[i], 16) * chars[i] + BitVecVal(B_COEFF[i], 16),
            BitVecVal(P, 16),
        )
        for i in range(N)
    ]
    for r in range(R):
        old = list(state)
        stride = STRIDES[r]
        state = [
            URem(
                old[i]
                + BitVecVal(MIX_COEFF, 16) * old[(i + stride) % N]
                + BitVecVal(K_KEYS[r][i], 16),
                BitVecVal(P, 16),
            )
            for i in range(N)
        ]
    for i in range(N):
        s.add(state[i] == BitVecVal(expected[i], 16))
    return s


def solve(expected: list[int]) -> str | None:
    chars = [BitVec(f"c{i}", 16) for i in range(N)]
    s = _build_constraints(chars, expected)
    if s.check() == sat:
        model = s.model()
        return "".join(chr(model[chars[i]].as_long()) for i in range(N))
    return None


def check_unique(expected: list[int], password: str) -> bool:
    chars = [BitVec(f"c{i}", 16) for i in range(N)]
    s = _build_constraints(chars, expected)
    s.add(Or([chars[i] != BitVecVal(ord(password[i]), 16) for i in range(N)]))
    return s.check() == unsat


def check(expected: list[int], password: str) -> None:
    assert solve(expected) == password
    assert check_unique(expected, password)
