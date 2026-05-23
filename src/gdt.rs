use core::mem::offset_of;

use x86::{
    Ring,
    bits32::{
        paging::{BASE_PAGE_SIZE, VAddr},
        task::TaskStateSegment,
    },
    dtables::{DescriptorTablePointer, lgdt, lidt},
    segmentation::{
        BuildDescriptor, CodeSegmentType, DataSegmentType, Descriptor, DescriptorBuilder,
        GateDescriptorBuilder, SegmentDescriptorBuilder, SegmentSelector, load_cs, load_ds,
        load_es, load_fs, load_gs, load_ss,
    },
    task::load_tr,
};

use crate::{align::Aligned4M, movdbz::VA_BASE, tss};

const CODE_SEG_INDEX: usize = 1;
const DATA_SEG_INDEX: usize = 2;
const KERNEL_TSS_SEG_INDEX: usize = 3;

pub const fn code_sel() -> SegmentSelector {
    SegmentSelector::new(CODE_SEG_INDEX as u16, Ring::Ring0)
}

pub const fn data_sel() -> SegmentSelector {
    SegmentSelector::new(DATA_SEG_INDEX as u16, Ring::Ring0)
}

pub const fn kernel_tss_sel() -> SegmentSelector {
    SegmentSelector::new(KERNEL_TSS_SEG_INDEX as u16, Ring::Ring0)
}

pub const TSS_SLOT_COUNT: usize = 3;
pub const TSS_SLOT_STRIDE_BYTES: u32 = 0x10000;
pub const TSS_SLOT_SEG_INDICES: [u16; TSS_SLOT_COUNT] = [0x3ff, 0x5ff, 0x7ff];
pub const TSS_PLACEMENT_OFFSET_BYTES: usize = offset_of!(TaskStateSegment, edx);
pub const TSS_PLACEMENT_OFFSET: usize = TSS_PLACEMENT_OFFSET_BYTES / size_of::<u32>();

const _: () = assert!(offset_of!(TaskStateSegment, esp) >= TSS_PLACEMENT_OFFSET_BYTES,);

pub const fn tss_seg_index_to_va_offset(seg_idx: u16) -> u32 {
    let page_nr = seg_idx as u32 / GDT_NUM_ENTRIES_PER_PAGE as u32;
    page_nr * TSS_SLOT_STRIDE_BYTES - TSS_PLACEMENT_OFFSET_BYTES as u32
}

const _: () = {
    let expected_page_offset = 0x1000 - TSS_PLACEMENT_OFFSET_BYTES as u32;
    let mut i = 0;
    while i < TSS_SLOT_COUNT {
        let va_offset = tss_seg_index_to_va_offset(TSS_SLOT_SEG_INDICES[i]);
        assert!(va_offset % 0x1000 == expected_page_offset);
        i += 1;
    }
};

pub const GDT_NUM_ENTRIES: usize = 0x800;
pub const GDT_NUM_ENTRIES_PER_PAGE: usize = BASE_PAGE_SIZE / size_of::<Descriptor>();
pub const GDT_NUM_PAGES: usize = GDT_NUM_ENTRIES / GDT_NUM_ENTRIES_PER_PAGE;

pub static mut GDT: Aligned4M<[Descriptor; GDT_NUM_ENTRIES]> =
    Aligned4M::new([Descriptor::NULL; _]);

pub fn init() {
    unsafe {
        construct_gdt((&mut *GDT) as *mut _);
    }
    load();
}

pub fn construct_gdt(descriptors: *mut Descriptor) {
    let descriptors = unsafe { core::slice::from_raw_parts_mut(descriptors, GDT_NUM_ENTRIES) };
    descriptors.fill(Descriptor::NULL);

    descriptors[CODE_SEG_INDEX] =
        DescriptorBuilder::code_descriptor(0, 0xfffff, CodeSegmentType::ExecuteRead)
            .present()
            .db()
            .dpl(Ring::Ring0)
            .limit_granularity_4kb()
            .finish();

    descriptors[DATA_SEG_INDEX] =
        DescriptorBuilder::data_descriptor(0, 0xfffff, DataSegmentType::ReadWrite)
            .present()
            .db()
            .dpl(Ring::Ring0)
            .limit_granularity_4kb()
            .finish();

    descriptors[KERNEL_TSS_SEG_INDEX] = build_tss_desc(tss::tss_addr());

    for seg_idx in TSS_SLOT_SEG_INDICES {
        descriptors[seg_idx as usize] =
            build_tss_desc(VA_BASE + tss_seg_index_to_va_offset(seg_idx));
    }
}

fn build_tss_desc(base: VAddr) -> Descriptor {
    <DescriptorBuilder as GateDescriptorBuilder<u32>>::tss_descriptor(
        base.as_u32() as u64,
        size_of::<TaskStateSegment>() as u64 - 1,
        true,
    )
    .present()
    .dpl(Ring::Ring0)
    .finish()
}

fn load() {
    unsafe {
        let gdt_ptr = DescriptorTablePointer::new_from_slice(&*GDT);
        lgdt(&gdt_ptr);

        let idt_ptr = DescriptorTablePointer {
            base: VA_BASE.as_ptr::<u32>(),
            limit: 0x07ff,
        };
        lidt(&idt_ptr);

        load_cs(code_sel());
        load_ds(data_sel());
        load_es(data_sel());
        load_fs(data_sel());
        load_gs(data_sel());
        load_ss(data_sel());
        load_tr(kernel_tss_sel());
    }
}
