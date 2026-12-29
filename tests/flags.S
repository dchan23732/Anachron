/* A .COM file that asks the processor awkward questions and prints the answers. Run with and without the kernel: they must agree. */
        .code16
        .globl  _start
_start: cld
        movw    $m, %di
        /* 1-4: the interrupt flag through CLI, STI, PUSHF, POPF */
        cli;  pushf; popw %ax; call show
        sti;  pushf; popw %ax; call show
        cli;  pushf; sti; popf; pushf; popw %ax; call show
        pushfl; popl %eax; andl $0x00020200, %eax; call show; shrl $16, %eax; call show
        /* 5: IOPL and NT can be set, as on a 386 in real mode */
        sti; pushw $0x7202; popf; pushf; popw %ax; call show; pushw $0x0202; popf
        /* 6: AC and ID through POPFD */
        pushfl; popl %eax; movl %eax, %ecx; xorl $0x240000, %eax; pushl %eax; popfl; pushfl; popl %eax; xorl %ecx, %eax; pushl %ecx; popfl
        shrl $16, %eax; andw $0x20, %ax; call show
        /* 7: arithmetic flags survive a trap */
        stc; pushf; cli; sti; popw %ax; call show
        xorw %ax, %ax; pushf; popw %ax; call show
        movb $0x7F, %al; addb $1, %al; pushf; popw %ax; call show
        std; pushf; popw %ax; cld; call show
        /* 8: our own handler sees the flag cleared, and IRET brings it back */
        pushw %ds; xorw %ax, %ax; movw %ax, %ds; movw $h60, 0x60*4; movw %cs, 0x60*4+2; movw $h1, 1*4; movw %cs, 1*4+2; movw $h3, 3*4; movw %cs, 3*4+2; movw $h4, 4*4; movw %cs, 4*4+2; movw $h6, 6*4; movw %cs, 6*4+2; popw %ds
        sti; int $0x60; movw %bx, %ax; call show; pushf; popw %ax; call show
        cli; int $0x60; pushf; popw %ax; call show; sti
        /* 9: breakpoint, overflow, invalid opcode */
        xorw %bx, %bx; int3; movw %bx, %ax; call show
        movb $0x7F, %al; addb $1, %al; into; movw %bx, %ax; call show
        ud2; movw %bx, %ax; call show
        /* 10: single steps through instructions that trap: how many, and where */
        xorw %cx, %cx; xorw %dx, %dx; pushf; popw %ax; orw $0x100, %ax; pushw %ax; popf
        nop; nop; cli; nop; sti; nop; pushf; popw %bx; nop
        andw $0xFEFF, %bx; pushw %bx; popf
        nop; movw %cx, %ax; call show; movw %dx, %ax; call show
        /* 11: IRET with 32 bits */
        cli; pushfl; pushl $0; addw $4, %sp; movw %cs, %ax
        movzwl %ax, %eax; pushl %eax; pushl $1f; sti; iretl
1:      pushf; popw %ax; call show; sti
        /* 12: STI HLT wakes at the next timer tick, four times */
        pushw %ds; movw $0x40, %ax; movw %ax, %ds; movw 0x6C, %si; popw %ds; movw $200, %cx
2:      cli; sti; hlt; pushw %ds; movw $0x40, %ax; movw %ax, %ds; movw 0x6C, %ax; popw %ds; subw %si, %ax; cmpw $4, %ax; jae 3f; loop 2b
3:      movw $4, %bx; subw %ax, %bx; movw %bx, %ax; call show
        /* 13: the stack pointer wraps inside its segment */
        movw %sp, %bp; movw $2, %sp; cli; pushw $0x1234; pushw $0x5678; popw %ax; popw %bx; movw %bp, %sp; sti; call show; movw %bx, %ax; call show
        movw $m_end, %dx; movb $9, %ah; int $0x21; movw $0x4C00, %ax; int $0x21
h60:    pushf; popw %bx; iret
h1:     incw %cx; pushw %bp; movw %sp, %bp; addw 2(%bp), %dx; subw $_start, %dx; popw %bp; iret
h3:     orw $1, %bx; iret
h4:     orw $2, %bx; iret
h6:     orw $4, %bx; pushw %bp; movw %sp, %bp; addw $2, 2(%bp); popw %bp; iret
show:   pushal; movw %ax, %bx; movw $4, %cx
4:      rolw $4, %bx; movb %bl, %dl; andb $15, %dl; addb $'0', %dl; cmpb $'9', %dl; jbe 5f; addb $7, %dl
5:      movb $2, %ah; pushw %bx; int $0x21; popw %bx; loop 4b
        movb $' ', %dl; movb $2, %ah; int $0x21; popal; ret
m:      .word 0
m_end:  .ascii "END\r\n$"
