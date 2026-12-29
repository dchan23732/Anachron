/*
 * ASH: Anachron's shell. Friendly at the keyboard, honest in scripts.
 * HELP lists what it can do. COMMAND.COM still runs .BAT files and the
 * classic internal commands, so everything old keeps working.
 */
#include <direct.h>
#include <dos.h>
#include <fcntl.h>
#include <io.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ash.h"
#include "low.h"

#define F_BREAK 1
#define F_CONT  2
#define F_RETURN 3
#define F_ABORT 4
#define MAXLINES 600
#define MAXARGS 40

extern char **environ;

static int last;                        /* exit code of the last command */
static int flow;                        /* set when a block must be left */
static int strict;                      /* STRICT ON: stop a script at the first failure */
static int depth;                       /* scripts inside scripts */
static int condition;                   /* deciding an IF or WHILE */
static char **args;                     /* arguments of the running script */
static int nargs;
static char noargs[] = "ash";
static char *noargv[] = { noargs };

static char *builtins[] = { "call", "cd", "chdir", "cls", "echo", "exit", "help", "history", "let", "path",
    "pause", "prompt", "rem", "set", "shift", "strict", "which", 0 };
static char *internals[] = { "break", "chcp", "copy", "ctty", "date", "del", "dir", "erase", "for", "if", "md",
    "mkdir", "rd", "rmdir", "ren", "rename", "time", "type", "ver", "verify", "vol", 0 };

static void chain(char *line);
static int script(char *path, char *tail);

char *builtin_name(i)
int i;
{
    int n = sizeof builtins / sizeof *builtins - 1;
    return i < n ? builtins[i] : internals[i - n];
}

/* ---- small things ---- */

static void put(h, s)
int h;
char *s;
{
    unsigned n;
    if (*s) _dos_write(h, s, strlen(s), &n);
}
void outs(s) char *s; { put(1, s); }

void outf(char *fmt, ...)
{
    static char b[LMAX + 80];
    va_list v;
    va_start(v, fmt); vsprintf(b, fmt, v); va_end(v);
    put(1, b);
}
void errf(char *fmt, ...)
{
    static char b[LMAX + 80];
    va_list v;
    va_start(v, fmt); vsprintf(b, fmt, v); va_end(v);
    put(2, b);
}

int getkey()
{
    union REGS r;
    r.h.ah = 7; intdos(&r, &r);
    if (r.h.al) return r.h.al;
    r.h.ah = 7; intdos(&r, &r);
    return 0x100 + r.h.al;
}

static int breakkey()                   /* Ctrl-C waiting in the keyboard? */
{
    union REGS r;
    {
        unsigned head = *(unsigned far *)0x0040001AL, tail = *(unsigned far *)0x0040001CL;
        if (head == tail || (*(unsigned far *)(0x00400000L + head) & 0xFF) != 3) return 0;
    }
    r.h.ah = 0; int86(0x16, &r, &r);
    return 1;
}

static int dup1(h)
int h;
{
    union REGS r;
    r.h.ah = 0x45; r.x.bx = h; intdos(&r, &r);
    return r.x.cflag ? -1 : r.x.ax;
}
static void dupto(h, to)
int h, to;
{
    union REGS r;
    r.h.ah = 0x46; r.x.bx = h; r.x.cx = to; intdos(&r, &r);
}

static char *skip(s) char *s; { while (*s == ' ' || *s == '\t') s++; return s; }
static void trim(s)
char *s;
{
    char *e = s + strlen(s);
    while (e > s && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r')) *--e = 0;
}

/* First word of s, lower case, into w. Returns the rest. */
static char *word(s, w, max)
char *s, *w;
int max;
{
    s = skip(s);
    while (*s && *s != ' ' && *s != '\t') { if (max > 1) { *w++ = *s; max--; } s++; }
    *w = 0;
    return skip(s);
}
static int isword(s, name, rest)        /* does the line start with this word? */
char *s, *name, **rest;
{
    int n = strlen(name);
    s = skip(s);
    if (strnicmp(s, name, n) || (s[n] && s[n] != ' ' && s[n] != '\t')) return 0;
    *rest = skip(s + n);
    return 1;
}

#define OURS 0xA5A5                     /* marks strings that setvar made, two bytes before the text */

static void setvar(name, value)         /* empty value removes it */
char *name, *value;
{
    char *p = malloc(strlen(name) + strlen(value) + 4), **e, *old = 0;
    int n = strlen(name) + 1;
    if (!p) { errf("ash: out of memory\r\n"); last = 1; return; }
    *(unsigned *)p = OURS; p += 2;
    strcpy(p, name); strupr(p); strcat(p, "=");
    for (e = environ; *e; e++) if (!strncmp(*e, p, n)) { old = *e; break; }
    strcat(p, value);
    if (putenv(p)) { errf("ash: out of memory\r\n"); last = 1; free(p - 2); return; }
    if (old && *(unsigned *)(old - 2) == OURS) free(old - 2);  /* the C library never frees the one it replaced */
}
static char *getvar(name)
char *name;
{
    static char u[80], num[8];
    char *p;
    if (!strcmp(name, "?")) { sprintf(num, "%d", last); return num; }
    strncpy(u, name, 79); strupr(u);
    p = getenv(u);
    return p ? p : "";
}

/* ---- expansion: %name%  %1..%9  %*  %?%  %% ---- */

static int expand(in, out)
char *in, *out;
{
    char *e = out + LMAX - 1, *p, *v, name[80];
    int i;

    while (*in) {
        if (*in != '%') { if (out >= e) goto full; *out++ = *in++; continue; }
        in++;
        v = 0; p = 0;
        if (*in == '%') { v = "%"; in++; }
        else if (*in >= '0' && *in <= '9') { i = *in++ - '0'; v = i < nargs ? args[i] : ""; }
        else if (*in == '*') {
            in++;
            for (i = 1; i < nargs; i++) {
                if (out + strlen(args[i]) + 1 >= e) goto full;
                if (i > 1) *out++ = ' ';
                strcpy(out, args[i]); out += strlen(out);
            }
            continue;
        } else if ((p = strchr(in, '%')) != 0 && p > in && p - in < 79 && !memchr(in, ' ', p - in)) {
            memcpy(name, in, p - in); name[p - in] = 0; in = p + 1;
            v = getvar(name);
        } else v = "%";
        if (out + strlen(v) >= e) goto full;
        strcpy(out, v); out += strlen(v);
    }
    *out = 0;
    return 1;
full:
    errf("ash: line too long after expansion (%d characters at most)\r\n", LMAX - 1);
    last = 1;
    return 0;
}

/* ---- finding and starting programs ---- */

static int exists(p)
char *p;
{
    struct find_t f;
    return !_dos_findfirst(p, _A_HIDDEN | _A_SYSTEM, &f);
}

static int tryname(p)                   /* add an extension if needed; our .ASH scripts win over legacy .BAT */
char *p;
{
    static char *ext[] = { ".COM", ".EXE", ".ASH", ".BAT" };
    char *b = p, *q, *e = p + strlen(p);
    int i;
    for (q = p; *q; q++) if (*q == '\\' || *q == ':') b = q + 1;
    if (strpbrk(b, "*?") || !*b) return 0;
    if (strchr(b, '.')) return exists(p);
    for (i = 0; i < 4; i++) { strcpy(e, ext[i]); if (exists(p)) return 1; }
    *e = 0;
    return 0;
}

static int findprog(name, out)
char *name, *out;
{
    char *p, *q;
    int k;

    if (strlen(name) > 76) return 0;
    strcpy(out, name); strupr(out);
    if (tryname(out)) return 1;
    if (strpbrk(name, "\\:")) return 0;
    for (p = getenv("PATH"); p && *p; p = *q ? q + 1 : q) {
        for (q = p; *q && *q != ';'; q++) ;
        k = (int)(q - p);
        if (!k || k + strlen(name) > 120) continue;
        memcpy(out, p, k); out[k] = 0;
        if (out[k - 1] != '\\') strcat(out, "\\");
        strcat(out, name); strupr(out);
        if (tryname(out)) return 1;
    }
    return 0;
}

static unsigned makeenv()               /* a DOS environment block from our variables */
{
    static char raw[3072 + 16];
    unsigned a = ((unsigned)raw + 15) & 0xFFF0;
    char *p = (char *)a, **e;
    struct SREGS s;

    for (e = environ; *e; e++) {
        char *v = strchr(*e, '=');
        if (!v || !v[1]) continue;
        if (p + strlen(*e) + 4 > raw + sizeof raw) { errf("ash: too many variables; %s not passed on\r\n", *e); continue; }
        strcpy(p, *e); p += strlen(p) + 1;
    }
    if (p == (char *)a) *p++ = 0;
    *p++ = 0; *p++ = 1; *p++ = 0; *p = 0;
    segread(&s);
    return s.ds + (a >> 4);
}

static void start(prog, tail)
char *prog, *tail;
{
    static char b[512];
    int how, c;
    union REGS r;

    if (strlen(tail) > 126) {
        errf("ash: arguments too long for a DOS program (%d characters, 126 at most)\r\n", strlen(tail));
        last = 125;
        return;
    }
    c = launch(prog, tail, makeenv(), &how);
    if (c < 0) {
        errf("ash: cannot start %s: %s\r\n", prog, c == -8 ? "not enough memory" : c == -2 ? "file not found" : c == -11 ? "damaged program file" : "DOS error");
        last = 126;
        return;
    }
    last = c;
    if (how >= 4) {
        r.h.ah = 0x0F; int86(0x10, &r, &r);
        if (r.h.al > 3 && r.h.al != 7) { r.x.ax = 3; int86(0x10, &r, &r); }
        errf("\r\n*** Program ended by Anachron. %s*** Saved in C:\\CRASH.LOG\r\n", crashtext(&lastcrash, b));
    }
    if (how == 1) outs("^C\r\n");
    if ((how == 1 || how == 5) && depth) flow = F_ABORT;       /* stopped on purpose: end the script too */
}

static void classic(line)               /* hand a line to COMMAND.COM */
char *line;
{
    static char t[LMAX + 8];
    char *c = getenv("COMSPEC");
    strcpy(t, " /C "); strcat(t, line);
    start(c ? c : "C:\\COMMAND.COM", t);
}

/* ---- LET: whole-number arithmetic ---- */

static char *xp;
static int xbad;
static long xsum();

static long xatom()
{
    long v = 0;
    char n[40];
    int i = 0;

    xp = skip(xp);
    if (*xp == '(') { xp++; v = xsum(); xp = skip(xp); if (*xp == ')') xp++; else xbad = 1; return v; }
    if (*xp == '-') { xp++; return -xatom(); }
    if (*xp >= '0' && *xp <= '9') { while (*xp >= '0' && *xp <= '9') v = v * 10 + *xp++ - '0'; return v; }
    while ((*xp | 32) >= 'a' && (*xp | 32) <= 'z' || *xp == '_' || i && *xp >= '0' && *xp <= '9') { if (i < 39) n[i++] = *xp; xp++; }
    n[i] = 0;
    if (!i) { xbad = 1; return 0; }
    return atol(getvar(n));
}
static long xmul()
{
    long v = xatom(), w;
    char c;
    for (;;) {
        xp = skip(xp); c = *xp;
        if (c != '*' && c != '/' && c != '\\') return v;
        xp++; w = xatom();
        if (c == '*') v *= w;
        else if (!w) { xbad = 2; return 0; }
        else v = c == '/' ? v / w : v % w;
    }
}
static long xsum()
{
    long v = xmul();
    char c;
    for (;;) {
        xp = skip(xp); c = *xp;
        if (c != '+' && c != '-') return v;
        xp++;
        v = c == '+' ? v + xmul() : v - xmul();
    }
}

/* ---- built-in commands ---- */

static void help()
{
    outs("ASH, the Anachron shell\r\n\r\n"
         "Keys     Tab completes (twice lists)   Up/Down history, starting with what you typed\r\n"
         "         Esc clears   Ctrl-Left/Right by word   Ctrl-K cuts to the end   F3 repeats\r\n"
         "Lines    a && b   a || b   a & b   a | b   < in   > out   >> add   2> errors   2>&1\r\n"
         "         %name%  %1..%9  %*  %?% = last exit code   up to 1023 characters\r\n");
    outs("Commands call cd cls echo exit help history let path pause prompt rem set shift strict which\r\n"
         "         and everything COMMAND.COM knows\r\n"
         "Scripts  *.ASH:  if / else if / else / end   while / end   for x in a b *.TXT / end\r\n"
         "         break  continue  return n   strict on (stop at the first failure)\r\n"
         "         tests: exist f   a == b   a != b   a lss|leq|gtr|geq|equ|neq b   not ...   any command\r\n"
         "         let n = (n + 1) * 2 \\ 5     (/ divides, \\ gives the remainder)\r\n");
}

static int builtin(w, a, line)          /* 1 = handled */
char *w, *a, *line;
{
    static char b[LMAX];
    char *p, **e;
    int i;
    unsigned d;

    for (i = 0; builtins[i] && stricmp(w, builtins[i]); i++) ;
    if (!builtins[i]) return 0;
    if (!stricmp(w, "rem")) return 1;
    if (!stricmp(w, "echo")) {
        if (stricmp(a, "off") && stricmp(a, "on")) { outs(a); outs("\r\n"); }
        last = 0;
        return 1;
    }
    if (!stricmp(w, "exit")) {
        if (*a) last = atoi(a);
        exit(last);
    }
    last = 0;
    if (!stricmp(w, "cd") || !stricmp(w, "chdir")) {
        i = !strnicmp(a, "/d", 2);
        if (i) a = skip(a + 2);
        trim(a);
        if (!*a || (a[1] == ':' && !a[2])) {
            if (*a) { if (!_getdcwd((*a | 32) - 'a' + 1, b, 80)) { errf("Invalid drive\r\n"); last = 1; return 1; } }
            else getcwd(b, 80);
            outs(b); outs("\r\n");
            return 1;
        }
        d = strlen(a);
        if (d > 1 && a[d - 1] == '\\' && a[d - 2] != ':') a[d - 1] = 0;
        if (chdir(a)) { errf("Invalid directory - %s\r\n", a); last = 1; }
        else if (i && a[1] == ':') _dos_setdrive((a[0] | 32) - 'a' + 1, &d);
    } else if (!stricmp(w, "cls")) {
        union REGS r;
        r.x.ax = 0x0600; r.h.bh = 7; r.x.cx = 0; r.x.dx = 0x184F; int86(0x10, &r, &r);
        r.h.ah = 2; r.h.bh = 0; r.x.dx = 0; int86(0x10, &r, &r);
    } else if (!stricmp(w, "set")) {
        if (!*a) { for (e = environ; *e; e++) { p = strchr(*e, '='); if (p && p[1]) { outs(*e); outs("\r\n"); } } return 1; }
        p = strchr(a, '=');
        if (!p) { outs(getvar(a)); outs("\r\n"); last = !*getvar(a); return 1; }
        *p++ = 0; trim(a);
        if (!*a) { errf("usage: set name=value\r\n"); last = 1; return 1; }
        setvar(a, p);
    } else if (!stricmp(w, "path")) {
        if (*a) { if (*a == '=') a = skip(a + 1); setvar("PATH", strcmp(a, ";") ? a : ""); }
        else { outs("PATH="); outs(getvar("PATH")); outs("\r\n"); }
    } else if (!stricmp(w, "prompt")) setvar("PROMPT", a);
    else if (!stricmp(w, "history")) hist_show();
    else if (!stricmp(w, "help")) help();
    else if (!stricmp(w, "strict")) strict = !stricmp(a, "on");
    else if (!stricmp(w, "pause")) { outs(*a ? a : "Press any key to continue . . ."); if (getkey() == 3) flow = F_ABORT; outs("\r\n"); }
    else if (!stricmp(w, "shift")) { if (nargs > 1) { args[1] = args[0]; args++; nargs--; } else last = 1; }
    else if (!stricmp(w, "call")) chain(a);
    else if (!stricmp(w, "which")) {
        trim(a);
        for (i = 0; (p = builtin_name(i)) != 0; i++) if (!stricmp(p, a)) { outf("%s is built in\r\n", a); return 1; }
        if (findprog(a, b)) { outs(b); outs("\r\n"); }
        else { errf("%s: not found\r\n", a); last = 1; }
    } else if (!stricmp(w, "let")) {
        p = strchr(a, '=');
        if (p) {
            *p = 0; trim(a); xp = p + 1; xbad = 0;
            {
                long v = xsum();
                xp = skip(xp);
                if (xbad || *xp || !*a) p = 0; else { ltoa(v, b, 10); setvar(a, b); }
            }
        }
        if (!p) { errf("ash: %s\r\n", xbad == 2 ? "division by zero" : "usage: let name = arithmetic"); last = 1; }
    }
    return 1;
}

/* ---- one command, no operators left ---- */

static void simple(line)
char *line;
{
    static char w[LMAX], path[140], t[LMAX + 80];
    char *a, *p;
    int i, n;
    unsigned d;

    line = skip(line);
    if (*line == '@') line = skip(line + 1);
    trim(line);
    if (!*line) return;
    for (n = 0; line[n] && line[n] != ' ' && line[n] != '\t'; n++) w[n] = line[n];
    w[n] = 0;
    a = line + n;
    if (w[1] == ':' && !w[2]) {                                 /* d: */
        _dos_setdrive((w[0] | 32) - 'a' + 1, &d); _dos_getdrive(&d);
        last = d != (unsigned)((w[0] | 32) - 'a' + 1);
        if (last) errf("Invalid drive specification\r\n");
        return;
    }
    /* cd\x  cd..  echo.  dir/w  copy/b: names that run into their arguments */
    for (i = 0; (p = builtin_name(i)) != 0; i++) {
        n = strlen(p);
        if (!strnicmp(w, p, n) && w[n] && strchr("\\./,;=+[]:", w[n]) && !(w[n] == '.' && findprog(w, path))) {
            w[n] = 0; a = line + n;
            if (!stricmp(p, "echo")) a++;
            break;
        }
    }
    if (!stricmp(w, "echo") && (*a == ' ' || *a == '\t')) a++;
    if (builtin(w, stricmp(w, "echo") ? skip(a) : a, line)) return;
    for (i = 0; internals[i]; i++) if (!stricmp(w, internals[i])) { classic(line); return; }
    for (n = 1; w[n]; n++) if (w[n] == '/') { w[n] = 0; a = line + n; break; }      /* prog/switch */
    if (!findprog(w, path)) {
        errf("%s: command not found\r\n", w);
        last = 127;
        return;
    }
    p = strrchr(path, '.');
    if (!strcmp(p, ".ASH")) last = script(path, a);
    else if (!strcmp(p, ".BAT")) { strcpy(t, path); strcat(t, a); classic(t); }
    else start(path, a);
}

/* ---- redirection and pipes ---- */

static char *filename(s, f)             /* cut the file name after > or <; returns what follows */
char *s, *f;
{
    int n = 0;
    s = skip(s);
    while (*s && !strchr(" \t<>|", *s)) { if (n < 79) f[n++] = *s; s++; }
    f[n] = 0;
    return s;
}

static void redirected(line)
char *line;
{
    static char rest[LMAX];
    char f[80], *s = line, *o = rest;
    int save[3], h, fd, add, q = 0, ok = 1, i;

    save[0] = save[1] = save[2] = -1;
    while (*s && ok) {
        if (*s == '"') q = !q;
        if (q || (*s != '<' && *s != '>' && !(*s == '2' && s[1] == '>' && (s == line || s[-1] == ' ')))) { *o++ = *s++; continue; }
        fd = *s == '<' ? 0 : 1;
        if (*s == '2') { fd = 2; s++; }
        s++;
        if (fd == 2 && *s == '&' && s[1] == '1') { s += 2; if (save[2] < 0) save[2] = dup1(2); dupto(1, 2); continue; }
        add = fd && *s == '>';
        if (add) s++;
        s = filename(s, f);
        if (!*f) { errf("ash: file name missing after redirection\r\n"); last = 1; ok = 0; break; }
        if (!fd) i = _dos_open(f, 0, &h);
        else if (add && !_dos_open(f, 1, &h)) { lseek(h, 0L, 2); i = 0; }
        else i = _dos_creat(f, 0, &h);
        if (i) { errf("ash: cannot open %s\r\n", f); last = 1; ok = 0; break; }
        if (save[fd] < 0) save[fd] = dup1(fd);
        dupto(h, fd); _dos_close(h);
    }
    *o = 0;
    if (ok) {
        char *copy = malloc(strlen(rest) + 1);          /* scripts call back into here */
        if (copy) { strcpy(copy, rest); simple(copy); free(copy); }
        else { errf("ash: out of memory\r\n"); last = 1; }
    }
    for (i = 0; i < 3; i++) if (save[i] >= 0) { dupto(save[i], i); _dos_close(save[i]); }
}

static char *operator(s, two)           /* next | or, with `two`, next && || or & */
char *s;
int two;
{
    int q = 0;
    for (; *s; s++) {
        if (*s == '"') q = !q;
        if (q) continue;
        if (two && ((*s == '&' && s[1] == '&') || (*s == '|' && s[1] == '|'))) return s;
        if (two && *s == '&' && s[1] == ' ') return s;
        if (!two && *s == '|') return s;
    }
    return 0;
}

static void pipeline(line)
char *line;
{
    static int serial;
    char name[2][80], *p, *dir = getenv("TEMP"), *cmd;
    int in = -1, out, si = -1, so, k = 0, i;

    if (!operator(line, 0)) { redirected(line); return; }
    for (i = 0; i < 2; i++) sprintf(name[i], "%s\\ASH%d.TMP", dir && strlen(dir) < 60 ? dir : "C:", serial++ % 1000);
    si = dup1(0);
    for (cmd = line; cmd; cmd = p, k ^= 1) {
        p = operator(cmd, 0);
        if (p) *p++ = 0;
        so = -1;
        if (p) {
            if (_dos_creat(name[k], 0, &out)) { errf("ash: cannot create %s\r\n", name[k]); last = 1; break; }
            so = dup1(1); dupto(out, 1); _dos_close(out);
        }
        redirected(cmd);
        if (so >= 0) { dupto(so, 1); _dos_close(so); }
        dupto(si, 0);
        if (p) {
            if (_dos_open(name[k], 0, &in)) { errf("ash: pipe lost\r\n"); last = 1; break; }
            dupto(in, 0); _dos_close(in);
        }
        if (flow == F_ABORT) break;
    }
    dupto(si, 0); _dos_close(si);
    remove(name[0]); remove(name[1]);
}

static void chain(line)                 /* a && b || c & d */
char *line;
{
    char *raw, *buf, *s, *p;
    int go = 1, op, len = strlen(line);

    raw = malloc(len + 1); buf = malloc(LMAX);
    if (!raw || !buf) { errf("ash: out of memory\r\n"); last = 1; free(raw); free(buf); return; }
    strcpy(raw, line);
    for (s = raw; s; s = p) {
        p = operator(s, 1);
        op = 0;
        if (p) { op = p[1] == *p ? *p : ';'; *p = 0; p += op == ';' ? 1 : 2; }
        if (go && expand(s, buf)) pipeline(buf);
        if (flow) break;
        go = op == ';' || (op == '&' && last == 0) || (op == '|' && last != 0);
        /* a skipped part leaves the exit code, so a && b || c works as expected */
    }
    free(raw); free(buf);
}

/* ---- scripts ---- */

static char *strip(s)                   /* remove surrounding quotes */
char *s;
{
    int n;
    s = skip(s); trim(s); n = strlen(s);
    if (n > 1 && *s == '"' && s[n - 1] == '"') { s[n - 1] = 0; s++; }
    return s;
}

static int test(text)
char *text;
{
    static char *ops[] = { " == ", " != ", " equ ", " neq ", " lss ", " leq ", " gtr ", " geq ", 0 };
    char *b, *r, *p, *x, *y, low[LMAX];
    int i, v = 0, savestrict;
    long c;

    if (isword(text, "not", &r)) return !test(r);
    if (isword(text, "exist", &r)) {
        struct find_t f;
        if (!expand(r, low)) return 0;
        trim(low);
        if (strchr(low, ' ')) { errf("ash: 'if exist' takes one name; put commands on the next line\r\n"); flow = F_ABORT; last = 1; return 0; }
        return !_dos_findfirst(low, _A_SUBDIR | _A_HIDDEN | _A_SYSTEM, &f);
    }
    b = malloc(LMAX);
    if (!b) { flow = F_ABORT; return 0; }
    if (!expand(text, b)) { free(b); flow = F_ABORT; return 0; }
    strcpy(low, b); strlwr(low);
    for (i = 0; ops[i]; i++) if ((p = strstr(low, ops[i])) != 0) break;
    if (ops[i]) {
        x = b; y = b + (p - low) + strlen(ops[i]);
        b[p - low] = 0;
        x = strip(x); y = strip(y);
        c = atol(x) - atol(y);
        v = i == 0 ? !strcmp(x, y) : i == 1 ? strcmp(x, y) != 0 : i == 2 ? c == 0 : i == 3 ? c != 0 :
            i == 4 ? c < 0 : i == 5 ? c <= 0 : i == 6 ? c > 0 : c >= 0;
        free(b);
        return v;
    }
    free(b);
    savestrict = condition; condition = 1;
    chain(text);
    condition = savestrict;
    return last == 0;
}

static int opens(s)
char *s;
{
    char *r;
    return isword(s, "if", &r) || isword(s, "while", &r) || isword(s, "for", &r);
}

/* Line number of the ELSE or END that belongs to the block opened before `i`. */
static int closing(l, i, n, elses)
char **l;
int i, n, elses;
{
    int d = 0;
    char *r;
    for (; i < n; i++) {
        if (opens(l[i])) d++;
        else if (isword(l[i], "end", &r)) { if (!d--) return i; }
        else if (!d && elses && isword(l[i], "else", &r)) return i;
    }
    errf("ash: a block has no END\r\n");
    flow = F_ABORT; last = 1;
    return n;
}

static void block(l, i, n, name)
char **l, *name;
int i, n;
{
    char *r, *s, *e, var[40], *items, *w;
    int j, k, taken, c;

    for (; i < n && !flow; i++) {
        s = skip(l[i]);
        if (!*s || *s == '#' || *s == ':') continue;
        if (breakkey()) { outs("^C\r\n"); flow = F_ABORT; last = 130; return; }
        if (isword(s, "if", &r)) {
            taken = 0; k = i; c = test(r);
            while (!flow) {
                j = closing(l, k + 1, n, 1);
                if (flow) return;
                if (c && !taken) { taken = 1; block(l, k + 1, j, name); }
                if (isword(l[j], "end", &r)) break;
                isword(l[j], "else", &r);
                c = !taken && (!isword(r, "if", &e) || test(e));
                k = j;
            }
            if (flow) return;
            i = j;
        } else if (isword(s, "while", &r)) {
            j = closing(l, i + 1, n, 0);
            while (!flow && test(r)) {
                if (breakkey()) { outs("^C\r\n"); flow = F_ABORT; last = 130; return; }
                block(l, i + 1, j, name);
                if (flow == F_CONT) flow = 0;
            }
            if (flow == F_BREAK) flow = 0;
            if (flow) return;
            i = j;
        } else if (isword(s, "for", &r)) {
            j = closing(l, i + 1, n, 0);
            if (flow) return;
            r = word(r, var, 40);
            if (!isword(r, "in", &r)) { errf("%s line %d: usage: for name in items\r\n", name, i + 1); flow = F_ABORT; last = 1; return; }
            items = malloc(LMAX); w = malloc(140);
            if (!items || !w || !expand(r, items)) { free(items); free(w); flow = F_ABORT; last = 1; return; }
            for (e = items; *(e = skip(e)) && !flow; ) {
                struct find_t f;
                char *b = w, *q;
                int wild, more;
                for (k = 0; *e && *e != ' ' && *e != '\t'; e++) if (k < 120) w[k++] = *e;
                w[k] = 0;
                wild = strpbrk(w, "*?") != 0;
                for (q = w; *q; q++) if (*q == '\\' || *q == ':') b = q + 1;
                more = wild ? !_dos_findfirst(w, 0, &f) : 1;
                while (more && !flow) {
                    if (wild) strcpy(b, f.name);
                    setvar(var, w);
                    block(l, i + 1, j, name);
                    if (flow == F_CONT) flow = 0;
                    more = wild && !_dos_findnext(&f);
                }
            }
            free(items); free(w);
            if (flow == F_BREAK) flow = 0;
            if (flow) return;
            i = j;
        } else if (isword(s, "break", &r) && !*r) flow = F_BREAK;
        else if (isword(s, "continue", &r)) flow = F_CONT;
        else if (isword(s, "return", &r)) {
            static char v[LMAX];
            if (*r && expand(r, v)) last = atoi(v);
            flow = F_RETURN;
        } else if (isword(s, "else", &r) || isword(s, "end", &r)) {
            errf("%s line %d: %s without a block\r\n", name, i + 1, s); flow = F_ABORT; last = 1;
        } else {
            chain(s);
            if (strict && last && !flow && !condition) {
                errf("%s line %d: stopped, exit code %d: %s\r\n", name, i + 1, last, s);
                flow = F_ABORT;
            }
        }
    }
}

static int script(path, tail)
char *path, *tail;
{
    char *text, **l, *av[MAXARGS], *t, *p, *name, **oldargs = args;
    int h, n = 0, na = 1, oldn = nargs, oldstrict = strict, i;
    unsigned got;
    long len;

    if (depth >= 5) { errf("ash: scripts nested too deeply\r\n"); return 1; }
    if (_dos_open(path, 0, &h)) { errf("ash: cannot read %s\r\n", path); return 1; }
    len = filelength(h);
    text = len < 30000L ? malloc((unsigned)len + 1) : 0;
    l = (char **)malloc(MAXLINES * sizeof *l);
    t = malloc(strlen(tail) + 1); name = malloc(strlen(path) + 1);
    if (!text || !l || !t || !name) {
        errf("ash: %s is too big\r\n", path); _dos_close(h); free(text); free((char *)l); free(t); free(name);
        return 1;
    }
    _dos_read(h, text, (unsigned)len, &got);
    _dos_close(h);
    text[got] = 0;
    strcpy(name, path);
    if ((p = strchr(text, 26)) != 0) *p = 0;
    for (p = text; *p && n < MAXLINES; ) {
        l[n++] = p;
        while (*p && *p != '\n') p++;
        if (*p) *p++ = 0;
        trim(l[n - 1]);
    }
    if (*p) { errf("ash: %s has more than %d lines\r\n", name, MAXLINES); last = 1; goto out; }
    strcpy(t, tail);
    av[0] = name;
    for (p = skip(t); *p && na < MAXARGS; p = skip(p)) {
        int q = 0;
        av[na++] = p;
        while (*p && (q || (*p != ' ' && *p != '\t'))) { if (*p == '"') q = !q; p++; }
        if (*p) *p++ = 0;
    }
    args = av; nargs = na; strict = 0; depth++; last = 0;
    block(l, 0, n, name);
    depth--; strict = oldstrict; args = oldargs; nargs = oldn;
    if (flow == F_BREAK || flow == F_CONT || flow == F_RETURN || (flow == F_ABORT && !depth)) flow = 0;
out:
    i = last;
    free(text); free((char *)l); free(t); free(name);
    return i;
}

/* ---- prompt and main loop ---- */

static void showprompt(out)
char *out;
{
    char *p = getenv("PROMPT");
    struct dosdate_t d;
    struct dostime_t t;

    if (!p || !*p) p = "$P$G";
    for (; *p; p++) {
        if (*p != '$') { *out++ = *p; continue; }
        if (!*++p) break;
        *out = 0;
        switch (*p | 32) {
        case 'p': if (!getcwd(out, 80)) strcpy(out, "?:"); break;
        case 'g': strcpy(out, ">"); break;
        case 'l': strcpy(out, "<"); break;
        case 'b': strcpy(out, "|"); break;
        case 'q': strcpy(out, "="); break;
        case 'e': strcpy(out, "\033"); break;
        case 'n': getcwd(out, 80); out[1] = 0; break;
        case 'v': strcpy(out, "Anachron"); break;
        case 'd': _dos_getdate(&d); sprintf(out, "%04d-%02d-%02d", d.year, d.month, d.day); break;
        case 't': _dos_gettime(&t); sprintf(out, "%02d:%02d:%02d", t.hour, t.minute, t.second); break;
        case '?': sprintf(out, "%d", last); break;              /* '?' | 32 is still '?' */
        default:
            if (*p == '_') strcpy(out, "\r\n");
            else if (*p == '$') strcpy(out, "$");
        }
        out += strlen(out);
    }
    *out = 0;
}

int main()
{
    static char line[LMAX], prompt[300];
    char far *tail = (char far *)((unsigned long)_psp << 16 | 0x80);
    char *a;
    int i, n = *tail;

    args = noargv; nargs = 1;
    ctlcoff();
    for (i = 0; i < n; i++) line[i] = tail[i + 1];              /* as typed: C would drop the quotes */
    line[i] = 0;
    a = skip(line);
    if (*a) {                           /* ash /c command     ash script args */
        if (!strnicmp(a, "/c", 2)) a += 2;
        chain(a);
        return last;
    }
    hist_load();
    while (flow = 0, showprompt(prompt), readline(prompt, line)) {
        if (!*skip(line)) continue;
        if (isatty(0)) hist_add(line);
        chain(line);
    }
    return last;
}
