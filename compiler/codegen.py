from typing import Dict, List, Optional, Sequence, Set, Union

from .ir import MovdbzInstruction, Program, Reg, SrcOperand
from .lowering import MovdbzLowering, _find_max_reg_nr
from .regalloc import build_interference_graph, color_registers, compute_liveness


def _collect_label_numbers(
    instructions: Sequence[MovdbzInstruction],
) -> Dict[str, int]:
    label_to_nr: Dict[str, int] = {"exit": -1}
    label_nr = 0

    for inst in instructions:
        if inst.label in label_to_nr:
            raise ValueError(f"Label already defined: {inst.label}")
        label_to_nr[inst.label] = label_nr
        label_nr += 1

    return label_to_nr


def _find_consts(instructions: Sequence[MovdbzInstruction]) -> Set[int]:
    consts: Set[int] = set()
    for inst in instructions:
        if isinstance(inst.src, int):
            consts.add(inst.src)
    return consts


def _allocate_consts(
    consts: Set[int],
    max_reg_nr: int,
) -> tuple[int, Dict[int, int]]:
    sorted_consts = sorted(consts)
    max_const_reg_nr = max_reg_nr
    const_to_reg_nr: Dict[int, int] = {}
    for value in sorted_consts:
        max_const_reg_nr += 1
        const_to_reg_nr[value] = max_const_reg_nr
    return max_const_reg_nr, const_to_reg_nr


def _format_reg(reg: Union[Reg, str]) -> str:
    if isinstance(reg, str):
        return reg
    return f"r{reg.idx}"


def _format_src(src: SrcOperand) -> str:
    if isinstance(src, Reg):
        return _format_reg(src)
    return str(src)


def _rust_inst_ref(label_nr: int) -> str:
    if label_nr == -1:
        return "InstRef::exit()"
    return f"InstRef::inst({label_nr})"


def _rust_dest_reg(dest: Union[Reg, str]) -> str:
    if isinstance(dest, str):
        if dest == "discard":
            return "Reg::discard()"
        raise ValueError(f"Unexpected dest_reg string: {dest!r}")
    return f"r{dest.idx}"


def _rust_src_reg(src: SrcOperand, const_to_reg_nr: Dict[int, int]) -> str:
    if isinstance(src, Reg):
        return f"r{src.idx}"
    return f"r{const_to_reg_nr[src]}"


def emit_movdbz_rust(
    instructions: Sequence[MovdbzInstruction],
    page_map: Optional[Dict[int, int]] = None,
    nr_physical_pages: Optional[int] = None,
) -> str:
    if not instructions:
        raise ValueError("Instructions must not be empty")

    label_to_nr = _collect_label_numbers(instructions)

    for inst in instructions:
        for target in (inst.label_nonzero, inst.label_zero):
            if target not in label_to_nr:
                raise ValueError(f"Unknown label referenced: {target!r}")

    max_reg_nr = _find_max_reg_nr(instructions)
    consts = _find_consts(instructions)
    max_const_reg_nr, const_to_reg_nr = _allocate_consts(consts, max_reg_nr)

    total_regs = max_const_reg_nr + 1
    nr_movdbz_insts = len(instructions)
    nr_user_regs = max_reg_nr + 1

    if page_map is None:
        page_map = {i: i for i in range(total_regs)}
        nr_physical_pages = total_regs
    assert nr_physical_pages is not None

    lines: List[str] = []

    lines.append(
        f"// Register aliasing: {total_regs} logical registers -> {nr_physical_pages} physical pages"
    )
    lines.append("")

    page_map_entries = ", ".join(str(page_map[i]) for i in range(total_regs))
    lines.append(f"pub const PAGE_MAP: [u32; {total_regs}] = [{page_map_entries}];")
    lines.append(f"pub const NR_PHYSICAL_PAGES: u32 = {nr_physical_pages};")
    lines.append(f"pub const NR_MOVDBZ_INSTS: u32 = {nr_movdbz_insts};")
    lines.append(f"pub const NR_USER_REGS: usize = {nr_user_regs};")
    lines.append("")
    lines.append("pub fn gen_program() -> [Reg; NR_USER_REGS] {")
    lines.append("    // Registers")
    for i in range(max_reg_nr + 1):
        lines.append(f"    let r{i} = Reg::new(0);")

    if consts:
        lines.append("")
        lines.append("    // Constants")
        for value in sorted(consts):
            reg_nr = const_to_reg_nr[value]
            lines.append(f"    let r{reg_nr} = Reg::new({value});")

    lines.append("")
    lines.append("    // Program")
    for inst in instructions:
        inst_nr = label_to_nr[inst.label]
        dest_reg_str = _rust_dest_reg(inst.dest_reg)
        src_reg_str = _rust_src_reg(inst.src, const_to_reg_nr)
        d1 = _rust_inst_ref(label_to_nr[inst.label_nonzero])
        d2 = _rust_inst_ref(label_to_nr[inst.label_zero])
        comment = (
            f"// {inst.label}: movdbz "
            f"{_format_reg(inst.dest_reg)}, {_format_src(inst.src)}, "
            f"{inst.label_nonzero}, {inst.label_zero}"
        )
        lines.append(
            f"    gen_movdbz({inst_nr}, {dest_reg_str}, {src_reg_str}, "
            f"{d1}, {d2}); {comment}"
        )

    ret_fields = ", ".join(f"r{i}" for i in range(nr_user_regs))
    lines.append(f"    [{ret_fields}]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def compile_ir_to_rust(program: Program) -> str:
    lowering = MovdbzLowering()
    instructions = lowering.lower_program(program)

    label_to_nr = _collect_label_numbers(instructions)
    max_reg_nr = _find_max_reg_nr(instructions)
    consts = _find_consts(instructions)
    max_const_reg_nr, const_to_reg_nr = _allocate_consts(consts, max_reg_nr)
    total_regs = max_const_reg_nr + 1
    nr_user_regs = max_reg_nr + 1

    nr_io = program.nr_io_regs if program.nr_io_regs is not None else nr_user_regs
    io_regs = set(range(nr_io))

    const_reg_indices = set(const_to_reg_nr.values())

    forced: Dict[int, int] = {}
    next_color = 0
    for i in sorted(io_regs):
        forced[i] = next_color
        next_color += 1
    for i in sorted(const_reg_indices):
        forced[i] = next_color
        next_color += 1

    live_out = compute_liveness(instructions, label_to_nr, const_to_reg_nr)
    interference = build_interference_graph(instructions, live_out, total_regs)
    const_colors = {forced[i] for i in const_reg_indices}
    coloring, n_colors = color_registers(interference, forced, total_regs, const_colors)

    return emit_movdbz_rust(
        instructions,
        page_map=coloring,
        nr_physical_pages=n_colors,
    )
