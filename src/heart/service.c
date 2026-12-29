/*
 * What the kernel tells the guest about itself: INT 15h with AX=4845h ("HE") and a function in BL. Anything else leaves carry set.
 *   0  AX=4845h, BX=version (0003h: M2 step 3), CX=KB above 1 MB for the guest, DX=1 if A20 is on
 *   1  copy the counters (struct stats) to ES:DI, at most CX bytes; CX=bytes copied
 *   2  copy the log from position SI:DX to ES:DI, at most CX bytes; CX=bytes copied, SI:DX=position after them
 */
#include "heart.h"

#define SET16(r, v) ((r) = ((r) & 0xFFFF0000u) | ((v) & 0xFFFF))
#define LOG_SIZE 16384

int service(struct frame *f)
{
    u8 *to = (u8 *)((f->es & 0xFFFF) * 16 + (f->edi & 0xFFFF));
    u32 n = f->ecx & 0xFFFF, i, pos;

    if ((f->eax & 0xFFFF) != 0x4845) return 0;
    if (n > 0x10000 - (f->edi & 0xFFFF)) n = 0x10000 - (f->edi & 0xFFFF);
    f->eflags &= ~1u;
    switch (f->ebx & 0xFF) {
    case 0:
        SET16(f->ebx, 3); SET16(f->ecx, guest_ext_kb); SET16(f->edx, a20); break;
    case 1:
        if (n > sizeof stats) n = sizeof stats;
        for (i = 0; i < n; i++) to[i] = ((u8 *)&stats)[i];
        SET16(f->ecx, n); break;
    case 2:
        pos = (f->esi & 0xFFFF) << 16 | (f->edx & 0xFFFF);
        if (log_used > LOG_SIZE && pos < log_used - LOG_SIZE) pos = log_used - LOG_SIZE;
        for (i = 0; i < n && pos < log_used; i++) to[i] = (u8)log_text[pos++ % LOG_SIZE];
        SET16(f->ecx, i); SET16(f->esi, pos >> 16); SET16(f->edx, pos); break;
    default:
        f->eflags |= 1;
    }
    return 1;
}
