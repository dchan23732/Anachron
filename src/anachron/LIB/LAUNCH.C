/* launch(): run a program, get its true exit code, record crashes. */

#include <dos.h>
#include <stdio.h>
#include <string.h>
#include "low.h"

#pragma pack(1)
struct execblock { unsigned env; char far *tail; char far *fcb1; char far *fcb2; };
#pragma pack()

struct crash lastcrash;

static char crashlog[] = "C:\\CRASH.LOG";

char *crashtext(p, b)
struct crash *p;
char *b;
{
    int i;
    char *s = b;

    s += sprintf(s, "%s at %04X:%04X\r\n",
        p->type == 0 ? "Divide error" : p->type == 6 ? "Invalid opcode" : "Stopped by the host", p->cs, p->ip);
    s += sprintf(s, "AX=%04X BX=%04X CX=%04X DX=%04X SI=%04X DI=%04X BP=%04X SP=%04X\r\n",
        p->ax, p->bx, p->cx, p->dx, p->si, p->di, p->bp, p->sp);
    s += sprintf(s, "CS=%04X DS=%04X ES=%04X SS=%04X FL=%04X\r\nCode:", p->cs, p->ds, p->es, p->ss, p->fl);
    for (i = 0; i < 8; i++) s += sprintf(s, " %02X", p->code[i]);
    s += sprintf(s, "\r\nStack:");
    for (i = 0; i < 8; i++) s += sprintf(s, " %04X", p->stk[i]);
    strcpy(s, "\r\n");
    return b;
}

static void logcrash(prog, tail)
char *prog, *tail;
{
    static char b[512];
    struct dosdate_t d;
    struct dostime_t t;
    int h;
    unsigned n;

    if (_dos_open(crashlog, 1, &h) != 0 && _dos_creat(crashlog, 0, &h) != 0) return;
    {
        union REGS r;
        r.x.ax = 0x4202; r.x.bx = h; r.x.cx = r.x.dx = 0;
        intdos(&r, &r);
    }
    _dos_getdate(&d); _dos_gettime(&t);
    sprintf(b, "---- %04u-%02u-%02u %02u:%02u:%02u  %.80s %.120s\r\n",
        d.year, d.month, d.day, t.hour, t.minute, t.second, prog, tail);
    _dos_write(h, b, strlen(b), &n);
    crashtext(&lastcrash, b);
    _dos_write(h, b, strlen(b), &n);
    _dos_close(h);
}

/* Returns the exit code, or minus the DOS error if the program never started.
   *how: 0 normal, 1 Ctrl-C, 2 critical error, 3 stayed resident, 4 crashed, 5 stopped by the host */
int launch(prog, tail, envseg, how)
char *prog, *tail;
unsigned envseg;
int *how;
{
    static char t[130];
    static char f1[16], f2[16];
    struct execblock x;
    union REGS r;
    int e, n;

    n = strlen(tail);
    if (n > 126) return -1;
    t[0] = (char)n;
    memcpy(t + 1, tail, n);
    t[n + 1] = '\r';
    /* The two file names that old programs expect ready-made in their header. */
    memset(f1, 0, 16); memset(f2, 0, 16);
    {
        struct SREGS s;
        segread(&s); s.es = s.ds;
        r.x.ax = 0x2901; r.x.si = (unsigned)(t + 1); r.x.di = (unsigned)f1;
        intdosx(&r, &r, &s);
        n = r.x.si;
        segread(&s); s.es = s.ds;
        r.x.ax = 0x2901; r.x.si = n; r.x.di = (unsigned)f2;
        intdosx(&r, &r, &s);
    }
    x.env = envseg; x.tail = t; x.fcb1 = f1; x.fcb2 = f2;
    lastcrash.valid = 0;
    *how = 0;
    e = gexec((char far *)prog, (void far *)&x);
    if (e) return -e;
    r.h.ah = 0x4D;
    intdos(&r, &r);
    *how = r.h.ah;
    if (getcrash(&lastcrash)) {
        *how = lastcrash.type == 2 ? 5 : 4;
        logcrash(prog, tail);
        r.h.al = lastcrash.type == 2 ? EXIT_KILL : EXIT_CRASH;
    } else if (*how == 1) return EXIT_CTRLC;
    return r.h.al;
}
