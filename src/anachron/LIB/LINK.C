/* What both serial links share: the checksum, and QEMU's note on how the machine was started. */
#include <conio.h>
#include <string.h>
#include "low.h"

static unsigned crctab[256];

void mkcrc()
{
    unsigned i, j, c;
    for (i = 0; i < 256; i++) {
        c = i << 8;
        for (j = 0; j < 8; j++) c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1;
        crctab[i] = c;
    }
}

unsigned crc(p, n)
unsigned char *p;
unsigned n;
{
    unsigned c = 0xFFFF;
    while (n--) c = c << 8 ^ crctab[(c >> 8 ^ *p++) & 0xFF];
    return c;
}

/* QEMU's configuration channel: was this machine started for an agent? */
int invited(want)
char *want;
{
    static char sig[4];
    unsigned long n;
    int i;
    char name[57];

    outpw(0x510, 0);
    for (i = 0; i < 4; i++) sig[i] = inp(0x511);
    if (memcmp(sig, "QEMU", 4)) return 0;
    outpw(0x510, 0x19);
    for (n = 0, i = 0; i < 4; i++) n = n << 8 | inp(0x511);
    while (n--) {
        for (i = 0; i < 8; i++) inp(0x511);
        for (i = 0; i < 56; i++) name[i] = inp(0x511);
        name[56] = 0;
        if (!strcmp(name, want)) return 1;
    }
    return 0;
}
