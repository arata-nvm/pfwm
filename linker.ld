ENTRY(_start)

SECTIONS
{
    KERNEL_BASE = 0x00c00000;
    . = KERNEL_BASE;

    .text ALIGN(4K) :
    {
        *(.multiboot)
        *(.text .text.*)
    }

    .rodata ALIGN(4K) :
    {
        *(.rodata .rodata.*)
    }

    .data ALIGN(4K) :
    {
        *(.data .data.*)
    }

    .bss ALIGN(4K) :
    {
        *(COMMON)
        *(.bss .bss.*)
    }
}
