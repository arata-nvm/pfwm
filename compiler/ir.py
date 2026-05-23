import abc
from dataclasses import dataclass, field
from typing import List, Optional, Union

MAX_VALUE = 256
assert MAX_VALUE > 0, f"max_value must be positive, got {MAX_VALUE}"


@dataclass(frozen=True)
class Reg:
    idx: int

    def __post_init__(self):
        assert self.idx >= 0, f"Register index must be non-negative, got {self.idx}"


class Stmt(abc.ABC):
    pass


@dataclass
class Program:
    body: List[Stmt]
    output_regs: Optional[List[Reg]] = None
    nr_io_regs: Optional[int] = None


@dataclass
class AssignConst(Stmt):
    """dst = value"""

    dst: Reg
    value: int

    def __post_init__(self):
        assert 0 <= self.value <= MAX_VALUE, (
            f"AssignConst value must be in range [0, {MAX_VALUE}], got {self.value}"
        )


@dataclass
class Dec(Stmt):
    """dst = src - 1"""

    dst: Reg
    src: Reg


@dataclass
class While(Stmt):
    """while (cond_reg--) { body }"""

    cond_reg: Reg
    body: List[Stmt] = field(default_factory=list)


@dataclass
class AssignMove(Stmt):
    """dst = src"""

    dst: Reg
    src: Reg


@dataclass
class IfNonZero(Stmt):
    """if (reg != 0) then { then_body } else { else_body }"""

    reg: Reg
    then_body: List[Stmt] = field(default_factory=list)
    else_body: List[Stmt] = field(default_factory=list)


@dataclass
class Sub(Stmt):
    """dst = a - b"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Add(Stmt):
    """dst = a + b"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Eq(Stmt):
    """dst = (a == b) ? 1 : 0"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Not(Stmt):
    """dst = (a == 0) ? 1 : 0"""

    dst: Reg
    a: Reg


@dataclass
class And(Stmt):
    """dst = (a != 0 && b != 0) ? 1 : 0"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Or(Stmt):
    """dst = (a != 0 || b != 0) ? 1 : 0"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Mul(Stmt):
    """dst = a * b"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class Mod(Stmt):
    """dst = a % b"""

    dst: Reg
    a: Reg
    b: Reg


@dataclass
class AddMod(Stmt):
    """dst = (a + b) % p, where p is a compile-time constant."""

    dst: Reg
    a: Reg
    b: Reg
    p: int

    def __post_init__(self):
        assert 2 <= self.p <= MAX_VALUE, (
            f"AddMod modulus must be in [2, {MAX_VALUE}], got {self.p}"
        )


@dataclass
class MulMod(Stmt):
    """dst = (a * b) % p, where p is a compile-time constant."""

    dst: Reg
    a: Reg
    b: Reg
    p: int

    def __post_init__(self):
        assert 2 <= self.p <= MAX_VALUE, (
            f"MulMod modulus must be in [2, {MAX_VALUE}], got {self.p}"
        )


SrcOperand = Union[Reg, int]


@dataclass
class MovdbzInstruction:
    label: str
    dest_reg: Union[Reg, str]  # register or the literal "discard"
    src: SrcOperand
    label_nonzero: str
    label_zero: str


@dataclass
class RawMovdbz(Stmt):
    dest_reg: Union[Reg, str]
    src: SrcOperand
    label_nonzero: str
    label_zero: str
    label: Optional[str] = None


@dataclass
class LabelGen:
    prefix: str = "L"
    counter: int = 0

    def new_label(self) -> str:
        label = f"{self.prefix}{self.counter}"
        self.counter += 1
        return label
