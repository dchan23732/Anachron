/* Kernel entry and processor faults. */
        .section .head, "ax"
        .globl  _start
_start: jmp     1f
        .balign 8
        .ascii  "HEART01\0"             /* +8: lets the host find the log in memory */
        .long   log_text                /* +16 */
        .long   log_used                /* +20: address of the count */

        /* called by the loader with a struct boot * on its stack; the answer goes back in eax */
1:      movl    4(%esp), %esi
        movl    %esp, %ebx
        movl    $_edata, %edi
        movl    $_end, %ecx
        subl    %edi, %ecx
        xorl    %eax, %eax
        cld
        rep stosb
        movl    $stack_top, %esp
        pushl   %esi
        call    kmain
        movl    %ebx, %esp
        ret

        .text
        .macro  NOERR n
        .balign 8
        pushl   $0
        pushl   $\n
        jmp     common
        .endm
        .macro  ERR n
        .balign 8
        pushl   $\n
        jmp     common
        .endm

        .balign 8
        .globl  trap_table              /* 32 entries, 16 bytes apart */
trap_table:
        .irp    n, 0,1,2,3,4,5,6,7
        .balign 16
        NOERR   \n
        .endr
        .balign 16
        ERR     8
        .balign 16
        NOERR   9
        .irp    n, 10,11,12,13,14
        .balign 16
        ERR     \n
        .endr
        .balign 16
        NOERR   15
        .balign 16
        NOERR   16
        .balign 16
        ERR     17
        .irp    n, 18,19,20,21,22,23,24,25,26,27,28,29,30,31
        .balign 16
        NOERR   \n
        .endr
        .irp    n, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15       /* hardware interrupts: vectors 50h to 5Fh */
        .balign 16
        NOERR   (0x50 + \n)
        .endr

common: pushal
        movl    $0x10, %eax             /* coming from the guest, the data segments are not ours */
        movw    %ax, %ds
        movw    %ax, %es
        cld
        pushl   %esp
        call    trap
        addl    $4, %esp
trap_exit:
        popal
        addl    $8, %esp
        iret

        .globl  enter_guest
enter_guest:
        movl    4(%esp), %esp
        jmp     trap_exit

        .globl  load_tables
load_tables:
        lgdt    gdtr
        ljmp    $0x08, $1f
1:      movl    $0x10, %eax
        movw    %ax, %ds
        movw    %ax, %es
        movw    %ax, %ss
        movl    $0x28, %eax
        ltr     %ax
        ret

        .data
        .balign 8
        .globl  gdt
gdt:    .long   0, 0
        .long   0x0000FFFF, 0x00CF9A00  /* 08 code, all memory */
        .long   0x0000FFFF, 0x00CF9200  /* 10 data */
        .long   0, 0
        .long   0, 0
        .long   0, 0                    /* 28 task state, filled in by guest_start */
gdtr:   .word   gdtr - gdt - 1
        .long   gdt

        .bss
        .balign 16
        .globl  stack_top
        .skip   8192
stack_top:
