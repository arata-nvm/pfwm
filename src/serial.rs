use core::fmt::{self, Write};

use x86::io::{inb, outb};

const COM1_BASE: u16 = 0x3F8;
const LSR_DATA_READY_MASK: u8 = 0x01;
const LSR_TX_EMPTY_MASK: u8 = 0x20;

static mut INITIALIZED: bool = false;

fn ensure_init() {
    unsafe {
        if INITIALIZED {
            return;
        }

        outb(COM1_BASE + 1, 0x00); // Disable interrupts
        outb(COM1_BASE + 3, 0x80); // Enable DLAB
        outb(COM1_BASE + 0, 0x01); // Divisor low byte (115200 baud)
        outb(COM1_BASE + 1, 0x00); // Divisor high byte
        outb(COM1_BASE + 3, 0x03); // 8 bits, no parity, one stop bit
        outb(COM1_BASE + 2, 0xC7); // Enable FIFO, clear, 14-byte threshold
        outb(COM1_BASE + 4, 0x0B); // IRQs enabled, RTS/DSR set

        INITIALIZED = true;
    }
}

pub fn putchar(c: u8) {
    ensure_init();

    unsafe {
        while (inb(COM1_BASE + 5) & LSR_TX_EMPTY_MASK) == 0 {}
        outb(COM1_BASE, c);
    }
}

pub fn getchar() -> u8 {
    ensure_init();

    unsafe {
        while (inb(COM1_BASE + 5) & LSR_DATA_READY_MASK) == 0 {}
        inb(COM1_BASE)
    }
}

#[macro_export]
macro_rules! print {
    ($($arg:tt)*) => {
        write!($crate::serial::SerialWriter, $($arg)*).expect("write")
    };
}

#[macro_export]
macro_rules! println {
    ($(,)?) => {
        write!($crate::serial::SerialWriter, "\n").expect("write")
    };
    ($($arg:tt)*) => {
        writeln!($crate::serial::SerialWriter, $($arg)*).expect("writeln")
    };
}

pub struct SerialWriter;

impl Write for SerialWriter {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        for byte in s.bytes() {
            if byte == b'\n' {
                putchar(b'\r');
            }
            putchar(byte);
        }
        Ok(())
    }
}
