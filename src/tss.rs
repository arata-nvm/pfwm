use x86::bits32::{paging::VAddr, task::TaskStateSegment};

use crate::paging::{self};

static mut KERNEL_TSS: TaskStateSegment = TaskStateSegment::new();

pub fn init() {
    unsafe {
        KERNEL_TSS.cr3 = paging::page_directory_addr().as_u32();
    }
}

pub fn tss_addr() -> VAddr {
    (&raw const KERNEL_TSS as u32).into()
}
