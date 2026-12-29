/*
 * The guest: DOS, the BIOS and every program, in virtual 8086 mode with IOPL 0.
 *
 * Instructions that touch the interrupt flag stop with a general protection fault, and are done here on a virtual flag.
 * Hardware interrupts always reach the kernel. They go on to the guest's own handler at once if its flag allows, or are held
 * until it does. The guest's handlers talk to the interrupt controller themselves, so one that is held is also not yet acknowledged.
 */
#include "heart.h"

extern char stack_top[];
u8 tss[104 + 8192 + 1];                 /* task state and the map of I/O ports: all open for now */
struct stats stats;

static u32 vif;                         /* the guest's interrupt flag: F_IF or 0 */
static u32 vhigh;                       /* its IOPL and NT flags: programs set and read them to tell processors apart */
static u32 held;                        /* hardware interrupts waiting, one bit each */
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

/* Hand over what is waiting, in the interrupt controller's order: 0, 1, 8 to 15, 3 to 7. */
static void deliver(struct frame *f)
{
    static const u8 order[] = { 0, 1, 2, 8, 9, 10, 11, 12, 13, 14, 15, 3, 4, 5, 6, 7 };
    u32 i, n;

    if (nmi) { nmi = 0; interrupt(f, 2); return; }
    if (!vif || !held) return;
    for (i = 0; i < 16; i++) {
        n = order[i];
        if (held & 1u << n) { held &= ~(1u << n); interrupt(f, n < 8 ? 8 + n : 0x70 + n - 8); return; }
    }
}

void guest_irq(struct frame *f, u32 irq)
{
    stats.irqs++;
    held |= 1u << irq;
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
    while (!nmi && !(vif && held)) __asm__ volatile("sti; hlt; cli" : : : "memory");
}

/* An instruction only a kernel may use. Real mode has no such limit, so say what it was; the guest sees an invalid opcode. */
static void odd(struct frame *f)
{
    u8 *p = at(f->cs, f->eip);
    if (stats.odd++ < 40)
        logf("Heart: guest fault %u (%x) at %x:%x  %b %b %b %b %b %b %b %b\n", f->vector, f->error, f->cs, f->eip, p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7]);
    interrupt(f, 6);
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
        if (v == 0x15 && bios_memory(f)) return;
        interrupt(f, v); return;
    case 0xF4:                                          /* HLT */
        halt(); break;
    default:
        odd(f); return;
    }
    f->eip = ip & 0xFFFF;
    if (step) interrupt(f, 1);          /* a debugger is stepping: the processor cannot see the step we did for it */
}

void guest_fault(struct frame *f)
{
    stats.faults++;
    switch (f->vector) {
    case 13: privileged(f); break;
    case 0: case 1: case 3: case 4: case 5: case 6: case 7: interrupt(f, f->vector); break;
    default: odd(f);
    }
    deliver(f);
}

/* Move the hardware interrupts to IRQ_BASE. The masks stay as the BIOS set them. */
static void pic_init(void)
{
    u8 a = inb(0x21), b = inb(0xA1);
    outb(0x20, 0x11); outb(0xA0, 0x11);
    outb(0x21, IRQ_BASE); outb(0xA1, IRQ_BASE + 8);
    outb(0x21, 4); outb(0xA1, 2);
    outb(0x21, 1); outb(0xA1, 1);
    outb(0x21, a); outb(0xA1, b);
}

void guest_start(struct boot *b)
{
    static struct frame f;
    u32 t = (u32)tss, size = sizeof tss - 1;

    *(u32 *)(tss + 4) = (u32)stack_top;                 /* the kernel's stack when the guest is interrupted */
    *(u32 *)(tss + 8) = 0x10;
    *(u16 *)(tss + 102) = 104;                          /* where the port map starts */
    tss[104 + 8192] = 0xFF;
    gdt[10] = t << 16 | size;
    gdt[11] = (t & 0xFF000000u) | (size & 0xF0000) | 0x8900 | (t >> 16 & 0xFF);
    load_tables();
    pic_init();
    f.eip = b->ip; f.cs = b->cs; f.ss = b->ss; f.esp = b->sp; f.eflags = F_VM | F_IF | 2;
    enter_guest(&f);
}
