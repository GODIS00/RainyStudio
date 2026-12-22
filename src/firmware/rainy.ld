ENTRY(via_entry)
via_stock = 0x2000cc98;
via_reply = 0x2000ca28;
encode_leds = 0x200140e4;
effect_switch = 0x2000a04c;
effect_done = 0x2000a020;
key_done = 0x20011b78;
key_other = 0x20011f10;
/* Stock flash driver: it waits for the radio and masks interrupts itself. */
flash_read = 0x2000c360;
flash_write = 0x2000c3dc;
flash_erase = 0x20008944;
SECTIONS {
    . = 0x2001ccf0;
    .text : {
        *(.entry)
        . = ALIGN(4);
        mix_start = .;
        *(.text*) *(.rodata*) *(.srodata*) *(.sdata.cst*)
        *(.sdata)       /* float constants; .sdata.name would be a variable */
        . = ALIGN(4);
        mix_stop = .;
    }
    /* RAM of mix.c, right above the 768 bytes of rainy.S. Never in the image. */
    .mix 0x82768 (NOLOAD) : { *(.mix) }
    mix_end = .;
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.eh_frame*) }
}
