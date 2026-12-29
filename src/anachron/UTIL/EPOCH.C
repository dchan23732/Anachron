/* EPOCH: look at and change which system slot starts next. State layout: see BOOT\EPOCH2.ASM. */
#include <dos.h>
#include <fcntl.h>
#include <sys\types.h>
#include <sys\stat.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char st[512];

static int sector(op, sec)
int op, sec;
{
    union REGS r;
    struct SREGS s;
    int i;

    for (i = 0; i < 3; i++) {
        segread(&s); s.es = s.ds;
        r.x.ax = op << 8 | 1; r.x.bx = (unsigned)st; r.x.cx = sec; r.x.dx = 0x80;
        int86x(0x13, &r, &r, &s);
        if (!r.x.cflag) return 1;
    }
    return 0;
}

static int load()
{
    unsigned i;
    unsigned char n = 0;

    if (!sector(2, 2)) return 0;
    for (i = 0; i < 512; i++) n += st[i];
    return n == 0 && !memcmp(st, "EPOCHST1", 8);
}

static int store()
{
    unsigned i;
    unsigned char n = 0;

    st[511] = 0;
    for (i = 0; i < 512; i++) n += st[i];
    st[511] = (unsigned char)-n;
    return sector(3, 2);
}

/* Replace a file's contents without moving its directory entry or first cluster: the boot code depends on both. */
static int inplace(dir, name, dest, need)
char *dir, *name, *dest;
int need;
{
    static char b[8192];
    char from[80], to[32];
    unsigned attr = 0;
    int in, out, n, bad = 0;

    sprintf(from, "%s%s%s", dir, dir[strlen(dir) - 1] == '\\' || dir[strlen(dir) - 1] == ':' ? "" : "\\", name);
    sprintf(to, "E:\\%s", dest);
    in = open(from, O_RDONLY | O_BINARY);
    if (in < 0) {
        if (need) fprintf(stderr, "EPOCH: cannot read %s\n", from);
        return !need;
    }
    if (_dos_getfileattr(to, &attr) == 0) _dos_setfileattr(to, 0);
    out = open(to, O_RDWR | O_CREAT | O_BINARY, S_IREAD | S_IWRITE);
    if (out < 0) { fprintf(stderr, "EPOCH: cannot write %s\n", to); close(in); return 0; }
    while ((n = read(in, b, sizeof b)) > 0) if (write(out, b, n) != n) { bad = 1; break; }
    if (n < 0) bad = 1;
    if (write(out, b, 0) < 0) {}        /* C ignores this one ... */
    {
        union REGS r;                   /* ... so cut the file here through DOS */
        r.h.ah = 0x40; r.x.bx = out; r.x.cx = 0; r.x.dx = (unsigned)b;
        intdos(&r, &r);
        if (r.x.cflag) bad = 1;
    }
    close(in);
    if (close(out)) bad = 1;
    _dos_setfileattr(to, attr);
    if (bad) fprintf(stderr, "EPOCH: writing %s failed\n", to);
    else printf("%s -> %s\n", from, to);
    return !bad;
}

int main(argc, argv)
int argc;
char **argv;
{
    char *c = argc > 1 ? argv[1] : "STATUS";
    union REGS r;
    char path[80];
    int k;

    if (!load()) { fputs("EPOCH: the boot state cannot be read. Restart to let Epoch repair it.\n", stderr); return 2; }
    if (!stricmp(c, "STATUS")) {
        printf("running %c, good %c, trial %c%s, last trial %s, starts %u\n", 'A' + st[11], 'A' + st[8],
            st[9] == 0xFF ? '-' : 'A' + st[9], st[10] ? " (not confirmed yet)" : "",
            st[12] == 1 ? "confirmed" : st[12] == 2 ? "reverted" : "none", *(unsigned *)(st + 14));
        return 0;
    }
    if (!stricmp(c, "TRY")) {
        st[9] = st[11] ^ 1; st[10] = 0; st[12] = 0;
        if (!store()) return 2;
        printf("Slot %c will be tried once at the next start.\n", 'A' + st[9]);
        return 0;
    }
    if (!stricmp(c, "OK")) {
        if (st[9] != 0xFF) st[12] = 1;
        st[8] = st[11]; st[9] = 0xFF; st[10] = 0;
        if (!store()) return 2;
        printf("Slot %c is now the good one.\n", 'A' + st[8]);
        return 0;
    }
    if (!stricmp(c, "CANCEL")) {
        st[9] = 0xFF; st[10] = 0;
        return store() ? 0 : 2;
    }
    if (!stricmp(c, "INSTALL") && argc > 2) {
        if (!inplace(argv[2], "IO.SYS", "IO.SYS", 1) || !inplace(argv[2], "MSDOS.SYS", "MSDOS.SYS", 1) ||
            !inplace(argv[2], "COMMAND.COM", "COMMAND.COM", 1)) return 1;
        /* The kernel: a new one if there is one, else the running one, never what an earlier trial left there. */
        k = argv[2][strlen(argv[2]) - 1];
        sprintf(path, "%s%sHEART.SYS", argv[2], k == '\\' || k == ':' ? "" : "\\");
        if (!inplace(access(path, 0) ? "C:\\ANACHRON" : argv[2], "HEART.SYS", "ANACHRON\\HEART.SYS", 0)) return 1;
        r.h.ah = 0x0D; intdos(&r, &r);
        return 0;
    }
    fputs("usage: EPOCH STATUS        show the boot state\n"
          "       EPOCH INSTALL dir   put dir\\IO.SYS, MSDOS.SYS, COMMAND.COM (and HEART.SYS) on the other slot (E:)\n"
          "       EPOCH TRY           start the other slot once; it reverts unless confirmed\n"
          "       EPOCH OK            confirm the running slot\n"
          "       EPOCH CANCEL        forget a planned trial\n", stderr);
    return 1;
}
