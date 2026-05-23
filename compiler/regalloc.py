from collections import deque
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .ir import MovdbzInstruction, Reg


def _iter_bits(mask: int):
    while mask:
        lsb = mask & (-mask)
        yield lsb.bit_length() - 1
        mask ^= lsb


def compute_liveness(
    instructions: Sequence[MovdbzInstruction],
    label_to_nr: Dict[str, int],
    const_to_reg_nr: Optional[Dict[int, int]] = None,
) -> List[int]:
    n = len(instructions)

    successors: List[List[int]] = [[] for _ in range(n)]
    for i, inst in enumerate(instructions):
        for target_label in (inst.label_nonzero, inst.label_zero):
            nr = label_to_nr.get(target_label, -1)
            if nr >= 0:
                successors[i].append(nr)

    defs: List[int] = []
    uses: List[int] = []
    for inst in instructions:
        d = 0
        u = 0
        if isinstance(inst.dest_reg, Reg):
            d = 1 << inst.dest_reg.idx
        if isinstance(inst.src, Reg):
            u = 1 << inst.src.idx
        elif isinstance(inst.src, int) and const_to_reg_nr:
            u = 1 << const_to_reg_nr[inst.src]
        defs.append(d)
        uses.append(u)

    predecessors: List[List[int]] = [[] for _ in range(n)]
    for i in range(n):
        for s in successors[i]:
            predecessors[s].append(i)

    live_in = [0] * n
    live_out = [0] * n

    in_worklist = bytearray(n)
    worklist: deque[int] = deque(range(n - 1, -1, -1))
    for i in range(n):
        in_worklist[i] = 1

    while worklist:
        i = worklist.popleft()
        in_worklist[i] = 0

        new_out = 0
        for s in successors[i]:
            new_out |= live_in[s]

        new_in = (new_out & ~defs[i]) | uses[i]

        if new_out != live_out[i] or new_in != live_in[i]:
            live_out[i] = new_out
            live_in[i] = new_in
            for p in predecessors[i]:
                if not in_worklist[p]:
                    in_worklist[p] = 1
                    worklist.append(p)

    return live_out


def build_interference_graph(
    instructions: Sequence[MovdbzInstruction],
    live_out_map: List[int],
    n_regs: int,
) -> List[int]:
    adj = [0] * n_regs

    for i, inst in enumerate(instructions):
        lo = live_out_map[i]

        if isinstance(inst.dest_reg, Reg):
            d = inst.dest_reg.idx
            others = lo & ~(1 << d)
            adj[d] |= others
            for r in _iter_bits(others):
                adj[r] |= 1 << d

        tmp = lo
        while tmp:
            lsb = tmp & (-tmp)
            x = lsb.bit_length() - 1
            adj[x] |= lo ^ lsb
            tmp ^= lsb

    return adj


def color_registers(
    interference: List[int],
    forced: Dict[int, int],
    n_regs: int,
    reserved_colors: Optional[Set[int]] = None,
) -> Tuple[Dict[int, int], int]:
    coloring: Dict[int, int] = dict(forced)
    reserved = reserved_colors or set()

    unforced = [i for i in range(n_regs) if i not in forced]
    unforced.sort(key=lambda r: interference[r].bit_count(), reverse=True)

    for reg in unforced:
        used_colors = {
            coloring[n] for n in _iter_bits(interference[reg]) if n in coloring
        }
        used_colors |= reserved
        color = 0
        while color in used_colors:
            color += 1
        coloring[reg] = color

    n_colors = max(coloring.values()) + 1 if coloring else 0
    return coloring, n_colors
