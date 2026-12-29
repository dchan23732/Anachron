/*
 * The guest: DOS, the BIOS and every program, in virtual 8086 mode with IOPL 0.
 *
 * Instructions that touch the interrupt flag stop with a general protection fault, and are done here on a virtual flag.
 * Hardware interrupts always reach the kernel. They go on to the guest's own handler as its flag and its interrupt controller
 * (pic.c) allow.
 */
#include "heart.h"

extern char stack_top[];
u8 tss[104 + 8192 + 1];                 /* task state and the map of I/O ports: a bit set means the kernel does it */
struct stats stats;

static u32 vif;                         /* the guest's interrupt flag: F_IF or 0 */
static u32 vhigh;                       /* its IOPL and NT flags: programs set and read them to tell processors apart */
static u32 hook_cs, hook_ip, bios15;    /* our entry in the INT 15h chain (stub.S), and the one behind it */
static u32 nmi;                         /* an NMI is waiting */

#define SAFE  0x00000DD5u               /* flags the guest really owns: CF PF AF ZF SF TF DF OF */
#define HIGH  0x00007000u

static u8 *at(u32 seg, u32 off) { return (u8 *)(seg * 16 + (off & 0xFFFF)); }

static void push16(struct frame *f, u32 v)
{
    f->esp = (f->esp & 0xFFFF0000u) | ((f->esp - 2) & 0xFFFF);
    *at(f->ss, f->esp) = (u8)v; *at(f->ss, f->esp + 1) = (u8)(v >> 8);
}

static u32 pop16(struct frame *f)
{
    u32 v = *at(f->ss, f->esp) | (u32)*at(f->ss, f->esp + 1) << 8;
    f->esp = (f->esp & 0xFFFF0000u) | ((f->esp + 2) & 0xFFFF);
    return v;
}

static u32 pop(struct frame *f, int wide) { u32 v = pop16(f); return wide ? v | pop16(f) << 16 : v; }

static u32 get_flags(struct frame *f) { return (f->eflags & (SAFE | 0x240000)) | vif | vhigh | 2; }

static void set_flags(struct frame *f, u32 v, int wide)
{
    u32 own = SAFE | (wide ? 0x240000 : 0);             /* with 32 bits also AC and ID */
    f->eflags = (f->eflags & ~own) | (v & own) | F_VM | F_IF | 2;
    vif = v & F_IF; vhigh = v & HIGH;
}

/* What the processor does for INT in real mode. */
static void interrupt(struct frame *f, u32 n)
{
    push16(f, get_flags(f)); push16(f, f->cs); push16(f, f->eip);
    f->eip = *(u16 *)(n * 4); f->cs = *(u16 *)(n * 4 + 2);
    f->eflags &= ~(u32)F_TF; vif = 0;
}

/* Hand over what is waiting. */
static void deliver(struct frame *f)
{
    if (nmi) { nmi = 0; interrupt(f, 2); return; }
    if (vif && pic_pending()) interrupt(f, pic_accept());
}

void guest_irq(struct frame *f, u32 irq)
{
    stats.irqs++;
    pic_raise(irq);
    if (!IS_GUEST(f)) return;           /* the kernel was waiting in halt() */
    if (!vif) stats.held++;
    deliver(f);
}

void guest_nmi(struct frame *f)
{
    nmi = 1;
    if (IS_GUEST(f)) deliver(f);
}

/* HLT: wait for something the guest can take. With its interrupts off only an NMI or a reset helps, as on the real machine. */
static void halt(void)
{
    stats.hlt++;
    while (!nmi && !(vif && pic_pending())) __asm__ volatile("sti; hlt; cli" : : : "memory");
}

/* An instruction only a kernel may use. Real mode has no such limit, so say what it was; the guest sees an invalid opcode. */
static void odd(struct frame *f)
{
    u8 *p = at(f->cs, f->eip);
    if (f->cs == 0xF000 && f->vector == 13) restart("the BIOS wants the whole machine");       /* a jump to FFFF:0, INT 19h, Ctrl-Alt-Del */
    if (stats.odd++ < 40)
        logf("Heart: guest fault %u (%x) at %x:%x  %b %b %b %b %b %b %b %b\n", f->vector, f->error, f->cs, f->eip, p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7]);
    interrupt(f, 6);
}

static void io(struct frame *f, u32 op, u32 port, int wide)
{
    u32 size = !(op & 1) ? 1 : wide ? 4 : 2, keep = size == 1 ? 0xFFFFFF00u : size == 2 ? 0xFFFF0000u : 0;
    stats.io++;
    if (op & 2) port_out(port, size, f->eax);
    else f->eax = (f->eax & keep) | port_in(port, size);
}

/* Harmless system instructions that real mode allows: CLTS, and reading CR0. 1 = done. */
static int system_op(struct frame *f, u32 *ip)
{
    u32 op = *at(f->cs, *ip), m = *at(f->cs, *ip + 1), v;

    if (op == 0x06) { __asm__ volatile("clts"); *ip += 1; return 1; }
    if (op == 0x20 && (m & 0xF8) == 0xC0) {
        __asm__ volatile("movl %%cr0, %0" : "=r"(v));
        *(m == 0xC4 ? &f->esp : &(&f->eax)[-(int)(m & 7)]) = v;     /* registers lie in memory from edi up to eax */
        *ip += 2; return 1;
    }
    return 0;
}

static void privileged(struct frame *f)
{
    u32 ip = f->eip, v, step = f->eflags & F_TF;
    int wide = 0, n;

    for (n = 0; n < 8; n++, ip++) {     /* prefixes */
        u8 c = *at(f->cs, ip);
        if (c == 0x66) wide = 1;
        else if (c != 0x67 && c != 0xF2 && c != 0xF3 && c != 0x2E && c != 0x36 && c != 0x3E && c != 0x26 && c != 0x64 && c != 0x65) break;
    }
    v = *at(f->cs, ip++);
    switch (v) {
    case 0xFA:                                          /* CLI */
        stats.cli++; vif = 0; break;
    case 0xFB:                                          /* STI: works after the next instruction, which matters for STI HLT */
        stats.sti++; vif = F_IF;
        if (*at(f->cs, ip) == 0xF4) { ip++; halt(); }
        break;
    case 0x9C:                                          /* PUSHF */
        stats.pushf++; v = get_flags(f);
        if (wide) push16(f, v >> 16);
        push16(f, v); break;
    case 0x9D:                                          /* POPF */
        stats.popf++; set_flags(f, pop(f, wide), wide); break;
    case 0xCF:                                          /* IRET */
        stats.iret++; ip = pop(f, wide); f->cs = pop(f, wide) & 0xFFFF; set_flags(f, pop(f, wide), wide); break;
    case 0xCD:                                          /* INT n */
        stats.ints++; v = *at(f->cs, ip++); f->eip = ip & 0xFFFF;
        interrupt(f, v); return;
    case 0xF4:                                          /* HLT */
        halt(); break;
    case 0xE4: case 0xE5: case 0xE6: case 0xE7:         /* IN and OUT, port in the instruction */
        io(f, v, *at(f->cs, ip++), wide); break;
    case 0xEC: case 0xED: case 0xEE: case 0xEF:         /* port in DX */
        io(f, v, f->edx & 0xFFFF, wide); break;
    case 0x0F:
        if (system_op(f, &ip)) break;
        /* fall through */
    default:
        odd(f); return;
    }
    f->eip = ip & 0xFFFF;
    if (step) interrupt(f, 1);          /* a debugger is stepping: the processor cannot see the step we did for it */
}

/* The guest has called INT 15h and arrived at our entry. */
static void int15(struct frame *f)
{
    u32 cf;
    if (!bios_memory(f) && !service(f)) { f->eip = bios15 & 0xFFFF; f->cs = bios15 >> 16; return; }
    cf = f->eflags & 0x41;                              /* the answer's carry and zero, the caller's other flags */
    f->eip = pop16(f); f->cs = pop16(f); set_flags(f, (pop16(f) & ~0x41u) | cf, 0);
}

void guest_fault(struct frame *f)
{
    stats.faults++;
    if (f->vector == 6 && f->eip == hook_ip && f->cs == hook_cs) { int15(f); deliver(f); return; }
    switch (f->vector) {
    case 13: privileged(f); break;
    case 0: case 1: case 3: case 4: case 5: case 6: case 7: interrupt(f, f->vector); break;
    default: odd(f);
    }
    deliver(f);
}

void guest_start(struct boot *b)
{
    static struct frame f;
    u32 t = (u32)tss, size = sizeof tss - 1;

    *(u32 *)(tss + 4) = (u32)stack_top;                 /* the kernel's stack when the guest is interrupted */
    *(u32 *)(tss + 8) = 0x10;
    *(u16 *)(tss + 102) = 104;                          /* where the port map starts */
    tss[104 + 8192] = 0xFF;
    ports_init(tss + 104);
    gdt[10] = t << 16 | size;
    gdt[11] = (t & 0xFF000000u) | (size & 0xF0000) | 0x8900 | (t >> 16 & 0xFF);
    load_tables();
    pic_init();
    bios15 = *(u32 *)(0x15 * 4); hook_cs = b->cs; hook_ip = b->int15;
    *(u32 *)(0x15 * 4) = hook_cs << 16 | hook_ip;
    f.eip = b->ip; f.cs = b->cs; f.ss = b->ss; f.esp = b->sp; f.eflags = F_VM | F_IF | 2;
    enter_guest(&f);
}
