/*
 * Memory map. All of it one to one for now: DMA needs that for the first megabyte, and it keeps step 2 simple.
 *   0 to 10FFFFh   the guest's: 1 MB and the 64 KB above it that real-mode addresses can reach
 *   110000h to 20FFFFh   the kernel's; the guest cannot touch it
 *   from 210000h   free. The guest reaches it only through the BIOS call in memory.c
 */
#include "heart.h"

extern char _end[];

u32 *low_pages;

void paging_init(u32 ext_kb)
{
    u32 *dir = (u32 *)(((u32)_end + PAGE - 1) & ~(PAGE - 1u)), *t = dir + 1024;
    u32 top = 0x100000 + ext_kb * 1024, a, i;

    low_pages = t;
    for (i = 0; i < 1024; i++) dir[i] = 0;
    for (a = 0; a < top; t += 1024) {
        dir[a >> 22] = (u32)t | 7;
        for (i = 0; i < 1024; i++, a += PAGE) t[i] = a >= top ? 0 : a < 0x110000 ? a | 7 : a | 3;      /* 7: present, writable, user */
    }
    if ((u32)t > KERNEL + RESERVED) panic(0, "page tables do not fit");
    guest_ext_kb = ext_kb - RESERVED / 1024;
    logf("Heart: paging on, tables at %X to %X\n", (u32)dir, (u32)t);
    __asm__ volatile("movl %0, %%cr3; movl %%cr0, %%eax; orl $0x80000000, %%eax; movl %%eax, %%cr0; jmp 1f; 1:" : : "r"(dir) : "eax", "memory");
}
