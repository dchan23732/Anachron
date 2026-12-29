/*
 * Memory above 1 MB, as the guest knows it: INT 15h functions 88h and E801h (how much) and 87h (copy). The BIOS would switch to protected mode
 * for a copy, which a guest cannot do. The kernel's megabyte is left out: beyond 10FFFFh the guest's addresses continue behind it.
 */
#include "heart.h"

u32 guest_ext_kb;

/* A guest's address as a real one; 0 if it is not the guest's. */
static u32 real(u32 a)
{
    if (a < KERNEL) return a;
    if (a >= 0x100000 + guest_ext_kb * 1024) return 0;
    return a + RESERVED;
}

static u32 base(const u8 *d) { return d[2] | (u32)d[3] << 8 | (u32)d[4] << 16 | (u32)d[7] << 24; }

int bios_memory(struct frame *f)
{
    u32 ah = f->eax >> 8 & 0xFF, n, src, dst, a, b, part, i;
    const u8 *t;

    if (ah == 0x88) {
        f->eax = (f->eax & 0xFFFF0000u) | (guest_ext_kb > 0xFFFF ? 0xFFFF : guest_ext_kb);
        f->eflags &= ~1u;
        return 1;
    }
    if ((f->eax & 0xFFFF) == 0xE801) {                          /* KB up to 16 MB, and 64 KB blocks above */
        a = guest_ext_kb > 15360 ? 15360 : guest_ext_kb; b = (guest_ext_kb - a) / 64;
        f->eax = f->ecx = a; f->ebx = f->edx = b; f->eflags &= ~1u;
        return 1;
    }
    if ((f->eax & 0xFFFF) == 0xE820 || ah == 0x89) {            /* the memory map shows the kernel's part; 89h enters protected mode */
        f->eax = (f->eax & 0xFFFF00FFu) | 0x8600; f->eflags |= 1;
        return 1;
    }
    if (ah != 0x87) return 0;
    t = (const u8 *)((f->es & 0xFFFF) * 16 + (f->esi & 0xFFFF));
    n = (f->ecx & 0xFFFF) * 2; src = base(t + 16); dst = base(t + 24);
    ah = n > 0x10000 ? 2 : 0;
    for (; n && !ah; n -= part, src += part, dst += part) {     /* page by page: both sides may cross the kernel's place */
        part = PAGE - (src & (PAGE - 1));
        if (part > PAGE - (dst & (PAGE - 1))) part = PAGE - (dst & (PAGE - 1));
        if (part > n) part = n;
        a = real(src); b = real(dst);
        if ((!a && src) || (!b && dst)) { ah = 2; break; }
        for (i = 0; i < part; i++) ((volatile u8 *)b)[i] = ((u8 *)a)[i];
    }
    f->eax = (f->eax & 0xFFFF00FFu) | ah << 8;
    f->eflags = ah ? (f->eflags | 1) & ~0x40u : (f->eflags & ~1u) | 0x40;
    return 1;
}
