/*
 * I/O ports the guest may not reach directly: the interrupt controllers, and whatever switches the A20 line or resets the machine.
 * All others are open for now.
 */
#include "heart.h"

extern u32 *low_pages;                  /* paging.c: the page table of the first 4 MB */
u32 a20 = 1;
static u8 kbd_write, kbd_read;          /* the next byte at port 60h is the keyboard controller's output port */

/* Off: 100000h to 10FFFFh is the first 64 KB again, as on an 8086. The real line stays on. */
static void set_a20(u32 on)
{
    u32 i;
    if (a20 == on) return;
    a20 = on;
    for (i = 0; i < 16; i++) low_pages[256 + i] = (on ? 0x100000 + i * PAGE : i * PAGE) | 7;
    __asm__ volatile("movl %%cr3, %%eax; movl %%eax, %%cr3" : : : "eax", "memory");
}

void restart(const char *why)
{
    logf("Heart: restart (%s)\n", why);
    while (inb(0x64) & 2) ;
    outb(0x64, 0xFE);
    for (;;) __asm__ volatile("cli; hlt");
}

void ports_init(u8 *map)
{
    static const u16 closed[] = { 0x20, 0x21, 0xA0, 0xA1, 0x60, 0x64, 0x92 };
    u32 i;
    for (i = 0; i < sizeof closed / sizeof closed[0]; i++) map[closed[i] >> 3] |= 1u << (closed[i] & 7);
}

static void out8(u32 port, u8 v)
{
    switch (port) {
    case 0x20: case 0x21: case 0xA0: case 0xA1: pic_write(port, v); return;
    case 0x92:
        if (v & 1) restart("port 92h");
        set_a20(v >> 1 & 1); return;
    case 0x64:
        kbd_write = kbd_read = 0;
        if (v >= 0xF0 && !(v & 1)) restart("keyboard controller");
        if (v == 0xD1) { kbd_write = 1; return; }
        if (v == 0xDD || v == 0xDF) { set_a20(v == 0xDF); return; }
        if (v == 0xD0) kbd_read = 1;
        break;
    case 0x60:
        if (!kbd_write) break;
        kbd_write = 0;
        if (!(v & 1)) restart("keyboard controller");
        set_a20(v >> 1 & 1); return;
    }
    outb((u16)port, v);
}

static u8 in8(u32 port)
{
    u8 v;
    switch (port) {
    case 0x20: case 0x21: case 0xA0: case 0xA1: return pic_read(port);
    case 0x92: return (inb(0x92) & 0xFC) | a20 << 1;
    case 0x60:
        v = inb(0x60);
        if (kbd_read) { kbd_read = 0; v = (v & 0xFD) | a20 << 1; }
        return v;
    }
    return inb((u16)port);
}

/* IN and OUT of 1, 2 or 4 bytes. The wider ones reach neighbouring ports, so they are done byte by byte. */
u32 port_in(u32 port, u32 size)
{
    u32 v = 0, i;
    for (i = 0; i < size; i++) v |= (u32)in8((port + i) & 0xFFFF) << 8 * i;
    return v;
}

void port_out(u32 port, u32 size, u32 v)
{
    u32 i;
    for (i = 0; i < size; i++) out8((port + i) & 0xFFFF, (u8)(v >> 8 * i));
}
