/*
 * AGENT: the hands of an outside agent inside the machine.
 *
 * Listens on COM1 and does what the host asks: runs commands, reads and
 * writes files, reports honest results. One request at a time.
 *
 * Frame, both ways:   01  kind  seq  op  length(2)  payload  crc(2)
 *   kind 'Q' = request, 'R' = reply (op becomes the status, 0 = done),
 *   'A' = request accepted, sent before a command runs.
 *   crc: CRC-16/CCITT, start 0xFFFF, over everything between 01 and the crc.
 * A damaged request is ignored. A request repeated with the same seq gets the
 * stored reply again and is not carried out twice.
 *
 * AGENT /AUTO ends at once unless QEMU was started with
 *   -fw_cfg name=opt/anachron/agent,string=1
 */
#include <conio.h>
#include <direct.h>
#include <dos.h>
#include <errno.h>
#include <fcntl.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "low.h"

#define MK_FP(s, o) ((void far *)((unsigned long)(s) << 16 | (unsigned)(o)))
#define COM     0x3F8
#define MAXPAY  4096
#define OUTFILE "D:\\TEMP\\AGENT.OUT"

#define F_KEYS   1      /* leave the keyboard as standard input */
#define F_DIRECT 2      /* payload is a program path and arguments; no COMMAND.COM */

static unsigned char rx[MAXPAY + 16], tx[MAXPAY + 16];
static unsigned txlen;
static unsigned crctab[256];
static int quit;

static void mkcrc()
{
    unsigned i, j, c;
    for (i = 0; i < 256; i++) {
        c = i << 8;
        for (j = 0; j < 8; j++) c = c & 0x8000 ? c << 1 ^ 0x1021 : c << 1;
        crctab[i] = c;
    }
}

static unsigned crc(p, n)
unsigned char *p;
unsigned n;
{
    unsigned c = 0xFFFF;
    while (n--) c = c << 8 ^ crctab[(c >> 8 ^ *p++) & 0xFF];
    return c;
}

static void put(c)
int c;
{
    while (!(inp(COM + 5) & 0x20)) ;
    outp(COM, c);
}

/* Next byte, or -1 after about half a second of silence inside a frame. */
static int get(forever)
int forever;
{
    long far *ticks = (long far *)MK_FP(0x40, 0x6C);
    long t = *ticks;
    unsigned n = 0;

    while (!(inp(COM + 5) & 1)) {
        if (!forever && *ticks - t > 9) return -1;
        if (forever && ++n > 20000) {           /* idle: let the host CPU rest */
            union REGS r;
            n = 0;
            int86(0x28, &r, &r);
            halt();                             /* until the next timer tick or key */
        }
    }
    return inp(COM);
}

static void resend()                    /* 16 bytes, the size of the port's buffer, at a time */
{
    unsigned i;
    for (i = 0; i < txlen; i++) if (i & 15) outp(COM, tx[i]); else put(tx[i]);
}

static void send(kind, seq, op, len)
int kind, seq, op;
unsigned len;
{
    unsigned c;

    tx[0] = 1; tx[1] = kind; tx[2] = seq; tx[3] = op; tx[4] = len; tx[5] = len >> 8;
    c = crc(tx + 1, len + 5);
    tx[len + 6] = c; tx[len + 7] = c >> 8;
    txlen = len + 8;
    resend();
}

/* QEMU's configuration channel: was this machine started for an agent? */
static int invited()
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
        if (!strcmp(name, "opt/anachron/agent")) return 1;
    }
    return 0;
}

static int run(p, n)
unsigned char *p;
unsigned n;
{
    static char tail[140];
    char *prog, *cmd = (char *)p + 1, *a;
    int flags = p[0], out, in, s0, s1, s2, code, how;
    unsigned mode;
    union REGS r;
    unsigned char *q = tx + 6;

    p[n] = 0;
    if (flags & F_DIRECT) {
        prog = cmd;
        for (a = cmd; *a && *a != ' '; a++) ;
        strcpy(tail, a);
        *a = 0;
    } else {
        prog = getenv("COMSPEC");
        if (!prog) prog = "C:\\COMMAND.COM";
        if (strlen(cmd) > 112) return -1;
        strcpy(tail, " /E:1024 /C "); strcat(tail, cmd);
    }
    fflush(stdout);
    s0 = dup(0); s1 = dup(1); s2 = dup(2);
    if (_dos_creat(OUTFILE, 0, &out)) out = open("NUL", O_WRONLY | O_BINARY);
    dup2(out, 1); dup2(out, 2); _dos_close(out);
    if (!(flags & F_KEYS)) { in = open("NUL", O_RDONLY | O_BINARY); dup2(in, 0); close(in); }

    code = launch(prog, tail, 0, &how);

    dup2(s0, 0); dup2(s1, 1); dup2(s2, 2);
    close(s0); close(s1); close(s2);
    if (!(flags & F_KEYS)) {            /* a Ctrl-C meant for that program must not hit the next one */
        *(unsigned far *)MK_FP(0x40, 0x1A) = *(unsigned far *)MK_FP(0x40, 0x1C);
        r.x.ax = 0x0C00; intdos(&r, &r);
        *(char far *)MK_FP(0x40, 0x71) = 0;
    }
    r.h.ah = 0x0F;                      /* back to text mode if it was left in graphics */
    int86(0x10, &r, &r);
    mode = r.h.al;
    if (mode != 3 && mode != 2 && mode != 7) { r.x.ax = 3; int86(0x10, &r, &r); }

    *(int *)q = code; q[2] = how; q[3] = mode;
    *(long *)(q + 4) = 0;
    if (!_dos_open(OUTFILE, 0, &out)) { *(long *)(q + 4) = filelength(out); _dos_close(out); }
    n = 8;
    if (how >= 4) { crashtext(&lastcrash, (char *)q + 8); n += strlen((char *)q + 8); }
    return n;
}

static int fail()
{
    union REGS r;
    r.h.ah = 0x59; r.x.bx = 0;
    {
        struct SREGS s;
        segread(&s);
        intdosx(&r, &r, &s);
    }
    return r.h.al ? r.h.al : 1;
}

/* Returns the reply status and sets *len. */
static int serve(op, p, n, len)
int op;
unsigned char *p;
unsigned n, *len;
{
    unsigned char *q = tx + 6;
    unsigned got;
    int h, e;
    long off;
    char *s;

    *len = 0;
    p[n] = 0;
    switch (op) {
    case 'H':
        *len = sprintf((char *)q, "ANACHRON-AGENT 1");
        return 0;
    case 'X':
        e = run(p, n);
        if (e < 0) return 200;                  /* command line too long */
        *len = e;
        return 0;
    case 'R':                                   /* path\0 offset(4) count(2) */
        s = (char *)p + strlen((char *)p) + 1;
        if ((e = _dos_open((char *)p, 0x40, &h)) != 0) return e;
        lseek(h, *(long *)s, 0);
        got = *(unsigned *)(s + 4);
        if (got > MAXPAY) got = MAXPAY;
        e = _dos_read(h, q, got, &got);
        _dos_close(h);
        if (e) return e;
        *len = got;
        return 0;
    case 'W':                                   /* path\0 offset(4) data; offset 0 starts a new file */
        s = (char *)p + strlen((char *)p) + 1;
        off = *(long *)s; s += 4;
        n -= s - (char *)p;
        e = off ? _dos_open((char *)p, 1, &h) : _dos_creat((char *)p, 0, &h);
        if (e) return e;
        lseek(h, off, 0);
        e = n ? _dos_write(h, s, n, &got) : (got = 0);
        _dos_close(h);
        return e ? e : got != n ? 201 : 0;      /* 201 = disk full */
    case 'L':                                   /* pattern; reply: name\0 attr(1) time(2) date(2) size(4) ... */
        {
            struct find_t f;
            e = _dos_findfirst((char *)p, _A_SUBDIR | _A_HIDDEN | _A_SYSTEM, &f);
            if (e && e != 18) return e;
            while (!e) {
                if (*len > MAXPAY - 24) return 202;     /* list too long: use a narrower pattern */
                strcpy((char *)q, f.name); got = strlen(f.name) + 1;
                q[got] = f.attrib;
                *(unsigned *)(q + got + 1) = f.wr_time; *(unsigned *)(q + got + 3) = f.wr_date;
                *(long *)(q + got + 5) = f.size;
                q += got + 9; *len += got + 9;
                e = _dos_findnext(&f);
            }
        }
        return 0;
    case 'D': return remove((char *)p) ? fail() : 0;
    case 'K': return mkdir((char *)p) ? fail() : 0;
    case 'C':                                   /* change drive and directory; reply: where we are */
        if (n) {
            if (p[1] == ':') {
                unsigned d;
                _dos_setdrive((p[0] | 0x20) - 'a' + 1, &d);
                _dos_getdrive(&d);
                if (d != (unsigned)((p[0] | 0x20) - 'a' + 1)) return 15;
            }
            if (p[1] != ':' || p[2]) if (chdir((char *)p)) return 3;
        }
        getcwd((char *)q, 80);
        *len = strlen((char *)q);
        return 0;
    case 'P': case 'B': case 'Q':
        quit = op;
        return 0;
    }
    return 255;
}

int main(argc, argv)
int argc;
char **argv;
{
    int kind, seq, op, i, c, last = -1;
    unsigned len, n;

    if (argc > 1 && !stricmp(argv[1], "/AUTO") && !invited()) return 0;
    mkcrc();
    ctlcoff();
    outp(COM + 1, 0);                           /* no interrupts: this program polls */
    outp(COM + 3, 0x80); outp(COM, 1); outp(COM + 1, 0);        /* 115200 */
    outp(COM + 3, 3); outp(COM + 2, 7); outp(COM + 4, 3);
    inp(COM);                                   /* QEMU resumes delivery after a buffer reset only when it is read */
    puts("Agent link open on COM1.");
    fflush(stdout);

    while (!quit) {
        if (get(1) != 1) continue;
        rx[0] = 0;
        for (i = 0; i < 5; i++) { if ((c = get(0)) < 0) break; rx[i] = c; }
        if (i < 5) continue;
        kind = rx[0]; seq = rx[1]; op = rx[2]; len = rx[3] | rx[4] << 8;
        if (kind != 'Q' || len > MAXPAY) continue;
        for (n = 0; n < len + 2; n++) { if ((c = get(0)) < 0) break; rx[5 + n] = c; }
        if (n < len + 2) continue;
        if (crc(rx, len + 5) != (rx[len + 5] | (unsigned)rx[len + 6] << 8)) continue;
        if (seq == last) { resend(); continue; }
        last = seq;
        if (op == 'X') send('A', seq, 0, 0);
        c = serve(op, rx + 5, len, &n);
        send('R', seq, c, n);
    }
    while (!(inp(COM + 5) & 0x40)) ;            /* let the reply leave first */
    if (quit == 'P') poweroff();
    if (quit == 'B') reboot();
    return 0;
}
