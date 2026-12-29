/* HEART: ask the 32-bit kernel how it is. See src/heart/service.c for the calls. */
#include <dos.h>
#include <stdio.h>
#include <string.h>

static char *name[] = { "faults handled", "INT", "hardware interrupts", "  of them had to wait", "CLI", "STI", "PUSHF", "POPF", "IRET", "HLT", "unknown instructions", "ports" };

static int ask(fn, r, buf)
int fn;
union REGS *r;
char *buf;
{
    struct SREGS s;
    segread(&s); s.es = s.ds;
    r->x.ax = 0x4845; r->h.bl = (char)fn; r->x.di = (unsigned)buf;
    int86x(0x15, r, r, &s);
    return !r->x.cflag;
}

int main(argc, argv)
int argc;
char **argv;
{
    union REGS r;
    static long count[32];
    static char b[513];
    unsigned i, n;

    r.x.cx = 0;
    if (!ask(0, &r, b) || r.x.ax != 0x4845) { puts("Heart is not running: DOS has the machine to itself."); return 1; }
    if (argc < 2) {
        printf("Heart is running (M2, step %u): DOS is its guest, with %u KB above 1 MB.\n", r.x.bx & 0xFF, r.x.cx);
        return 0;
    }
    if (!stricmp(argv[1], "COUNT")) {
        r.x.cx = sizeof count; ask(1, &r, (char *)count);
        n = r.x.cx / 4;
        for (i = 0; i < n && i < sizeof name / sizeof *name; i++) printf("%-24s %10lu\n", name[i], count[i]);
        return 0;
    }
    if (!stricmp(argv[1], "LOG")) {
        r.x.si = r.x.dx = 0;
        for (;;) {
            r.x.cx = 512;
            if (!ask(2, &r, b) || !r.x.cx) break;
            b[r.x.cx] = 0; fputs(b, stdout);
        }
        return 0;
    }
    fputs("usage: HEART          is the 32-bit kernel running?\n       HEART COUNT    what it has done for DOS so far\n       HEART LOG      its messages\n", stderr);
    return 2;
}
