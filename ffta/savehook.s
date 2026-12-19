@ The hook `savefile.py newgame` patches into a temporary copy of the ROM, at
@ 0x08FFF800, called from 0x08000460.  savefile.py embeds the assembled bytes;
@ this is their source.  devkitARM:
@   arm-none-eabi-as savehook.s -o h.o
@   arm-none-eabi-ld -Ttext=0x08FFF800 h.o -o h.elf
@   arm-none-eabi-objcopy -O binary h.elf h.bin
    .syntax unified
    .cpu arm7tdmi
    .thumb
    .text
    .global entry
    .thumb_func
entry:
    push {r7, lr}
    mov r7, sp
    ldr r3, =0x08001195
    bl call_r3
    ldr r0, =0x04000130      @ KEYINPUT
    ldrh r0, [r0]
    ldr r1, =0x3ff
    eors r0, r1
    ands r0, r1
    ldr r1, =0x304           @ L+R+Select
    cmp r0, r1
    bne done
    movs r0, #0              @ slot 0
    ldr r1, =0x02000000
    ldr r3, =0x0813b0d5      @ save(slot, buffer)
    bl call_r3
    ldr r1, =0x04000208      @ IME = 0
    movs r0, #0
    strh r0, [r1]
    @ identity BG2, no blend/mosaic/window
    ldr r1, =0x04000000
    ldr r0, =0x0403          @ mode 3, BG2
    strh r0, [r1]
    movs r0, #0
    strh r0, [r1, #2]
    strh r0, [r1, #0x0c]
    movs r2, #0x4c
    strh r0, [r1, r2]
    movs r2, #0x50
    strh r0, [r1, r2]
    movs r2, #0x54
    strh r0, [r1, r2]
    ldr r1, =0x04000020
    movs r0, #1
    lsls r0, r0, #8
    strh r0, [r1, #0]
    strh r0, [r1, #6]
    movs r0, #0
    strh r0, [r1, #2]
    strh r0, [r1, #4]
    str r0, [r1, #8]
    str r0, [r1, #12]
    @ pack flash 0x0E000000..0x0E00FFFF into 15-bit pixels
    ldr r4, =0x0E000000
    ldr r5, =0x0E010000
    ldr r6, =0x06000000
    ldr r7, =0x06012c00
    movs r2, #0              @ bit buffer
    movs r3, #0              @ bits held
fill:
    cmp r3, #15
    bge emit
    cmp r4, r5
    bhs flush
    ldrb r0, [r4]
    adds r4, #1
    lsls r0, r3
    orrs r2, r0
    adds r3, #8
    b fill
emit:
    ldr r0, =0x7fff
    ands r0, r2
    strh r0, [r6]
    adds r6, #2
    lsrs r2, r2, #15
    subs r3, #15
    b fill
flush:
    strh r2, [r6]
    adds r6, #2
    movs r2, #0
clear:
    cmp r6, r7
    bhs hang
    strh r2, [r6]
    adds r6, #2
    b clear
hang:
    b hang
done:
    ldr r3, =0x08000469
    bx r3
call_r3:
    bx r3
    .align 2
    .pool
