#![no_std]
#![no_main]

mod align;
mod gdt;
mod movdbz;
mod paging;
mod serial;
mod tss;

use core::{fmt::Write, panic::PanicInfo};

use x86::halt;

use crate::movdbz::{setup_movdbz_program, start_movdbz_program};

const MULTIBOOT_MAGIC: u32 = 0x1BADB002;
const MULTIBOOT_FLAGS: u32 = (1 << 0) | (1 << 1); // MODULEALIGN | MEMINFO
const MULTIBOOT_CHECKSUM: u32 = -(MULTIBOOT_MAGIC as i32 + MULTIBOOT_FLAGS as i32) as u32;
const STACKSIZE: u32 = 0x100000; // 1MB stack for large gen_program

// ref: https://osdev.wiki/wiki/Multiboot1_Bare_Bones
core::arch::global_asm!(r#"
.section .multiboot
.align 4
.long {magic}
.long {flags}
.long {checksum}

.section .bss
.align 16
stack_bottom:
    .zero {stacksize}
stack_top:

.section .text
.global	_start
.type _start, @function
_start:
    lea esp, [stack_top]
	  call {kmain}
	  cli
.Lhang:
  	hlt
  	jmp	.Lhang
"#,
    magic = const MULTIBOOT_MAGIC,
    flags = const MULTIBOOT_FLAGS,
    checksum = const MULTIBOOT_CHECKSUM,
    stacksize = const STACKSIZE,
    kmain = sym kmain,
);

pub fn kmain() -> ! {
    println!("Initializing...");
    paging::init();
    tss::init();
    gdt::init();

    let regs = setup_movdbz_program();
    for reg in regs.iter() {
        reg.write(0);
    }

    let password_len = 16;
    print!("Password: ");
    for reg in regs.iter().take(password_len) {
        let c = serial::getchar();
        print!("{}", c as char);
        reg.write(c as u32);
    }
    println!();

    println!("Judging...");
    unsafe {
        start_movdbz_program();
    }

    let result = regs[password_len].read();
    if result == 1 {
        println!("Correct!");
        // exit with 1
        unsafe { x86::io::outb(0xf4, 0x00) };
    } else {
        println!("Wrong!");
        // exit with 3
        unsafe { x86::io::outb(0xf4, 0x01) };
    }

    loop {
        unsafe { halt() };
    }
}

#[panic_handler]
fn panic(info: &PanicInfo) -> ! {
    println!("{info}");
    loop {}
}
