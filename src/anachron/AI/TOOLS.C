/* What the agent can do to the machine. Results go to the relay as plain text. */
#include <direct.h>
#include <dos.h>
#include <fcntl.h>
#include <io.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ai.h"
#include "low.h"

#define OUTFILE "D:\\TEMP\\AI.OUT"
#define SCRIPT  "D:\\TEMP\\AI.ASH"
#define SHELL   "C:\\ANACHRON\\ASH.EXE"
#define HEAD    4096L                   /* of long output: this much of the start */
#define TAIL    8192L                   /* and of the end */

static char path[140];
static char sum[80];                    /* one line for the screen */

/* ---- the result, sent in pieces ---- */
static char out[1024];
static int outn, outfirst, curcall;

static void flush(last)
int last;
{
    tx[6] = curcall; tx[7] = outfirst | (last ? 2 : 0);
    memcpy(tx + 8, out, outn);
    ask('O', outn + 2);
    outn = outfirst = 0;
}

static void addn(s, n)
char *s;
unsigned n;
{
    while (n--) { if (outn == sizeof(out)) flush(0); out[outn++] = *s++; }
}

static void add(char *f, ...)
{
    static char b[400];
    va_list a;
    va_start(a, f); vsprintf(b, f, a); va_end(a);
    addn(b, strlen(b));
}

static char *dosmsg(e)
int e;
{
    static char b[30];
    switch (e) {
    case 2: return "file not found";
    case 3: return "path not found";
    case 4: return "too many open files";
    case 5: return "access denied (a directory, or read-only)";
    case 8: return "not enough memory";
    case 15: return "invalid drive";
    case 18: return "no such file";
    }
    sprintf(b, "DOS error %d", e);
    return b;
}

static void failed(what, e)
char *what;
int e;
{
    add("ERROR: %s: %s", what, dosmsg(e));
    sprintf(sum, "failed: %s", dosmsg(e));
}

/* ---- arguments ---- */
static int text(name, buf, max)         /* a short one; 0 = missing or too long */
char *name, *buf;
int max;
{
    int n = arg(curcall, name, 0L, 0);
    if (n < 0) { buf[0] = 0; return 0; }
    if (n >= max) { buf[0] = 0; add("ERROR: %s is too long.", name); strcpy(sum, "failed"); return 0; }
    memcpy(buf, rx + 5, n); buf[n] = 0;
    return 1;
}

static long number(name, def)
char *name;
long def;
{
    int n = arg(curcall, name, 0L, 0);
    if (n <= 0) return def;
    rx[5 + n] = 0;
    return atol((char *)rx + (rx[5] == '"' ? 6 : 5));
}

static int argfile(name, h, crlf)       /* a whole argument into an open file; 0 or DOS error, 201 disk full */
char *name;
int h, crlf;
{
    long off = 0;
    int n, e;
    unsigned got;

    do {
        n = arg(curcall, name, off, crlf);
        if (n < 0) return 31;
        if (n) {
            if ((e = _dos_write(h, rx + 5, n, &got)) != 0) return e;
            if (got != (unsigned)n) return 201;
        }
        off += n;
    } while (n == MAXPAY);
    return 0;
}

static void busy(sec)                   /* the relay stops us when this time is over */
unsigned sec;
{
    tx[6] = curcall; *(unsigned *)(tx + 7) = sec;
    ask('B', 3);
}

/* ---- run ---- */
static void part(h, from, n)            /* a piece of an open file into the result */
int h;
long from, n;
{
    static char b[512];
    unsigned got;

    lseek(h, from, 0);
    while (n > 0) {
        if (_dos_read(h, b, n > 512 ? 512 : (unsigned)n, &got) || !got) return;
        addn(b, got);
        n -= got;
    }
}

static int start(prog, tail, how)       /* with output into OUTFILE and an empty keyboard */
char *prog, *tail;
int *how;
{
    int o, in, s0, s1, s2, code;
    union REGS r;

    s0 = dup(0); s1 = dup(1); s2 = dup(2);
    if (_dos_creat(OUTFILE, 0, &o)) o = open("NUL", O_WRONLY | O_BINARY);
    dup2(o, 1); dup2(o, 2); _dos_close(o);
    in = open("NUL", O_RDONLY | O_BINARY); dup2(in, 0); close(in);
    scr_save();
    code = launch(prog, tail, 0, how);
    scr_restore();
    dup2(s0, 0); dup2(s1, 1); dup2(s2, 2);
    close(s0); close(s1); close(s2);
    *(unsigned far *)MK_FP(0x40, 0x1A) = *(unsigned far *)MK_FP(0x40, 0x1C);   /* forget keys meant for that program */
    r.x.ax = 0x0C00; intdos(&r, &r);
    *(char far *)MK_FP(0x40, 0x71) = 0;
    return code;
}

static void output()
{
    int h;
    long n;

    if (_dos_open(OUTFILE, 0, &h)) return;
    n = filelength(h);
    if (n > HEAD + TAIL + 1000) {
        part(h, 0L, HEAD);
        add("\n[... %ld bytes left out; all of it is in %s until the next command ...]\n", n - HEAD - TAIL, OUTFILE);
        part(h, n - TAIL, TAIL);
    } else if (n) part(h, 0L, n);
    else add("(no output)");
    _dos_close(h);
}

static void run()
{
    static char *hows[] = { "", ", ended by Ctrl-C", ", critical error", ", stayed resident", ", CRASHED", ", STOPPED" };
    int h, e, code, how;
    unsigned sec;
    char b[600];

    if ((e = _dos_creat(SCRIPT, 0, &h)) != 0) { failed(SCRIPT, e); return; }
    e = argfile("command", h, 1);
    _dos_close(h);
    if (e) { failed(SCRIPT, e); return; }
    sec = (unsigned)number("timeout", 60L);
    if (!sec || sec > 3600) sec = 3600;
    busy(sec);
    code = start(SHELL, " " SCRIPT, &how);
    if (code < 0) { failed("cannot start the shell", -code); return; }
    if (how > 5) how = 0;
    getcwd(b, 80);
    add("exit code %d%s, directory now %s\n", code, hows[how], b);
    if (how >= 4) { crashtext(&lastcrash, b); addn(b, strlen(b)); }
    output();
    sprintf(sum, "exit code %d%s", code, hows[how]);
}

/* ---- files ---- */
static char buf[4096];

static void readfile()
{
    int h, e;
    unsigned got, i, from;
    long line = 1, first, count, sent = 0;
    int more = 0;

    if (!text("path", path, 130)) return;
    first = number("line", 1L); count = number("lines", 200L);
    if (first < 1) first = 1;
    if (count < 1 || count > 400) count = 400;
    if ((e = _dos_open(path, 0x40, &h)) != 0) { failed(path, e); return; }
    add("%s, %ld bytes, from line %ld:\n", path, filelength(h), first);
    while (!more && !_dos_read(h, buf, sizeof(buf), &got) && got) {
        if (line == 1 && !sent && memchr(buf, 0, got)) {
            add("[This is a binary file. DEBUG can show it.]"); strcpy(sum, "binary file"); _dos_close(h);
            return;
        }
        for (i = from = 0; i < got; i++) {
            if (buf[i] != '\n') continue;
            if (line >= first) { addn(buf + from, i + 1 - from); sent += i + 1 - from; }
            from = i + 1;
            line++;
            if (line >= first + count || sent > 16000L) { more = 1; break; }
        }
        if (!more && line >= first && got > from) { addn(buf + from, got - from); sent += got - from; }
    }
    _dos_close(h);
    if (more) add("[more follows, from line %ld]", line);
    else if (!sent) add("[nothing there: the file has %ld lines]", line - 1);
    sprintf(sum, "%ld bytes", sent);
}

static void writefile()
{
    int h, e;

    if (!text("path", path, 130)) return;
    if ((e = _dos_creat(path, 0, &h)) != 0) { failed(path, e); return; }
    e = argfile("content", h, 1);
    add(e ? "ERROR: " : "Written: ");
    if (e) failed(path, e);
    else { add("%s, %ld bytes", path, filelength(h)); sprintf(sum, "%ld bytes", filelength(h)); }
    _dos_close(h);
}

/* Replace one passage. The file is searched and copied through 32 KB of borrowed memory. */
static void editfile()
{
    unsigned seg = 0, have, got, i, n, oldn, k;
    int h, t = -1, e, crlf, found = 0;
    long base, at, size, left, off;
    char far *w, far *o;
    char tmp[140], *p;

    if (!text("path", path, 130)) return;
    if ((e = _dos_open(path, 0, &h)) != 0) { failed(path, e); return; }
    size = filelength(h);
    if (_dos_read(h, buf, sizeof(buf), &got)) got = 0;
    for (crlf = 1, i = 0; i < got; i++) if (buf[i] == '\n') { crlf = i && buf[i - 1] == '\r'; break; }
    if (_dos_allocmem(0xC00, &seg)) { seg = 0; failed(path, 8); goto done; }    /* 48 KB */
    w = MK_FP(seg, 0); o = MK_FP(seg + 0x800, 0);
    for (off = 0; ; off += n) {
        if ((int)(n = arg(curcall, "old_text", off, crlf)) < 0) { failed("old_text", 31); goto done; }
        if (off + n > 16000L) { add("ERROR: old_text is too long; 16000 characters at most."); strcpy(sum, "failed"); goto done; }
        for (i = 0; i < n; i++) o[(unsigned)off + i] = rx[5 + i];
        if (n < MAXPAY) break;
    }
    oldn = (unsigned)off + n;
    if (!oldn) { add("ERROR: old_text is empty."); strcpy(sum, "failed"); goto done; }
    lseek(h, 0L, 0);
    for (base = 0, have = 0; ; ) {
        if (_dos_read(h, w + have, 32000 - have, &got)) got = 0;
        have += got;
        for (i = 0; i + oldn <= have; i++) {
            if (w[i] != *o) continue;
            for (k = 1; k < oldn && w[i + k] == o[k]; k++) ;
            if (k == oldn) { if (!found++) at = base + i; }
        }
        if (!got || have < oldn) break;
        n = have - (oldn - 1);                  /* keep what could be the start of a match */
        for (i = 0; i < oldn - 1; i++) w[i] = w[n + i];
        base += n; have = oldn - 1;
    }
    if (found != 1) {
        if (!found) add("ERROR: old_text was not found in %s. Nothing was changed. Read the file again and copy the passage exactly, with its tabs and blanks.", path);
        else add("ERROR: old_text occurs %d times in %s. Nothing was changed. Include more of the lines around it.", found, path);
        sprintf(sum, "failed: found %d times", found);
        goto done;
    }
    strcpy(tmp, path);
    for (p = tmp + strlen(tmp); p > tmp && p[-1] != '\\' && p[-1] != ':' && p[-1] != '/'; p--) ;
    strcpy(p, "AI$EDIT.TMP");
    if ((e = _dos_creat(tmp, 0, &t)) != 0) { t = -1; failed(tmp, e); goto done; }
    lseek(h, 0L, 0);
    for (left = at; left > 0; left -= got) {
        n = left > 32000L ? 32000 : (unsigned)left;
        if (_dos_read(h, w, n, &got) || got != n || _dos_write(t, w, n, &got) || got != n) { e = 201; break; }
    }
    if (!e) e = argfile("new_text", t, crlf);
    if (!e) {
        lseek(h, at + oldn, 0);
        while (!(e = _dos_read(h, w, 32000, &n)) && n) if (_dos_write(t, w, n, &got) || got != n) { e = 201; break; }
    }
    left = filelength(t);
    _dos_close(t); t = -1;
    _dos_close(h); h = -1;
    if (e) { remove(tmp); failed(path, e); add(" The file was not changed."); goto done; }
    if (remove(path)) { remove(tmp); add("ERROR: %s cannot be replaced (read-only?). It was not changed.", path); strcpy(sum, "failed"); goto done; }
    if (rename(tmp, path)) { add("ERROR: the new version could not be renamed; it is in %s.", tmp); strcpy(sum, "failed"); goto done; }
    add("Changed: %s, %ld bytes before, %ld now", path, size, left);
    strcpy(sum, "changed");
done:
    if (t >= 0) { _dos_close(t); remove(tmp); }
    if (h >= 0) _dos_close(h);
    if (seg) _dos_freemem(seg);
}

/* ---- search ---- */
static char want[80];
static int wantn, hits;
static long files;

static int up(c)
int c;
{
    return c >= 'a' && c <= 'z' ? c - 32 : c;
}

static void searchfile(name)
char *name;
{
    static char ln[162];
    int h, n = 0, i, k, c, bin = 0, w0 = want[0], hit = 0;
    unsigned got, j;
    long line = 1;

    if (_dos_open(name, 0x40, &h)) return;
    files++;
    while (!bin && hits < 100 && !_dos_read(h, buf, sizeof(buf), &got) && got) {
        for (j = 0; j < got; j++) {
            c = buf[j];
            if (c == '\n') {
                ln[n] = 0;
                if (!hit) for (i = 0; i + wantn <= n; i++) {
                    if (up(ln[i]) != w0) continue;
                    for (k = 1; k < wantn && up(ln[i + k]) == want[k]; k++) ;
                    if (k == wantn) { hit = 1; break; }
                }
                if (hit) { add("%s:%ld: %s\n", name, line, ln); if (++hits >= 100) break; }
                n = hit = 0; line++;
            } else if (!c) { bin = 1; break; }
            else if (c != '\r') {
                if (n == 160) {                 /* long line: test this piece, go on with its end */
                    ln[n] = 0;
                    for (i = 0; !hit && i + wantn <= n; i++) {
                        for (k = 0; k < wantn && up(ln[i + k]) == want[k]; k++) ;
                        if (k == wantn) hit = 1;
                    }
                    if (hit) continue;
                    memmove(ln, ln + n - (wantn - 1), wantn - 1); n = wantn - 1;
                }
                ln[n++] = c;
            }
        }
    }
    if (n && !bin && hits < 100) {              /* last line without a line end */
        ln[n] = 0;
        for (i = 0; !hit && i + wantn <= n; i++) {
            for (k = 0; k < wantn && up(ln[i + k]) == want[k]; k++) ;
            if (k == wantn) hit = 1;
        }
        if (hit) { add("%s:%ld: %s\n", name, line, ln); hits++; }
    }
    _dos_close(h);
}

static void walk(dir, pat)              /* dir ends in \ or : ; it is extended in place */
char *dir, *pat;
{
    struct find_t f;
    int n = strlen(dir), e;

    if (n > 100) return;
    strcpy(dir + n, pat);
    for (e = _dos_findfirst(dir, _A_HIDDEN | _A_SYSTEM, &f); !e && hits < 100; e = _dos_findnext(&f)) { strcpy(dir + n, f.name); searchfile(dir); }
    strcpy(dir + n, "*.*");
    for (e = _dos_findfirst(dir, _A_SUBDIR | _A_HIDDEN, &f); !e && hits < 100; e = _dos_findnext(&f)) {
        if (!(f.attrib & _A_SUBDIR) || f.name[0] == '.') continue;
        strcpy(dir + n, f.name); strcat(dir, "\\");
        walk(dir, pat);
    }
    dir[n] = 0;
}

static int isdir(p)
char *p;
{
    unsigned a;
    int n = strlen(p);
    if (!n || p[n - 1] == '\\' || p[n - 1] == ':') return 1;
    return !_dos_getfileattr(p, &a) && (a & _A_SUBDIR);
}

static void search()
{
    char pat[20], *p;

    if (!text("text", want, 80) || !text("path", path, 100)) return;
    wantn = strlen(want);
    if (!wantn) { add("ERROR: nothing to search for."); strcpy(sum, "failed"); return; }
    strupr(want);
    if (isdir(path)) {
        if (path[0] && path[strlen(path) - 1] != '\\' && path[strlen(path) - 1] != ':') strcat(path, "\\");
        strcpy(pat, "*.*");
    } else {
        for (p = path + strlen(path); p > path && p[-1] != '\\' && p[-1] != ':' && p[-1] != '/'; p--) ;
        if (strlen(p) > 12) { add("ERROR: %s is not a DOS file name or pattern.", p); strcpy(sum, "failed"); return; }
        strcpy(pat, p); *p = 0;
    }
    busy(300);
    hits = 0; files = 0;
    walk(path, pat);
    if (hits >= 100) add("[stopped after 100 matches; search for something more particular]");
    else add("%d matches in %ld files", hits, files);
    sprintf(sum, "%d matches in %ld files", hits, files);
}

static void list()
{
    struct find_t f;
    int e, n = 0;

    if (!text("path", path, 120)) return;
    if (isdir(path)) {
        if (path[0] && path[strlen(path) - 1] != '\\' && path[strlen(path) - 1] != ':') strcat(path, "\\");
        strcat(path, "*.*");
    }
    if ((e = _dos_findfirst(path, _A_SUBDIR | _A_HIDDEN | _A_SYSTEM, &f)) != 0) { failed(path, e); return; }
    for (; !e && n < 400; e = _dos_findnext(&f)) {
        if (!strcmp(f.name, ".") || !strcmp(f.name, "..")) continue;
        if (f.attrib & _A_SUBDIR) add("%-13s <DIR>\n", f.name);
        else add("%-13s %8ld  %04d-%02d-%02d %02d:%02d\n", f.name, f.size, (f.wr_date >> 9) + 1980, f.wr_date >> 5 & 15, f.wr_date & 31, f.wr_time >> 11, f.wr_time >> 5 & 63);
        n++;
    }
    add("%d entries%s", n, e ? "" : " shown; there are more");
    sprintf(sum, "%d entries", n);
}

/* ---- the system itself ---- */
static void epoch(cmd)
char *cmd;
{
    int how;
    char t[160];
    sprintf(t, " %s", cmd);
    start("C:\\ANACHRON\\EPOCH.EXE", t, &how);
    output();
}

static int epochcode(cmd)
char *cmd;
{
    int how;
    char t[160];
    sprintf(t, " %s", cmd);
    return start("C:\\ANACHRON\\EPOCH.EXE", t, &how);
}

static void trysystem()
{
    char t[160];

    if (!text("directory", path, 100)) return;
    busy(60);
    sprintf(t, "INSTALL %s", path);
    if (epochcode(t)) { add("ERROR: not installed, nothing was changed: "); output(); strcpy(sum, "failed"); return; }
    if (epochcode("TRY")) { add("ERROR: "); output(); strcpy(sum, "failed"); return; }
    scr_line("  restarting on the new system", C_NOTE);
    busy(60);                           /* if it does not come back, the relay presses reset */
    reboot();
}

/* The machine was restarted while a call was open: say how things stand. */
void restarted(call, name)
int call;
char *name;
{
    curcall = call; outn = 0; outfirst = 1;
    if (!strcmp(name, "try_system")) {
        add("The machine has restarted. If the new system is the running one, test it and then run \"epoch ok\" to keep it. If the old one is running, the new one did not come up.\n");
        epoch("STATUS");
    } else add("The machine was restarted during this call. Files written before are still there; the current directory is C:\\ again.");
    flush(1);
}

static void usemodel()
{
    char name[32], q[100];

    if (!text("reason", q, 80)) strcpy(q, "no reason given");
    scr_line(q, C_NOTE);
    if (!text("name", name, 32)) return;
    sprintf(q, "The agent wants to go on with %s. Switch?", name);
    if (!consent(q)) { add("The user does not want to switch models. Go on as you are."); strcpy(sum, "refused"); return; }
    if (choose(name)) { add("Done. You are now %s.", name); strcpy(sum, "switched"); }
    else { add("ERROR: the switch failed. Go on if you can, or tell the user."); strcpy(sum, "failed"); }
}

void dotool(call, name)
int call;
char *name;
{
    char b[100];

    curcall = call; outn = 0; outfirst = 1; sum[0] = 0;
    if (!strcmp(name, "run")) run();
    else if (!strcmp(name, "read_file")) readfile();
    else if (!strcmp(name, "write_file")) writefile();
    else if (!strcmp(name, "edit_file")) editfile();
    else if (!strcmp(name, "search")) search();
    else if (!strcmp(name, "list_files")) list();
    else if (!strcmp(name, "try_system")) trysystem();
    else if (!strcmp(name, "use_model")) usemodel();
    else { add("ERROR: this call could not be understood. Check the tool name and its arguments."); strcpy(sum, "not a valid call"); }
    flush(1);
    sprintf(b, "  %s", sum);
    scr_line(b, strncmp(sum, "failed", 6) ? C_NOTE : C_ERR);
}

int shell()
{
    int how, code;
    union REGS r;

    scr_save();
    r.x.ax = 3; int86(0x10, &r, &r);
    puts("EXIT returns to the agent.");
    fflush(stdout);
    code = launch(SHELL, "", 0, &how);
    scr_restore();
    return code;
}
