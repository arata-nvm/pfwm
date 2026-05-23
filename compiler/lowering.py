from typing import List, Optional, Sequence, cast

from .ir import (
    MAX_VALUE,
    Add,
    AddMod,
    And,
    AssignConst,
    AssignMove,
    Dec,
    Eq,
    IfNonZero,
    LabelGen,
    Mod,
    MovdbzInstruction,
    Mul,
    MulMod,
    Not,
    Or,
    Program,
    RawMovdbz,
    Reg,
    Stmt,
    Sub,
    While,
)


def _walk_regs(stmt: Stmt):
    if isinstance(stmt, AssignConst):
        yield stmt.dst
    elif isinstance(stmt, Dec):
        yield stmt.dst
        yield stmt.src
    elif isinstance(stmt, While):
        yield stmt.cond_reg
        for inner in stmt.body:
            yield from _walk_regs(inner)
    elif isinstance(stmt, AssignMove):
        yield stmt.dst
        yield stmt.src
    elif isinstance(stmt, IfNonZero):
        yield stmt.reg
        for inner in (*stmt.then_body, *stmt.else_body):
            yield from _walk_regs(inner)
    elif isinstance(stmt, Not):
        yield stmt.dst
        yield stmt.a
    elif isinstance(stmt, (Sub, Add, Mul, Eq, And, Or, Mod, AddMod, MulMod)):
        yield stmt.dst
        yield stmt.a
        yield stmt.b
    elif isinstance(stmt, RawMovdbz):
        if isinstance(stmt.dest_reg, Reg):
            yield stmt.dest_reg
        if isinstance(stmt.src, Reg):
            yield stmt.src
    else:
        raise TypeError(f"Unsupported statement type: {type(stmt).__name__}")


def _find_max_reg_nr(instructions: Sequence[MovdbzInstruction]) -> int:
    max_reg_nr = -1
    for inst in instructions:
        if isinstance(inst.dest_reg, Reg):
            max_reg_nr = max(max_reg_nr, inst.dest_reg.idx)
        if isinstance(inst.src, Reg):
            max_reg_nr = max(max_reg_nr, inst.src.idx)
    return max_reg_nr


class MovdbzLowering:
    def __init__(
        self,
        label_gen: Optional[LabelGen] = None,
    ) -> None:
        self._labels = label_gen or LabelGen()
        self._next_scratch_idx: int = 0

    def lower_program(self, program: Program) -> List[MovdbzInstruction]:
        if not program.body:
            raise ValueError("Program body must not be empty")

        instructions: List[MovdbzInstruction] = []
        if all(isinstance(stmt, RawMovdbz) for stmt in program.body):
            for stmt in cast(list[RawMovdbz], program.body):
                self._lower_raw_movdbz(stmt, instructions)
            return instructions

        max_idx = self._scan_max_reg_in_program(program)
        self._next_scratch_idx = max_idx + 1 if max_idx >= 0 else 0

        cont_label = "exit"

        for stmt in reversed(program.body):
            entry_label = self._lower_stmt(stmt, cont_label, instructions)
            cont_label = entry_label

        if program.output_regs is not None:
            body_inst_count = len(instructions)
            max_used_reg = _find_max_reg_nr(instructions)
            output_set = {r.idx for r in program.output_regs}
            regs_to_clear = sorted(
                idx for idx in range(max_used_reg + 1) if idx not in output_set
            )
            if regs_to_clear:
                cleanup_cont = "exit"
                for idx in regs_to_clear:
                    cleanup_cont = self._lower_assign_const(
                        AssignConst(dst=Reg(idx), value=0),
                        cleanup_cont,
                        instructions,
                    )
                cleanup_entry = cleanup_cont
                for inst in instructions[:body_inst_count]:
                    if inst.label_nonzero == "exit":
                        inst.label_nonzero = cleanup_entry
                    if inst.label_zero == "exit":
                        inst.label_zero = cleanup_entry

        for inst in instructions:
            if inst.label == "exit":
                raise ValueError("Label 'exit' is reserved for termination")

        entry_idx = next(
            (i for i, inst in enumerate(instructions) if inst.label == cont_label),
            None,
        )
        if entry_idx is None:
            raise ValueError(f"Entry label {cont_label!r} not defined")
        if entry_idx != 0:
            instructions[0], instructions[entry_idx] = (
                instructions[entry_idx],
                instructions[0],
            )

        return instructions

    def _scan_max_reg_in_program(self, program: Program) -> int:
        return max(
            (r.idx for stmt in program.body for r in _walk_regs(stmt)),
            default=-1,
        )

    def _alloc_scratch_reg(self) -> Reg:
        idx = self._next_scratch_idx
        self._next_scratch_idx += 1
        return Reg(idx)

    def _lower_stmt(
        self,
        stmt: Stmt,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        if isinstance(stmt, RawMovdbz):
            raise TypeError("Invalid")
        elif isinstance(stmt, AssignConst):
            return self._lower_assign_const(stmt, cont_label, out)
        elif isinstance(stmt, Dec):
            return self._lower_dec(stmt, cont_label, out)
        elif isinstance(stmt, While):
            return self._lower_while(stmt, cont_label, out)
        elif isinstance(stmt, AssignMove):
            return self._lower_assign_move(stmt, cont_label, out)
        elif isinstance(stmt, IfNonZero):
            return self._lower_if_nonzero(stmt, cont_label, out)
        elif isinstance(stmt, Sub):
            return self._lower_sub(stmt, cont_label, out)
        elif isinstance(stmt, Add):
            return self._lower_add(stmt, cont_label, out)
        elif isinstance(stmt, Eq):
            return self._lower_eq(stmt, cont_label, out)
        elif isinstance(stmt, Not):
            return self._lower_not(stmt, cont_label, out)
        elif isinstance(stmt, And):
            return self._lower_and(stmt, cont_label, out)
        elif isinstance(stmt, Or):
            return self._lower_or(stmt, cont_label, out)
        elif isinstance(stmt, Mul):
            return self._lower_mul(stmt, cont_label, out)
        elif isinstance(stmt, Mod):
            return self._lower_mod(stmt, cont_label, out)
        elif isinstance(stmt, AddMod):
            return self._lower_addmod(stmt, cont_label, out)
        elif isinstance(stmt, MulMod):
            return self._lower_mulmod(stmt, cont_label, out)
        raise TypeError(f"Unsupported statement type: {type(stmt).__name__}")

    def _lower_raw_movdbz(
        self,
        node: RawMovdbz,
        out: List[MovdbzInstruction],
    ) -> None:
        label = node.label or self._labels.new_label()
        out.append(
            MovdbzInstruction(
                label=label,
                dest_reg=node.dest_reg,
                src=node.src,
                label_nonzero=node.label_nonzero,
                label_zero=node.label_zero,
            )
        )

    def _lower_assign_const(
        self,
        node: AssignConst,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        label = self._labels.new_label()
        out.append(
            MovdbzInstruction(
                label=label,
                dest_reg=node.dst,
                src=node.value + 1,
                label_nonzero=cont_label,
                label_zero=cont_label,
            )
        )
        return label

    def _lower_block(
        self,
        body: List[Stmt],
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        local_cont = cont_label
        for stmt in reversed(body):
            saved = self._next_scratch_idx
            local_cont = self._lower_stmt(stmt, local_cont, out)
            self._next_scratch_idx = saved
        return local_cont

    def _lower_while(
        self,
        node: While,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        cond_label = self._labels.new_label()

        body_entry = self._lower_block(node.body, cond_label, out)
        out.append(
            MovdbzInstruction(
                label=cond_label,
                dest_reg=node.cond_reg,
                src=node.cond_reg,
                label_nonzero=body_entry,
                label_zero=cont_label,
            )
        )

        return cond_label

    def _lower_dec(
        self, node: Dec, cont_label: str, out: list[MovdbzInstruction]
    ) -> str:
        label = self._labels.new_label()
        out.append(
            MovdbzInstruction(
                label=label,
                dest_reg=node.dst,
                src=node.src,
                label_nonzero=cont_label,
                label_zero=cont_label,
            )
        )
        return label

    def _lower_assign_move(
        self,
        node: AssignMove,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        if node.dst == node.src:
            return cont_label

        tmp = self._alloc_scratch_reg()

        block: list[Stmt] = [
            # tmp = MAX - src
            # dst = MAX - src
            # src = 0
            AssignConst(dst=tmp, value=MAX_VALUE),
            AssignConst(dst=node.dst, value=MAX_VALUE),
            While(
                cond_reg=node.src,
                body=[
                    Dec(dst=tmp, src=tmp),
                    Dec(dst=node.dst, src=node.dst),
                ],
            ),
            # dst = MAX - tmp = src
            # src = MAX - tmp = src
            AssignConst(dst=node.dst, value=MAX_VALUE),
            AssignConst(dst=node.src, value=MAX_VALUE),
            While(
                cond_reg=tmp,
                body=[
                    Dec(dst=node.src, src=node.src),
                    Dec(dst=node.dst, src=node.dst),
                ],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_if_nonzero(
        self,
        node: IfNonZero,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        then_entry = (
            self._lower_block(node.then_body, cont_label, out)
            if node.then_body
            else cont_label
        )
        else_entry = (
            self._lower_block(node.else_body, cont_label, out)
            if node.else_body
            else cont_label
        )

        cond_label = self._labels.new_label()
        out.append(
            MovdbzInstruction(
                label=cond_label,
                dest_reg="discard",
                src=node.reg,
                label_nonzero=then_entry,
                label_zero=else_entry,
            )
        )
        return cond_label

    def _lower_sub(
        self,
        node: Sub,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        s_b = self._alloc_scratch_reg()

        block: List[Stmt] = [
            AssignMove(dst=node.dst, src=node.a),
            AssignMove(dst=s_b, src=node.b),
            While(
                cond_reg=s_b,
                body=[Dec(dst=node.dst, src=node.dst)],
            ),
        ]

        return self._lower_block(block, cont_label, out)

    def _lower_add(
        self,
        node: Add,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        tmp = self._alloc_scratch_reg()

        block: List[Stmt] = [
            # tmp = MAX - a - b
            AssignConst(dst=tmp, value=MAX_VALUE),
            Sub(dst=tmp, a=tmp, b=node.a),
            Sub(dst=tmp, a=tmp, b=node.b),
            # dst = MAX - tmp = a + b
            AssignConst(dst=node.dst, value=MAX_VALUE),
            Sub(dst=node.dst, a=node.dst, b=tmp),
        ]

        return self._lower_block(block, cont_label, out)

    def _lower_eq(
        self,
        node: Eq,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        tmp1 = self._alloc_scratch_reg()
        tmp2 = self._alloc_scratch_reg()

        block: List[Stmt] = [
            AssignMove(dst=tmp1, src=node.a),
            AssignMove(dst=tmp2, src=node.b),
            AssignConst(dst=node.dst, value=1),
            While(
                cond_reg=tmp1,
                body=[
                    IfNonZero(
                        reg=tmp2,
                        then_body=[Dec(dst=tmp2, src=tmp2)],
                        else_body=[AssignConst(dst=node.dst, value=0)],
                    )
                ],
            ),
            IfNonZero(
                reg=tmp2,
                then_body=[AssignConst(dst=node.dst, value=0)],
                else_body=[],
            ),
        ]

        return self._lower_block(block, cont_label, out)

    def _lower_not(
        self,
        node: Not,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        block: List[Stmt] = [
            IfNonZero(
                reg=node.a,
                then_body=[AssignConst(dst=node.dst, value=0)],
                else_body=[AssignConst(dst=node.dst, value=1)],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_and(
        self,
        node: And,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        block: List[Stmt] = [
            IfNonZero(
                reg=node.a,
                then_body=[
                    IfNonZero(
                        reg=node.b,
                        then_body=[AssignConst(dst=node.dst, value=1)],
                        else_body=[AssignConst(dst=node.dst, value=0)],
                    )
                ],
                else_body=[AssignConst(dst=node.dst, value=0)],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_or(
        self,
        node: Or,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        block: List[Stmt] = [
            IfNonZero(
                reg=node.a,
                then_body=[AssignConst(dst=node.dst, value=1)],
                else_body=[
                    IfNonZero(
                        reg=node.b,
                        then_body=[AssignConst(dst=node.dst, value=1)],
                        else_body=[AssignConst(dst=node.dst, value=0)],
                    )
                ],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_mul(
        self,
        node: Mul,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        tmp1 = self._alloc_scratch_reg()

        block: List[Stmt] = [
            AssignMove(dst=tmp1, src=node.a),
            AssignConst(dst=node.dst, value=0),
            While(
                cond_reg=tmp1,
                body=[Add(dst=node.dst, a=node.dst, b=node.b)],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_mod(
        self,
        node: Mod,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        s_rem = self._alloc_scratch_reg()
        s_b = self._alloc_scratch_reg()
        loop_counter = self._alloc_scratch_reg()
        trial = self._alloc_scratch_reg()
        b_counter = self._alloc_scratch_reg()
        failed = self._alloc_scratch_reg()

        block: List[Stmt] = [
            AssignMove(dst=s_rem, src=node.a),
            AssignMove(dst=s_b, src=node.b),
            AssignMove(dst=loop_counter, src=node.a),
            While(
                cond_reg=loop_counter,
                body=[
                    AssignMove(dst=trial, src=s_rem),
                    AssignMove(dst=b_counter, src=s_b),
                    AssignConst(dst=failed, value=0),
                    While(
                        cond_reg=b_counter,
                        body=[
                            IfNonZero(
                                reg=trial,
                                then_body=[Dec(dst=trial, src=trial)],
                                else_body=[AssignConst(dst=failed, value=1)],
                            )
                        ],
                    ),
                    IfNonZero(
                        reg=failed,
                        then_body=[
                            AssignConst(dst=loop_counter, value=0),
                        ],
                        else_body=[
                            AssignMove(dst=s_rem, src=trial),
                        ],
                    ),
                ],
            ),
            AssignMove(dst=node.dst, src=s_rem),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_addmod(
        self,
        node: AddMod,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        neg_dst = self._alloc_scratch_reg()
        a_copy = self._alloc_scratch_reg()
        b_copy = self._alloc_scratch_reg()

        block: List[Stmt] = [
            # neg_dst = p-1 - a
            AssignConst(dst=neg_dst, value=node.p - 1),
            AssignMove(dst=a_copy, src=node.a),
            While(
                cond_reg=a_copy,
                body=[Dec(dst=neg_dst, src=neg_dst)],
            ),
            # Count down b times, wrapping neg_dst at 0 -> p-1
            AssignMove(dst=b_copy, src=node.b),
            While(
                cond_reg=b_copy,
                body=[
                    IfNonZero(
                        reg=neg_dst,
                        then_body=[Dec(dst=neg_dst, src=neg_dst)],
                        else_body=[AssignConst(dst=neg_dst, value=node.p - 1)],
                    )
                ],
            ),
            # dst = p-1 - neg_dst = (a + b) % p
            AssignConst(dst=node.dst, value=node.p - 1),
            While(
                cond_reg=neg_dst,
                body=[Dec(dst=node.dst, src=node.dst)],
            ),
        ]
        return self._lower_block(block, cont_label, out)

    def _lower_mulmod(
        self,
        node: MulMod,
        cont_label: str,
        out: List[MovdbzInstruction],
    ) -> str:
        a_copy = self._alloc_scratch_reg()

        block: List[Stmt] = [
            AssignConst(dst=node.dst, value=0),
            AssignMove(dst=a_copy, src=node.a),
            While(
                cond_reg=a_copy,
                body=[AddMod(dst=node.dst, a=node.dst, b=node.b, p=node.p)],
            ),
        ]
        return self._lower_block(block, cont_label, out)
