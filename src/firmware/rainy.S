# Rainy 75 ANSI V0111. XIP entry points, no changes to RF or flash drivers.
# The additional 768 bytes are cleared by the extended startup BSS loop.
# The layer mix lives in mix.c; this file calls it from the same two hooks.
.option norvc
.option norelax
.equ STATE, 0x82468
.equ ACTIVE, 0
.equ MIXON, 1       # the mix from flash is on show
.equ HOLD, 500      # seconds a streamed frame stays without a new one
.equ CHECKED, 752   # mix_sum after a good check, its inverse after a bad one
.equ FRESH, 501     # a commit arrived, mix.c notes the time
.equ LIVE, 502      # a mix the program steers is playing (V8)
.equ WISH, 503      # a mix key was pressed (V9)
.equ KEYDOWN, 0x80a2a   # not zero while the stock handler works on a press
.equ SESSION, 2
.equ RECEIVED, 4
.equ DISPLAY, 8
.equ STAGING, 252
.equ FRAME, 243
# Glide: the LEDs move in a straight line from FROM to DISPLAY over SPAN
# draws. POS counts the draws done; FROM sits FROMOFF bytes after DISPLAY.
.equ POS, 496
.equ SPAN, 498
.equ FROM, 504
.equ FROMOFF, FROM - DISPLAY

.section .entry, "ax"
.global via_entry
.global render_entry
.global dispatch_entry
.global key_entry
via_entry:
    # s1 points at the stock 32-byte VIA buffer. Accept only the tagged
    # brightness query. Untagged traffic goes to the original case 8.
    lbu a5, 1(s1)
    li a4, 3
    bne a5, a4, original
    lbu a5, 2(s1)
    li a4, 1
    bne a5, a4, original
    lbu a5, 5(s1)
    li a4, 'R'
    bne a5, a4, original
    lbu a5, 6(s1)
    li a4, '7'
    bne a5, a4, original
    lbu a5, 7(s1)
    li a4, '5'
    bne a5, a4, original
    lbu a5, 8(s1)
    li a4, 0x31
    bne a5, a4, original
    # Ops 31 and up belong to mix.c.
    addi sp, sp, -80
    jal t6, keep
    jal t6, checked
    beqz a0, 1f
    mv a0, s1
    call mix_packet
1:
    jal t6, give_back
    addi sp, sp, 80
    mv a4, a5
    bnez a4, reply
    li t0, STATE
    lbu t1, 9(s1)
    beqz t1, ack
    li t2, 15
    beq t1, t2, disable
    bgtu t1, t2, read_frame
    lbu t2, 10(s1)
    lbu t3, 11(s1)
    slli t3, t3, 8
    or t2, t2, t3
    li t3, 1
    bne t1, t3, continuing
    # Block 1 opens a session. Within the same session it is just another
    # block, so animation frames can resend only what changed.
    lhu t3, SESSION(t0)
    beq t2, t3, continuing
    sh t2, SESSION(t0)
    sh zero, RECEIVED(t0)
continuing:
    lhu t3, SESSION(t0)
    bne t2, t3, invalid
    li t3, 14
    beq t1, t3, commit
    # Blocks 1..12 contain 20 bytes, block 13 contains the last 3.
    addi t1, t1, -1
    li t2, 20
    mul t3, t1, t2
    addi t4, t0, STAGING
    add t4, t4, t3
    li t5, 12
    bne t1, t5, copy_block
    li t2, 3
copy_block:
    addi t3, s1, 12
block_loop:
    lbu t5, 0(t3)
    sb t5, 0(t4)
    addi t3, t3, 1
    addi t4, t4, 1
    addi t2, t2, -1
    bnez t2, block_loop
    lhu t2, RECEIVED(t0)
    li t3, 1
    sll t3, t3, t1
    or t2, t2, t3
    sh t2, RECEIVED(t0)
    j ack
commit:
    lhu t2, RECEIVED(t0)
    li t3, 0x1fff
    bne t2, t3, invalid
    # CRC-32/ISO-HDLC over the entire staged image.
    addi t2, t0, STAGING
    addi t3, t2, FRAME
    li t4, -1
    li t5, 0xedb88320
crc_byte:
    lbu t6, 0(t2)
    xor t4, t4, t6
    li t6, 8
crc_bit:
    andi a4, t4, 1
    srli t4, t4, 1
    beqz a4, next_bit
    xor t4, t4, t5
next_bit:
    addi t6, t6, -1
    bnez t6, crc_bit
    addi t2, t2, 1
    bne t2, t3, crc_byte
    not t4, t4
    addi t2, s1, 12
    addi t3, s1, 16
check_crc:
    lbu t5, 0(t2)
    andi t6, t4, 255
    bne t5, t6, invalid
    srli t4, t4, 8
    addi t2, t2, 1
    bne t2, t3, check_crc
    # Both handlers run in the main loop. Publish only validated frames.
    # Bytes 16-17 of the commit: glide length in draws, 0 = show at once.
    lbu a4, 16(s1)
    lbu a5, 17(s1)
    slli a5, a5, 8
    or a4, a4, a5
    lbu t1, ACTIVE(t0)
    bnez t1, glide_length
    li a4, 0  # the first frame after the stock effects appears at once
glide_length:
    # How far the glide in progress got, 0..256 (256 = finished).
    li t6, 256
    lhu t1, SPAN(t0)
    beqz t1, have_frac
    lhu t2, POS(t0)
    bgeu t2, t1, have_frac
    slli t6, t2, 8
    divu t6, t6, t1
have_frac:
    addi t2, t0, STAGING
    addi t3, t0, DISPLAY
    addi t4, t3, FRAME
publish:
    # FROM := the colour shown now, DISPLAY := the new frame.
    lbu t5, 0(t3)
    lbu t1, FROMOFF(t3)
    sub t5, t5, t1
    mul t5, t5, t6
    srai t5, t5, 8
    add t5, t5, t1
    sb t5, FROMOFF(t3)
    lbu t5, 0(t2)
    sb t5, 0(t3)
    addi t2, t2, 1
    addi t3, t3, 1
    bne t3, t4, publish
    sh zero, POS(t0)
    sh a4, SPAN(t0)
    # Byte 18: the program streams and will send again within so many
    # seconds. If it does not, a mix stored in the keyboard takes over.
    lbu a4, 18(s1)
    sb a4, HOLD(t0)
    li t1, 1
    sb t1, FRESH(t0)
    sb t1, ACTIVE(t0)
    j ack
disable:
    sb zero, ACTIVE(t0)
    sb zero, LIVE(t0)
    sh zero, RECEIVED(t0)
ack:
    lbu a4, ACTIVE(t0)
    lbu a5, LIVE(t0)
    or a4, a4, a5
    ori a4, a4, 0x10
    j reply
invalid:
    li a4, 0xee
reply:
    li a5, 0xa7
    sb a5, 3(s1)
    sb a4, 4(s1)
    j via_reply
original:
    j via_stock

# Read the frame being sent to the LED encoder. The last response contains
# three bytes of RGB and the counters used to distinguish receipt from display.
read_frame:
    # Op 29 reports the extension version in byte 12 (old images say 0xEE).
    li t2, 29
    bne t1, t2, read_block
    # Without a sound mix.c this is the old version 6.
    li t2, 6
    lw t3, CHECKED(t0)
    lw t4, mix_sum
    bne t3, t4, 1f
    li t2, 10
1:
    sb t2, 12(s1)
    j ack
battery:
    # V0111 publishes the filtered battery percentage at 0x1009c.
    # Reuse its exact Andes GP-relative load, without changing the ADC task.
    .word 0x10c0178b
    lbu t2, 0(a5)
    sb t2, 12(s1)
    # Same input pins sampled by the stock battery task (10064,101b4).
    lui a5, 0x80140
    lbu t2, 0x320(a5)
    srli t2, t2, 3
    andi t2, t2, 1
    sb t2, 13(s1)
    lbu t2, 0x310(a5)
    srli t2, t2, 7
    sb t2, 14(s1)
    li t2, 0xb6
    sb t2, 15(s1)
    j ack
read_block:
    li t2, 30
    beq t1, t2, battery
    li t2, 28
    bgtu t1, t2, invalid
    addi t1, t1, -16
    li t2, 20
    mul t3, t1, t2
    .word 0x3dc2150b
    add a0, a0, t3
    addi t4, s1, 12
    li t5, 12
    bne t1, t5, read_loop
    li t2, 3
    lhu t5, 6(t0)
    sb t5, 15(s1)
    srli t5, t5, 8
    sb t5, 16(s1)
    .word 0x0740178b
    lbu t5, 2(a5)
    sb t5, 17(s1)
    lbu t5, 1(a5)
    sb t5, 18(s1)
read_loop:
    lbu t5, 0(a0)
    sb t5, 0(t4)
    addi a0, a0, 1
    addi t4, t4, 1
    addi t2, t2, -1
    bnez t2, read_loop
    j ack

.balign 4
render_entry:
    # Called before the LED encoder. RA points to the original caller.
    # The frame is drawn by the effect dispatcher only. Drawing it here as
    # well painted over what the LED task shows instead of the effect: the
    # Fn layer highlight, battery and pairing indicators. Here only the
    # clocks run: the shown-frame counter and the glide position.
    li t4, STATE
    lhu t0, ACTIVE(t4)  # with MIXON
    beqz t0, normal
    .word 0x0740178b
    lbu t0, 1(a5)
    beqz t0, normal
    lbu t0, 2(a5)
    beqz t0, normal
    lhu t3, 6(t4)
    addi t3, t3, 1
    sh t3, 6(t4)
    # Glides advance once per LED frame, a steady clock (the effect
    # dispatcher also draws, but as often as the main loop spins).
    lhu t3, POS(t4)
    lhu t0, SPAN(t4)
    bgeu t3, t0, normal
    addi t3, t3, 1
    sh t3, POS(t4)
normal:
    j encode_leds

# Effect dispatcher, entered in place of "lbu a5, 1(s0)" where s0 is the
# lighting settings. While a profile is active the stock effect is not
# computed, so it can no longer overwrite the custom frame between encoder
# runs. The stock epilogue restores registers and applies the indicators.
.balign 4
dispatch_entry:
    addi sp, sp, -80
    jal t6, keep
    jal t6, checked
    beqz a0, 1f
    call mix_dispatch
    j 2f
1:
    # The old way, for frames from the program only.
    li t0, STATE
    lbu a0, ACTIVE(t0)
    beqz a0, 2f
    lbu a0, 1(s0)
    beqz a0, 2f
    lbu a0, 2(s0)
2:
    jal t6, give_back
    addi sp, sp, 80
    beqz a5, dispatch_stock
    li t4, 2
    beq a5, t4, blank
    li t4, STATE
    mv a5, s0
    jal t6, draw
    j effect_done
blank:
    # Nobody typed for long: no light. The stock epilogue still adds indicators.
    .word 0x3dc2150b
    addi t1, a0, FRAME
1:
    sb zero, 0(a0)
    addi a0, a0, 1
    bne a0, t1, 1b
    j effect_done
dispatch_stock:
    lbu a5, 1(s0)
    j effect_switch

# Key handler, at the place where the stock code drops keycodes it does not know,
# in place of "bgeu a4, a0, key_done" with a4 = 0xEEEE. a0 = keycode. The stock
# code calls functions on its other ways to key_done, so no caller-saved
# register is awaited there. t1 no longer points to KEYDOWN at this place.
.balign 4
key_entry:
    bgtu a0, a4, 2f
    li a5, KEYDOWN
    lbu a5, 0(a5)
    beqz a5, 1f
    li a5, 0x7e40       # mix 1..5, next, on / off
    sub a5, a0, a5
    li a4, 7
    bgeu a5, a4, 1f
    addi a5, a5, 1
    li a4, STATE
    sb a5, WISH(a4)
1:
    j key_done
2:
    j key_other

# Is mix.c in the flash exactly as built? It reaches past the first 128 KB,
# which no earlier image did. Everything in this file sits below that mark, so
# without the upper part the keyboard would still work and update as with V6. Checked once per start. Out: a0 = 1 or 0. Clobbers t0-t5.
checked:
    li t0, STATE
    lw t1, CHECKED(t0)
    lw t2, mix_sum
    beq t1, t2, 3f
    not t3, t2
    beq t1, t3, 4f
    csrr t1, misa
    andi t1, t1, 0x20       # F: mix.c computes with floats
    beqz t1, 5f
    la t3, mix_start
    la t4, mix_stop
    li t1, 0
1:
    lw t5, 0(t3)
    slli a0, t1, 5
    srli t1, t1, 27
    or t1, t1, a0
    add t1, t1, t5
    addi t3, t3, 4
    bltu t3, t4, 1b
    beq t1, t2, 2f
5:
    not t1, t2
    sw t1, CHECKED(t0)
4:
    li a0, 0
    jr t6
2:
    sw t2, CHECKED(t0)
3:
    # The startup code enables the FPU, this only makes sure.
    li t0, 0x6000
    csrs mstatus, t0
    li a0, 1
    jr t6
.global mix_sum
.balign 4
mix_sum:
    .word 0             # filled in by build.py

# Caller-saved registers around the C code. The stock functions we interrupt
# never expected a call there. a4, a5 and t6 are free at both places.
keep:
    sw ra, 0(sp)
    sw t0, 4(sp)
    sw t1, 8(sp)
    sw t2, 12(sp)
    sw t3, 16(sp)
    sw t4, 20(sp)
    sw t5, 24(sp)
    sw a0, 28(sp)
    sw a1, 32(sp)
    sw a2, 36(sp)
    sw a3, 40(sp)
    sw a6, 44(sp)
    sw a7, 48(sp)
    jr t6
# The result of the call moves to a5, everything else comes back.
give_back:
    mv a5, a0
    lw ra, 0(sp)
    lw t0, 4(sp)
    lw t1, 8(sp)
    lw t2, 12(sp)
    lw t3, 16(sp)
    lw t4, 20(sp)
    lw t5, 24(sp)
    lw a0, 28(sp)
    lw a1, 32(sp)
    lw a2, 36(sp)
    lw a3, 40(sp)
    lw a6, 44(sp)
    lw a7, 48(sp)
    jr t6

# Writes the scaled custom frame into the LED buffer.
# In: a5 = settings, t4 = STATE. Out: t0 = 0 when nothing was drawn.
# Clobbers t0-t3, a0. Returns through t6.
draw:
    lbu t0, 1(a5)
    beqz t0, draw_done
    lbu t0, 2(a5)
    beqz t0, draw_done
    li t1, 9
    bleu t0, t1, level_ok
    mv t0, t1
level_ok:
    # x * level * 57 >> 9 maps level 9 to full scale (255 -> 255).
    li t1, 57
    mul t0, t0, t1
    .word 0x3dc2150b
    addi sp, sp, -16
    sw a1, 0(sp)
    sw a2, 4(sp)
    sw t5, 8(sp)
    # Glide position 0..256 for this draw.
    li t5, 256
    lhu a1, SPAN(t4)
    beqz a1, frac_ready
    lhu a2, POS(t4)
    bgeu a2, a1, frac_ready
    slli t5, a2, 8
    divu t5, t5, a1
frac_ready:
    li t1, STATE+DISPLAY
    addi t2, t1, FRAME
pixel:
    lbu t3, 0(t1)
    lbu a1, FROMOFF(t1)
    sub a2, t3, a1
    mul a2, a2, t5
    srai a2, a2, 8
    add t3, a1, a2
    mul t3, t3, t0
    srli t3, t3, 9
    sb t3, 0(a0)
    addi a0, a0, 1
    addi t1, t1, 1
    bne t1, t2, pixel
    lw a1, 0(sp)
    lw a2, 4(sp)
    lw t5, 8(sp)
    addi sp, sp, 16
draw_done:
    jalr zero, 0(t6)
