use core::cell::LazyCell;

use x86::{
    Ring,
    bits32::{
        eflags,
        paging::{
            BASE_PAGE_SHIFT, PAddr, PDEntry, PDFlags, PT, PTEntry, PTFlags, VAddr, pd_index,
            pt_index,
        },
        task::TaskStateSegment,
    },
    controlregs::cr3_write,
    irq::{DOUBLE_FAULT_VECTOR, PAGE_FAULT_VECTOR},
    segmentation::{
        BuildDescriptor, Descriptor, DescriptorBuilder, SegmentSelector, TaskGateDescriptorBuilder,
    },
};

use crate::gdt::{
    GDT, GDT_NUM_PAGES, TSS_PLACEMENT_OFFSET, TSS_SLOT_COUNT, TSS_SLOT_SEG_INDICES, code_sel,
    data_sel, kernel_tss_sel, tss_seg_index_to_va_offset,
};

pub const VA_BASE: VAddr = VAddr(0x0040_0000);
pub const PROG_BASE: PAddr = PAddr(0x0800_0000);

const PAGE_STACK: u32 = 0;
const PAGE_STACK_PT: u32 = PAGE_STACK + 1;
const PAGE_GDT_PT: u32 = PAGE_STACK_PT + 1;
const PAGE_GDT: u32 = PAGE_GDT_PT + 1;
const PAGE_INIT: u32 = PAGE_GDT + GDT_NUM_PAGES as u32;
const PAGE_REG: u32 = 12;

fn progpage2addr(page: u32) -> PAddr {
    PROG_BASE + (page << BASE_PAGE_SHIFT)
}

#[derive(Copy, Clone)]
pub struct Reg(u32);

impl Reg {
    const REG_DISCARD: LazyCell<Reg> =
        LazyCell::new(|| unsafe { Reg::new_with_index(0, u32::MAX) });
    const REG_ONE: LazyCell<Reg> =
        LazyCell::new(|| unsafe { Reg::new_with_index(1, u32::MAX - 1) });

    pub fn discard() -> Reg {
        *Self::REG_DISCARD
    }

    pub fn one() -> Reg {
        *Self::REG_ONE
    }

    pub fn new(init: u32) -> Self {
        static mut REG_INDEX: u32 = 0;
        let idx = unsafe { REG_INDEX };
        unsafe { REG_INDEX += 1 };

        let reg = Self(idx);
        reg.init(init);
        reg
    }

    unsafe fn new_with_index(init: u32, idx: u32) -> Self {
        let reg = Self(idx);
        reg.init(init);
        reg
    }

    pub fn page(&self) -> u32 {
        if (self.0 as usize) < PAGE_MAP.len() {
            PAGE_REG + PAGE_MAP[self.0 as usize]
        } else {
            // discard (u32::MAX) and one (u32::MAX-1): wrapping arithmetic
            PAGE_REG.wrapping_add(self.0)
        }
    }

    pub fn read(&self) -> u32 {
        self.tss().esp >> 2
    }

    pub fn write(&self, val: u32) {
        self.tss().esp = val << 2;
    }

    fn init(&self, value: u32) {
        let p = self.tss();
        p.esp = value << 2;

        let code_seg = code_sel().bits();
        let data_seg = data_sel().bits();
        p.es = data_seg;
        p.cs = code_seg;
        p.ss = data_seg;
        p.ds = data_seg;
        p.fs = data_seg;
        p.gs = data_seg;

        p.ldtr = 0;
    }

    fn tss(&self) -> &'static mut TaskStateSegment {
        let virt = unsafe {
            progpage2addr(self.page())
                .as_mut_ptr::<u32>()
                .sub(TSS_PLACEMENT_OFFSET)
        };
        unsafe { &mut *(virt as *mut TaskStateSegment) }
    }
}

#[derive(Copy, Clone)]
pub struct Inst(u32);

impl Inst {
    pub fn new(nr: u32) -> Self {
        Self(nr)
    }

    fn seg_index(&self) -> u16 {
        TSS_SLOT_SEG_INDICES[self.0 as usize % TSS_SLOT_COUNT]
    }

    pub fn sel(&self) -> SegmentSelector {
        SegmentSelector::new(self.seg_index(), Ring::Ring0)
    }

    pub fn page(&self) -> u32 {
        FIRST_INST_PAGE + self.0 * InstPages::PAGES_PER_INST
    }

    pub fn vaddr(&self) -> VAddr {
        VA_BASE + tss_seg_index_to_va_offset(self.seg_index())
    }

    pub fn page_offset(&self) -> u32 {
        (self.seg_index() >> 9) as u32
    }
}

#[derive(Copy, Clone)]
pub enum InstRef {
    Inst(Inst),
    Exit,
}

impl InstRef {
    pub fn inst(n: u32) -> Self {
        InstRef::Inst(Inst::new(n))
    }

    pub fn exit() -> Self {
        InstRef::Exit
    }

    pub fn map(self, f: impl FnOnce(u32) -> u32) -> Self {
        match self {
            InstRef::Inst(n) => InstRef::Inst(Inst::new(f(n.0))),
            InstRef::Exit => InstRef::Exit,
        }
    }

    pub fn sel(&self) -> SegmentSelector {
        match self {
            InstRef::Inst(inst) => inst.sel(),
            InstRef::Exit => kernel_tss_sel(),
        }
    }
}

#[derive(Copy, Clone)]
struct Branch {
    target: InstRef,
    input_reg: Reg,
}

// PAGE_MAP, NR_PHYSICAL_PAGES, NR_MOVDBZ_INSTS, NR_USER_REGS, gen_program()
include!(concat!(env!("OUT_DIR"), "/gen_program.rs"));

const FIRST_INST_PAGE: u32 = PAGE_REG + NR_PHYSICAL_PAGES;
const LAST_INST_PAGE: u32 = FIRST_INST_PAGE + NR_MOVDBZ_INSTS * 3 * InstPages::PAGES_PER_INST - 1;

unsafe extern "C" {
    static KERNEL_BASE: u8;
}

/// Layout (relative to pd_page):
///   +0: page directory for this instruction's address space
///   +1: page table for the TSS window (covers PD[1] = TssSlot::VA_BASE region)
///   +2: last 48 bytes = start of instruction TSS (cr3..ecx fields)
///   +3: first 8 bytes = TSS esp field (register value); remainder = IDT entries
struct InstPages {
    pd_page: u32,
}

impl InstPages {
    const OFFSET_PD: u32 = 0;
    const OFFSET_INST_PT: u32 = 1;
    const OFFSET_INST: u32 = 2;
    const OFFSET_IDT: u32 = 3;
    const PAGES_PER_INST: u32 = 4;

    fn new(pd_page: u32) -> Self {
        Self { pd_page }
    }

    fn for_inst(inst: Inst) -> Self {
        Self::new(inst.page())
    }

    fn setup_pagetable(&self) {
        let pd = progpage2addr(self.pd_page + Self::OFFSET_PD).as_mut_ptr::<PDEntry>();

        // stack
        unsafe {
            let pt_ptr = progpage2addr(PAGE_STACK_PT);
            pd.add(0)
                .write(PDEntry::new(pt_ptr, PDFlags::P | PDFlags::RW));
            let pt = pt_ptr.as_mut_ptr::<PTEntry>();
            for i in 0..1024 {
                pt.add(i).write(PTEntry::new(
                    progpage2addr(PAGE_STACK),
                    PTFlags::P | PTFlags::RW,
                ));
            }
        }

        // inst
        unsafe {
            let pt_ptr = progpage2addr(self.pd_page + Self::OFFSET_INST_PT);
            pd.add(1)
                .write(PDEntry::new(pt_ptr, PDFlags::P | PDFlags::RW));
            let pt = pt_ptr.as_mut_ptr::<PTEntry>();
            pt.add(0).write(PTEntry::new(
                progpage2addr(self.pd_page + Self::OFFSET_IDT),
                PTFlags::P | PTFlags::RW,
            ));
        }

        // kernel
        unsafe {
            let kernel_base = &raw const KERNEL_BASE as usize;
            pd.add(pd_index(kernel_base.into())).write(PDEntry::new(
                kernel_base.into(),
                PDFlags::P | PDFlags::PS | PDFlags::RW,
            ));
        }

        // gdt
        unsafe {
            let gdt_base = &raw const GDT as usize;
            let pt_ptr = progpage2addr(PAGE_GDT_PT);
            pd.add(pd_index(gdt_base.into()))
                .write(PDEntry::new(pt_ptr, PDFlags::P | PDFlags::RW));
            let pt = pt_ptr.as_mut_ptr::<PTEntry>();
            for i in 0..GDT_NUM_PAGES {
                pt.add(i).write(PTEntry::new(
                    progpage2addr(PAGE_GDT + i as u32),
                    PTFlags::P | PTFlags::RW,
                ));
            }
        }
    }

    fn setup_idt(&self, dest_nonzero: InstRef, dest_zero: InstRef) {
        let p = unsafe {
            &mut *progpage2addr(self.pd_page + Self::OFFSET_IDT).as_mut_ptr::<[Descriptor; 256]>()
        };
        p[DOUBLE_FAULT_VECTOR as usize] = DescriptorBuilder::task_gate_descriptor(dest_zero.sel())
            .present()
            .dpl(Ring::Ring3)
            .finish();
        p[PAGE_FAULT_VECTOR as usize] = DescriptorBuilder::task_gate_descriptor(dest_nonzero.sel())
            .present()
            .dpl(Ring::Ring3)
            .finish();
    }

    fn setup_tss(&self, inst: Inst) {
        let tss_va = inst.vaddr().as_u32();
        let p = unsafe {
            &mut *(progpage2addr(self.pd_page + Self::OFFSET_IDT)
                .as_mut_ptr::<u32>()
                .sub(TSS_PLACEMENT_OFFSET) as *mut TaskStateSegment)
        };
        p.cr3 = progpage2addr(self.pd_page).as_u32();
        p.eip = 0xfffefff;
        p.eflags = unsafe { eflags::read() }.bits();
        p.eax = ((tss_va & 0xffff) << 16) | 0x0067;
        p.ecx = (0x4089 << 8) | (tss_va >> 16);
    }

    fn map_tss_slot(&self, inst: Inst, tss_body_page: u32, reg: Reg) {
        let pt =
            unsafe { &mut *progpage2addr(self.pd_page + Self::OFFSET_INST_PT).as_mut_ptr::<PT>() };
        let tss_pt_idx = pt_index(inst.vaddr());
        pt[tss_pt_idx] = PTEntry::new(progpage2addr(tss_body_page), PTFlags::P | PTFlags::RW);
        pt[tss_pt_idx + 1] = PTEntry::new(progpage2addr(reg.page()), PTFlags::P | PTFlags::RW);
    }

    fn map_src(&self, inst: Inst, reg: Reg) {
        let body_page = inst.page() + Self::OFFSET_INST;
        self.map_tss_slot(inst, body_page, reg);
    }

    fn map_dest(&self, inst: Inst, reg: Reg) {
        self.map_tss_slot(inst, PAGE_GDT + inst.page_offset(), reg);
    }
}

fn gen_inst(inst_nr: u32, dest_reg: Reg, branch_nonzero: Branch, branch_zero: Branch) {
    let inst_nr = Inst::new(inst_nr);
    let pages = InstPages::for_inst(inst_nr);
    pages.setup_pagetable();
    pages.setup_idt(branch_nonzero.target, branch_zero.target);
    pages.setup_tss(inst_nr);
    pages.map_dest(inst_nr, dest_reg);
    if let InstRef::Inst(n) = branch_nonzero.target {
        pages.map_src(n, branch_nonzero.input_reg);
    }
    if let InstRef::Inst(n) = branch_zero.target {
        pages.map_src(n, branch_zero.input_reg);
    }
}

pub fn gen_movdbz(
    asminst_nr: u32,
    dest_reg: Reg,
    source_reg: Reg,
    asmdest1: InstRef,
    asmdest2: InstRef,
) {
    let check = Branch {
        target: InstRef::inst(asminst_nr * 3 + 2),
        input_reg: source_reg,
    };
    gen_inst(asminst_nr * 3, Reg::discard(), check, check);
    gen_inst(asminst_nr * 3 + 1, Reg::discard(), check, check);
    gen_inst(
        asminst_nr * 3 + 2,
        dest_reg,
        Branch {
            target: asmdest1.map(|n| n * 3),
            input_reg: Reg::one(),
        },
        Branch {
            target: asmdest2.map(|n| n * 3 + 1),
            input_reg: Reg::one(),
        },
    );
}

pub unsafe fn start_movdbz_program() {
    unsafe {
        cr3_write(progpage2addr(PAGE_INIT).as_u32() as u64);

        const SEL: u16 = SegmentSelector::new(TSS_SLOT_SEG_INDICES[0], Ring::Ring0).bits();
        core::arch::asm!(
            "ljmp ${sel}, $0x0",
            "add $4, %esp",
            options(nostack, att_syntax),
            sel = const SEL,
        );
    }
}

pub fn setup_movdbz_program() -> [Reg; NR_USER_REGS] {
    let base = progpage2addr(0).as_mut_ptr::<u8>();
    unsafe {
        core::ptr::write_bytes(base, 0, (LAST_INST_PAGE as usize + 1) * 4096);
    }

    let regs = gen_program();

    let init_pages = InstPages::new(PAGE_INIT);
    init_pages.setup_pagetable();
    init_pages.map_src(Inst::new(0), Reg::one());

    crate::gdt::construct_gdt(progpage2addr(PAGE_GDT).as_mut_ptr::<Descriptor>());

    regs
}
