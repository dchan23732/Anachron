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

common: pushal
        pushl   %esp
        call    trap
        addl    $4, %esp
        popal
        addl    $8, %esp
        iret

        .bss
        .balign 16
        .skip   8192
stack_top:
