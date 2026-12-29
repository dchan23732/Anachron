/* A .COM file: the interrupt controllers, the A20 line and the BIOS memory calls. The answers must be the same with and without the kernel. */
        .code16
        .globl  _start
_start: cld
        inb $0x21, %al; orb $0x01, %al; andb $0x01, %al; call show
        /* a tick while interrupts are off is requested, not in service */
        call quiet
        movb $0x0A, %al; outb %al, $0x20; inb $0x20, %al; andb $1, %al; movb %al, r1
        movb $0x0B, %al; outb %al, $0x20; inb $0x20, %al; andb $1, %al; movb %al, r2
        /* in the handler it is in service; after a specific end it is not */
        pushw %ds; xorw %ax, %ax; movw %ax, %ds; movl 8*4, %eax; movw $h8, 8*4; movw %cs, 8*4+2; popw %ds; movl %eax, old8
        call open; movb r1, %al; call show; movb r2, %al; call show; movb seen, %al; call show; movb after, %al; call show
        /* masked: it stays away, and comes when the mask goes. Nothing is printed before that: DOS would let interrupts in */
        cli; movb $0, seen; inb $0x21, %al; movb %al, mask; orb $1, %al; outb %al, $0x21; call quiet; call open; movb seen, %al; movb %al, r1; inb $0x21, %al; andb $1, %al; movb %al, r2
        movb mask, %al; outb %al, $0x21; call open; movb seen, %al; movb %al, r3
        movb r1, %al; call show; movb r2, %al; call show; movb r3, %al; call show
        /* moved to vector 68h, as DOS extenders do, and back */
        pushw %ds; xorw %ax, %ax; movw %ax, %ds; movw $h68, 0x68*4; movw %cs, 0x68*4+2; popw %ds
        movb $0x68, %al; call moveto; call quiet; call open; movb $0x08, %al; call moveto; movb at68, %al
        movl old8, %eax; pushw %ds; xorw %bx, %bx; movw %bx, %ds; movl %eax, 8*4; popw %ds; sti; movb at68, %al; call show
        /* A20 through port 92h: does FFFF:0510 show what is at 0000:0500? */
        call a20; inb $0x92, %al; andb $0xFC, %al; outb %al, $0x92; call a20; inb $0x92, %al; andb $2, %al; call show
        inb $0x92, %al; orb $2, %al; andb $0xFE, %al; outb %al, $0x92; call a20
        /* A20 through the keyboard controller */
        movb $0xDD, %al; call kbd; call a20; movb $0xDF, %al; call kbd; call a20
        /* the BIOS: copying above 1 MB and back */
        movw %ds, %ax; movw %ax, %es
        xorl %eax, %eax; movw %ds, %ax; shll $4, %eax; pushl %eax; addl $text, %eax; movl %eax, src+2; movb $0x93, src+5
        movl $0x300000, dst+2; movb $0x93, dst+5; movw $table, %si; movw $8, %cx; movb $0x87, %ah; int $0x15; movb $0, %al; adcb $0, %al; xchgb %ah, %al; call show
        popl %eax; addl $back, %eax; movl %eax, dst+2; movb $0x93, dst+5; movl $0x300000, src+2; movb $0x93, src+5
        movw $table, %si; movw $8, %cx; movb $0x87, %ah; int $0x15
        movw $back, %dx; movb $9, %ah; int $0x21
        movw $0x4C00, %ax; int $0x21

quiet:  cli; movw $4, %cx                /* interrupts off for two ticks: the timer's counter starts again twice in each */
1:      movw $-1, %dx
2:      movb $0, %al; outb %al, $0x43; inb $0x40, %al; movb %al, %ah; inb $0x40, %al; xchgb %al, %ah
        cmpw %dx, %ax; ja 3f; movw %ax, %dx; jmp 2b
3:      loop 1b
        ret
open:   sti; movw $50, %cx              /* let interrupts in for a moment, much shorter than a tick */
1:      inb $0x61, %al; loop 1b; cli; ret
kbd:    pushw %ax
1:      inb $0x64, %al; testb $2, %al; jnz 1b; popw %ax; outb %al, $0x64
2:      inb $0x64, %al; testb $2, %al; jnz 2b; ret
a20:    pushw %ds; pushw %es; cli; xorw %ax, %ax; movw %ax, %ds; decw %ax; movw %ax, %es
        movb 0x500, %bl; movb %es:0x510, %bh; movb $0x55, 0x500; movb $0xAA, %es:0x510; cmpb $0xAA, 0x500; sete %al; movb %bh, %es:0x510; movb %bl, 0x500
        sti; popw %es; popw %ds; call show; ret
moveto: movb %al, %ah; cli; inb $0x21, %al; pushw %ax; movb $0x11, %al; outb %al, $0x20; movb %ah, %al; outb %al, $0x21; movb $4, %al; outb %al, $0x21
        movb $1, %al; outb %al, $0x21; popw %ax; outb %al, $0x21; ret
h8:     pushw %ax; movb $0x0B, %al; outb %al, $0x20; inb $0x20, %al; orb %al, %cs:seen; movb $0x60, %al; outb %al, $0x20
        movb $0x0B, %al; outb %al, $0x20; inb $0x20, %al; movb %al, %cs:after; popw %ax; iret
h68:    pushw %ax; movb $1, %cs:at68; movb $0x20, %al; outb %al, $0x20; popw %ax; iret
show:   pushal; movb %al, %bh; movw $2, %cx
4:      rolb $4, %bh; movb %bh, %dl; andb $15, %dl; addb $'0', %dl; cmpb $'9', %dl; jbe 5f; addb $7, %dl
5:      movb $2, %ah; pushw %bx; pushw %cx; int $0x21; popw %cx; popw %bx; loop 4b
        movb $' ', %dl; movb $2, %ah; int $0x21; popal; ret
old8:   .long 0
r1:     .byte 0
r2:     .byte 0
r3:     .byte 0
seen:   .byte 0
after:  .byte 0xEE
mask:   .byte 0
at68:   .byte 0
table:  .fill 16, 1, 0
src:    .word 0xFFFF, 0, 0, 0
dst:    .word 0xFFFF, 0, 0, 0
        .fill 16, 1, 0
text:   .ascii "COPIED BY BIOS\r$"
back:   .ascii "NOT COPIED YET\r$"
