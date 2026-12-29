/*
 * The interrupt controllers. The kernel owns the real pair of 8259s and acknowledges every interrupt itself, at once.
 * The guest has a pair of its own, made of the variables below, and programs them as it likes.
 */
#include "heart.h"

static struct chip {
    u8 irr, isr, imr;           /* requested, in service, masked */
    u8 base;                    /* first vector */
    u8 init, icw4;              /* step of the initialisation sequence; 4th word wanted */
    u8 read_isr, poll, smm, aeoi;
} chip[2];

static u32 level;               /* lines that stay on until the device is served, one bit each */
static u32 parked;              /* such lines, kept off until the guest is done with them */
static const u16 cmd[2] = { 0x20, 0xA0 };

static u32 lowest(u32 v) { u32 n = 0; while (!(v & 1)) { v >>= 1; n++; } return n; }

static void set_masks(void)
{
    outb(0x21, (u8)((chip[0].imr | parked) & ~4u));             /* line 2 carries the second chip; its mask is kept in the variables */
    outb(0xA1, (u8)(chip[1].imr | parked >> 8));
}

void pic_init(void)
{
    chip[0].imr = inb(0x21); chip[1].imr = inb(0xA1);
    chip[0].base = 0x08; chip[1].base = 0x70;
    level = (inb(0x4D0) | (u32)inb(0x4D1) << 8) & 0xDEF8;
    outb(0x20, 0x11); outb(0xA0, 0x11);
    outb(0x21, IRQ_BASE); outb(0xA1, IRQ_BASE + 8);
    outb(0x21, 4); outb(0xA1, 2);
    outb(0x21, 1); outb(0xA1, 1);
    set_masks();
}

/* A real interrupt has come. */
void pic_raise(u32 irq)
{
    u32 c = irq >> 3, bit = 1u << (irq & 7);

    if ((irq & 7) == 7) {                                       /* a false alarm shows as line 7 without being in service */
        outb(cmd[c], 0x0B);
        if (!(inb(cmd[c]) & 0x80)) { if (c) outb(0x20, 0x20); return; }
    }
    if (level & 1u << irq) { parked |= 1u << irq; set_masks(); }
    if (c) outb(0xA0, 0x20);
    outb(0x20, 0x20);
    chip[c].irr |= bit;
}

/* The line this chip would report, or -1. extra: line 2 of the first chip, from the second. */
static int request(struct chip *p, u32 extra)
{
    u32 r = (p->irr | extra) & ~(u32)p->imr & 0xFF, s = p->smm ? p->isr & ~(u32)p->imr : p->isr, n;

    if (!r) return -1;
    n = lowest(r);
    return s && lowest(s) <= n ? -1 : (int)n;
}

/* Is there an interrupt for the guest? */
int pic_pending(void) { return request(&chip[0], request(&chip[1], 0) >= 0 ? 4 : 0) >= 0; }

static void take(struct chip *p, u32 n)
{
    p->irr &= ~(1u << n);
    if (!p->aeoi) p->isr |= 1u << n;
}

/* Its vector; it is in service from now on. Only after pic_pending(). */
u32 pic_accept(void)
{
    int b = request(&chip[1], 0), a = request(&chip[0], b >= 0 ? 4 : 0);

    take(&chip[0], (u32)a);
    if (a != 2 || b < 0) return chip[0].base + (u32)a;
    take(&chip[1], (u32)b);
    return chip[1].base + (u32)b;
}

static void done(u32 c, u32 n)
{
    chip[c].isr &= ~(1u << n);
    if (parked & 1u << (c * 8 + n)) { parked &= ~(1u << (c * 8 + n)); set_masks(); }
}

void pic_write(u32 port, u8 v)
{
    u32 c = port >> 7;
    struct chip *p = &chip[c];

    if (!(port & 1)) {
        if (v & 0x10) {                                         /* start of initialisation */
            p->irr = p->isr = p->imr = p->read_isr = p->smm = p->aeoi = p->poll = 0;
            p->init = 1; p->icw4 = (v & 1) | (v & 2);           /* bit 1: single chip, no third word */
            set_masks();
        } else if (v & 8) {
            if (v & 2) p->read_isr = v & 1;
            if (v & 4) p->poll = 1;
            if (v & 0x40) p->smm = v >> 5 & 1;
        } else if (v & 0x20) {                                  /* end of interrupt: a given one, or the most urgent in service */
            if (v & 0x40) done(c, v & 7);
            else if (p->isr) done(c, lowest(p->isr));
        }
        return;
    }
    switch (p->init) {
    case 1: p->base = v & 0xF8; p->init = p->icw4 & 2 ? (p->icw4 & 1 ? 3 : 0) : 2; break;
    case 2: p->init = p->icw4 & 1 ? 3 : 0; break;
    case 3: p->aeoi = v >> 1 & 1; p->init = 0; break;
    default: p->imr = v; set_masks();
    }
}

u8 pic_read(u32 port)
{
    u32 c = port >> 7;
    struct chip *p = &chip[c];
    int n;

    if (p->poll) {
        p->poll = 0; n = request(p, !c && request(&chip[1], 0) >= 0 ? 4 : 0);
        if (n < 0) return 0;
        take(p, (u32)n); return (u8)(0x80 | n);
    }
    if (port & 1) return p->imr;
    if (p->read_isr) return p->isr;
    outb(cmd[c], 0x0A);                                         /* what is masked has not come through to us yet */
    return p->irr | (inb(cmd[c]) & p->imr) | (!c && request(&chip[1], 0) >= 0 ? 4 : 0);
}
