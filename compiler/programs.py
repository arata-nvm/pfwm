from typing import List

from .const import PASSWORD
from .ir import (
    AddMod,
    And,
    AssignConst,
    AssignMove,
    Eq,
    MulMod,
    Program,
    Reg,
    Stmt,
)
from .params import (
    A_COEFF,
    B_COEFF,
    K_KEYS,
    MIX_COEFF,
    STRIDES,
    N,
    P,
    R,
    compute_hash,
)


def build_password_checker() -> Program:
    """
    for i in range(N):
      state[i] = (A[i] * input[i] + B[i]) % P
    for r in range(R):
      for i in range(N):
        state[i] = (old[i] + 3*old[(i+STRIDES[r])%N] + K[r][i]) % P
    return state == expected
    """
    expected = compute_hash([ord(c) for c in PASSWORD])

    state = [Reg(i) for i in range(N)]
    result = Reg(N)
    old = [Reg(N + 1 + i) for i in range(N)]
    next_idx = N + 1 + N

    def alloc() -> Reg:
        nonlocal next_idx
        r = Reg(next_idx)
        next_idx += 1
        return r

    a_reg = alloc()
    b_reg = alloc()
    t_mul = alloc()
    coeff_reg = alloc()
    k_reg = alloc()
    tmp_a = alloc()
    tmp_b = alloc()
    exp_reg = alloc()
    t_ok = alloc()

    body: List[Stmt] = []

    for i in range(N):
        body.extend(
            [
                AssignConst(dst=a_reg, value=A_COEFF[i]),
                MulMod(dst=t_mul, a=a_reg, b=state[i], p=P),
                AssignConst(dst=b_reg, value=B_COEFF[i]),
                AddMod(dst=state[i], a=t_mul, b=b_reg, p=P),
            ]
        )

    for r in range(R):
        stride = STRIDES[r]

        for i in range(N):
            body.append(AssignMove(dst=old[i], src=state[i]))

        for i in range(N):
            j = (i + stride) % N
            body.extend(
                [
                    AssignConst(dst=coeff_reg, value=MIX_COEFF),
                    AssignConst(dst=k_reg, value=K_KEYS[r][i]),
                    MulMod(dst=tmp_a, a=coeff_reg, b=old[j], p=P),
                    AddMod(dst=tmp_b, a=old[i], b=tmp_a, p=P),
                    AddMod(dst=state[i], a=tmp_b, b=k_reg, p=P),
                ]
            )

    body.append(AssignConst(dst=result, value=1))
    for i in range(N):
        body.extend(
            [
                AssignConst(dst=exp_reg, value=expected[i]),
                Eq(dst=t_ok, a=state[i], b=exp_reg),
                And(dst=result, a=result, b=t_ok),
            ]
        )

    return Program(body=body, nr_io_regs=N + 1)
