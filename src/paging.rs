use x86::{
    bits32::paging::{PAddr, PD, PDEntry, PDFlags},
    controlregs::{Cr0, Cr4, cr0, cr0_write, cr3_write, cr4, cr4_write},
};

use crate::align::Aligned4M;

static mut PAGE_DIRECTORY: Aligned4M<PD> = Aligned4M::new([PDEntry(0); _]);

pub fn init() {
    unsafe {
        for i in 0..512 {
            PAGE_DIRECTORY[i] =
                PDEntry::new((i << 22).into(), PDFlags::P | PDFlags::PS | PDFlags::RW);
        }

        cr3_write(&raw const PAGE_DIRECTORY as u64);
        cr4_write(cr4() | Cr4::CR4_ENABLE_PSE);
        cr0_write(cr0() | Cr0::CR0_ENABLE_PAGING);
    }
}

pub fn page_directory_addr() -> PAddr {
    (&raw const PAGE_DIRECTORY as u32).into()
}
