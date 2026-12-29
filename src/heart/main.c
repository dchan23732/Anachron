/* Heart: start, look around, and go on with DOS as a guest. */
#include "heart.h"

extern char _start[], _edata[], _end[];

static u32 checksum(struct boot *b)
{
    u32 n = 0, i;
    for (i = 0; i < b->size / 4; i++) n += ((u32 *)_start)[i];
    return n;
}

/* Is WORD in the DEVICE= line? DOS has made it upper case. */
static int option(struct boot *b, const char *word)
{
    const char *p = (const char *)b->cmdline;
    int i, n;

    for (n = 0; n < 128 && p[n] != '\r' && p[n] != '\n' && p[n]; n++) {
        for (i = 0; word[i] && (p[n + i] & (p[n + i] >= 'a' && p[n + i] <= 'z' ? 0xDF : 0xFF)) == word[i]; i++) ;
        if (!word[i]) return 1;
    }
    return 0;
}

/* Deliberate faults, for the tests: DEVICE=C:\ANACHRON\HEART.SYS /FAULT:DE */
static void plant(struct boot *b)
{
    if (option(b, "/FAULT:DE")) __asm__ volatile("xorl %%ecx, %%ecx; divl %%ecx" : : : "eax", "ecx", "edx");     /* C would optimise it away */
    if (option(b, "/FAULT:UD")) __asm__ volatile("ud2");
    if (option(b, "/FAULT:GP")) __asm__ volatile("movl $0x7770, %%eax; movw %%ax, %%fs" : : : "eax");
    if (option(b, "/FAULT:HANG")) for (;;) ;
}

u32 kmain(struct boot *b)
{
    u32 cr0;

    logf("Heart: kernel at %X, %u bytes and %u of data\n", (u32)_start, b->size, (u32)(_end - _edata));
    if (b->size != (u32)(_edata - _start)) { logf("Heart: wrong size\n"); return 1; }
    trap_init();
    if (checksum(b)) { logf("Heart: damaged while loading\n"); return 2; }
    __asm__ volatile("movl %%cr0, %0" : "=r"(cr0));
    logf("Heart: 32-bit, cr0 %X, %u KB above 1 MB, loader at %X\n", cr0, b->ext_kb, b->stub);
    plant(b);
    if (b->ext_kb < 64 + RESERVED / 1024) { logf("Heart: too little memory\n"); return 4; }
    paging_init(b->ext_kb);
    logf("Heart: DOS is now a guest\n");
    guest_start(b);
    return 3;
}
