/*
 * HEART.SYS: a DOS device driver that brings the 32-bit kernel in.
 *
 * DOS loads this file below 640 KB and calls it once to initialise. It copies the kernel (kernel.bin, appended here) above
 * 1 MB, switches the processor to 32-bit protected mode and calls the kernel. The kernel goes on at "guest" below, in virtual
 * 8086 mode, and keeps the machine. Only if it cannot start does it return, to real mode. Hold Ctrl at start for plain DOS.
 */
        .code16
        .set    KERNEL, 0x110000
        .set    CODE32, 0x08
        .set    DATA32, 0x10
        .set    CODE16, 0x18
        .set    DATA16, 0x20

        .globl  _start
_start: .long   -1                      /* driver header: next driver */
        .word   0x8000                  /* character device */
        .word   strategy, interrupt
        .ascii  "HEART$  "

request: .word  0, 0

strategy:
        movw    %bx, %cs:request
        movw    %es, %cs:request+2
        lret

interrupt:
        pushf
        pushal
        pushw   %ds
        pushw   %es
        movw    %cs, %ax
        movw    %ax, %ds
        cld
        lesw    request, %bx
        movw    $0x8103, %es:3(%bx)     /* done, unknown command */
        cmpb    $0, %es:2(%bx)
        jne     1f
        call    init
1:      popw    %es
        popw    %ds
        popal
        popf
        lret
        /*
         * INT 15h comes here first. ARPL does not exist in virtual 8086 mode: the processor stops at it, and the kernel knows
         * the place. It answers the call, or goes on at the BIOS. Drivers that hook INT 15h later stay in the chain as usual.
         */
int15:  .byte   0x63

        .balign 16
resident_end:                           /* everything below is given back to DOS after initialising */

init:   movw    $0x0100, %es:3(%bx)     /* done */
        movw    $0, %es:14(%bx)         /* nothing stays, unless all goes well */
        movw    %cs, %es:16(%bx)
        xorl    %eax, %eax
        movw    %es:20(%bx), %ax        /* the DEVICE= text, as a linear address */
        shll    $4, %eax
        movzwl  %es:18(%bx), %ecx
        addl    %ecx, %eax
        movl    %eax, b_cmdline

        pushw   %es
        xorw    %ax, %ax
        movw    %ax, %es
        testb   $4, %es:0x417
        popw    %es
        movw    $m_skip, %si
        jnz     print
        smsw    %ax
        testb   $1, %al
        movw    $m_busy, %si
        jnz     print
        movb    $0x88, %ah
        int     $0x15
        jc      2f
        cmpw    $2048, %ax
        jae     3f
2:      movw    $m_mem, %si
        jmp     print
3:      movzwl  %ax, %eax
        movl    %eax, b_ext

        xorl    %ebp, %ebp              /* ebp = linear address of this segment */
        movw    %cs, %bp
        shll    $4, %ebp
        movl    %ebp, b_stub
        leal    gdt(%ebp), %eax
        movl    %eax, gdtr+2
        leal    pm32(%ebp), %eax
        movl    %eax, to32
        movl    %ebp, %eax              /* base of the 16-bit descriptors */
        movw    %ax, gdt16c+2
        movw    %ax, gdt16d+2
        shrl    $16, %eax
        movb    %al, gdt16c+4
        movb    %al, gdt16d+4
        movw    %cs, to16+2
        movw    %cs, b_cs
        movw    %ss, b_ss
        movw    %ss, save_ss
        movw    %sp, save_sp

        pushf
        movw    %sp, b_sp
        cli
        sidt    idtr
        inb     $0x92, %al              /* A20 on, and remember how it was */
        movb    %al, a20
        orb     $2, %al
        andb    $0xFE, %al
        outb    %al, $0x92
        lgdtl   gdtr
        movl    %cr0, %eax
        orb     $1, %al
        movl    %eax, %cr0
        ljmpl   *to32

        .code32
pm32:   movl    $DATA32, %eax
        movw    %ax, %ds
        movw    %ax, %es
        movw    %ax, %ss
        movw    %ax, %fs
        movw    %ax, %gs
        leal    stack_top(%ebp), %esp
        leal    kernel(%ebp), %esi
        movl    $KERNEL, %edi
        movl    $kernel_size, %ecx
        shrl    $2, %ecx
        cld
        rep movsl
        pushl   %ebp
        leal    bootinfo(%ebp), %eax
        pushl   %eax
        movl    $KERNEL, %eax
        call    *%eax
        popl    %ecx
        popl    %ebp
        ljmpl   $CODE16, $pm16

        .code16
pm16:   movw    $DATA16, %ax            /* 64 KB limits, as real mode expects */
        movw    %ax, %ds
        movw    %ax, %es
        movw    %ax, %ss
        movw    %ax, %fs
        movw    %ax, %gs
        movl    %cr0, %eax
        andb    $0xFE, %al
        movl    %eax, %cr0
        ljmpw   *to16
rm16:   movw    %cs, %ax
        movw    %ax, %ds
        movw    save_ss, %ss
        movw    save_sp, %sp
        subw    $2, %sp                 /* the flags pushed before the switch */
        xorw    %ax, %ax
        movw    %ax, %fs
        movw    %ax, %gs
        lidtl   idtr
        movb    a20, %al
        andb    $0xFE, %al
        outb    %al, $0x92
        popf
        movw    $m_bad, %si
        jmp     print

guest:  movw    %cs, %ax                /* DOS is a guest from here on */
        movw    %ax, %ds
        popf
        lesw    request, %bx
        movw    $resident_end, %es:14(%bx)
        movw    $m_ok, %si
print:  movb    $0x0E, %ah
        movw    $7, %bx
        lodsb
        orb     %al, %al
        jz      1f
        pushw   %si
        int     $0x10
        popw    %si
        jmp     print
1:      ret

m_ok:   .asciz  "Heart: DOS runs as a guest of the 32-bit kernel.\r\n"
m_skip: .asciz  "Heart: not started (Ctrl held).\r\n"
m_busy: .asciz  "Heart: not started, the processor is already in protected mode.\r\n"
m_mem:  .asciz  "Heart: not started, too little memory.\r\n"
m_bad:  .asciz  "Heart: the kernel refused to start.\r\n"

        .balign 8
gdt:    .quad   0
        .quad   0x00CF9A000000FFFF      /* 32-bit code, all memory */
        .quad   0x00CF92000000FFFF      /* 32-bit data */
gdt16c: .quad   0x00009A000000FFFF      /* this segment as 16-bit code and data */
gdt16d: .quad   0x000092000000FFFF
gdtr:   .word   gdtr - gdt - 1
        .long   0
idtr:   .word   0
        .long   0
to32:   .long   0
        .word   CODE32
to16:   .word   rm16, 0
save_ss: .word  0
save_sp: .word  0
a20:    .byte   0
        .balign 4
bootinfo:                               /* struct boot */
        .long   kernel_size
b_ext:  .long   0
b_stub: .long   0
b_cmdline: .long 0
b_cs:   .long   0
        .long   guest
b_ss:   .long   0
b_sp:   .long   0
        .long   int15
        .balign 16
        .skip   1024
stack_top:
kernel: .incbin "kernel.bin"
        .set    kernel_size, . - kernel
