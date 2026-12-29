/* Everything that interrupts: processor faults and hardware. What comes from the guest goes to vm86.c; a fault of the kernel itself stops the machine. */
#include "heart.h"

extern u8 trap_table[];
static u32 idt[2 * 256];

void trap_init(void)
{
    struct { u16 pad, limit; u32 base; } d;
    u16 cs;
    u32 i, a;

    __asm__ volatile("movw %%cs, %0" : "=r"(cs));
    for (i = 0; i < 48; i++) {
        u32 v = i < 32 ? i : IRQ_BASE + i - 32;
        a = (u32)trap_table + i * 16;
        idt[2 * v] = (u32)cs << 16 | (a & 0xFFFF);
        idt[2 * v + 1] = (a & 0xFFFF0000u) | (v == 3 || v == 4 ? 0xEE00 : 0x8E00);   /* interrupt gates; the guest may use INT3 and INTO */
    }
    d.limit = sizeof idt - 1; d.base = (u32)idt;
    __asm__ volatile("lidt (%0)" : : "r"(&d.limit) : "memory");     /* "memory": the compiler must really store d and idt */
}

static const char *const names[] = {
    "divide error", "debug", "NMI", "breakpoint", "overflow", "bound", "invalid opcode", "no coprocessor", "double fault", "coprocessor overrun",
    "invalid TSS", "segment not present", "stack fault", "general protection", "page fault"
};

/* Show the last lines of the log in white on red, whatever state the screen is in. */
static void red_screen(u32 from)
{
    volatile u16 *v = (volatile u16 *)0xB8000;
    u32 row = 0, col = 0;
    int i;

    for (i = 0; i < 80 * 25; i++) v[i] = 0x4F20;
    for (; from != log_used && row < 25; from++) {
        char c = log_text[from % 16384];
        if (c == '\n') { row++; col = 0; }
        else if (col < 80) v[row * 80 + col++] = (u16)(0x4F00 | (u8)c);
    }
}

void panic(struct frame *f, const char *why)
{
    u32 from = log_used, cr0, cr2, cr3;
    int i;

    __asm__ volatile("movl %%cr0, %0" : "=r"(cr0));
    __asm__ volatile("movl %%cr2, %0" : "=r"(cr2));
    __asm__ volatile("movl %%cr3, %0" : "=r"(cr3));
    logf("\nHEART STOPPED: %s\n\n", why);
    if (f) {
        logf("vector %u  error %X  eip %X  cs %x  eflags %X\n", f->vector, f->error, f->eip, f->cs, f->eflags);
        logf("eax %X  ebx %X  ecx %X  edx %X\nesi %X  edi %X  ebp %X  esp %X\n", f->eax, f->ebx, f->ecx, f->edx, f->esi, f->edi, f->ebp, f->esp0 + 20);
        if (IS_GUEST(f)) logf("guest: ss:sp %x:%x  ds %x  es %x  fs %x  gs %x\n", f->ss, f->esp, f->ds, f->es, f->fs, f->gs);
        logf("cr0 %X  cr2 %X  cr3 %X\ncode", cr0, cr2, cr3);
        if (IS_GUEST(f)) for (i = 0; i < 12; i++) logf(" %b", ((u8 *)(f->cs * 16 + (f->eip & 0xFFFF)))[i]);
        else if (f->eip >= 0x110000 && f->eip < 0x200000) for (i = 0; i < 12; i++) logf(" %b", ((u8 *)f->eip)[i]);
        logf("\n");
    }
    logf("\nThe machine is stopped. Restart it; a system on trial is undone.\n");
    red_screen(from);
    for (;;) __asm__ volatile("cli; hlt");
}

void trap(struct frame *f)
{
    if (f->vector >= IRQ_BASE) { guest_irq(f, f->vector - IRQ_BASE); return; }
    if (f->vector == 2) { guest_nmi(f); return; }
    if (IS_GUEST(f) && f->vector != 8 && f->vector != 14) { guest_fault(f); return; }
    panic(f, f->vector < 15 ? names[f->vector] : "unexpected fault");
}
