/* Line editing, history and completion. */
#include <dos.h>
#include <io.h>
#include <stdlib.h>
#include <string.h>
#include "ash.h"

#define K(s) (0x100 + (s))
#define HMAX 4096

static char hist[HMAX];                 /* strings, one after another, oldest first */
static int hend;                        /* bytes used */

static int row0, col0;                  /* where the text starts on the screen */
static int shown;                       /* characters on screen, to clear leftovers */
static int width;

static void where(r, c)
int *r, *c;
{
    union REGS x;
    x.h.ah = 3; x.h.bh = 0;
    int86(0x10, &x, &x);
    *r = x.h.dh; *c = x.h.dl;
}

static void gotopos(n)                  /* cursor to character n of the line */
int n;
{
    union REGS x;
    n += col0;
    x.h.ah = 2; x.h.bh = 0;
    x.h.dh = row0 + n / width; x.h.dl = n % width;
    int86(0x10, &x, &x);
}

static int bottom()
{
    unsigned char far *rows = (unsigned char far *)0x00400084L;
    return *rows ? *rows : 24;
}

/* Draw buf from character `from`, clear what was longer before, put the cursor at `pos`. */
static void draw(buf, from, pos)
char *buf;
int from, pos;
{
    int n = strlen(buf), i, last;
    unsigned got;
    static char blank[80];

    gotopos(from);
    if (n > from) _dos_write(1, buf + from, n - from, &got);
    memset(blank, ' ', 80);
    for (i = shown - n; i > 0; i -= 80) _dos_write(1, blank, i > 80 ? 80 : i, &got);
    last = n > shown ? n : shown;
    if (last && (col0 + last) % width == 0) outs(" \b");        /* settle a pending wrap */
    i = row0 + (col0 + last) / width - bottom();
    if (i > 0) row0 -= i;                                       /* the screen scrolled */
    shown = n;
    gotopos(pos);
}

/* ---- history ---- */

void hist_add(s)
char *s;
{
    int n = strlen(s) + 1, k;
    char *p, *l = 0, *f;
    int h;
    unsigned got;

    if (n < 2 || n > HMAX / 2) return;
    for (p = hist; p < hist + hend; p += strlen(p) + 1) l = p;
    if (l && !strcmp(l, s)) return;
    while (hend + n > HMAX) { k = strlen(hist) + 1; memmove(hist, hist + k, hend -= k); }
    memcpy(hist + hend, s, n); hend += n;
    if ((f = getenv("ASHHIST")) != 0 && *f) {
        if (_dos_open(f, 1, &h) && _dos_creat(f, 0, &h)) return;
        lseek(h, 0L, 2);
        _dos_write(h, s, n - 1, &got); _dos_write(h, "\r\n", 2, &got);
        _dos_close(h);
    }
}

void hist_load()
{
    char *f = getenv("ASHHIST"), *s, *d;
    int h;
    unsigned got;
    long len;

    if (!f || !*f || _dos_open(f, 0, &h)) return;
    len = filelength(h);
    if (len > HMAX - 1) lseek(h, len - (HMAX - 1), 0);
    if (_dos_read(h, hist, HMAX - 1, &got)) got = 0;
    _dos_close(h);
    hist[got] = 0;
    s = hist;
    if (len > HMAX - 1) { while (*s && *s != '\n') s++; }       /* drop a cut-off first line */
    for (d = hist; *s; s++) {
        if (*s == '\r') continue;
        if (*s == '\n') { if (d > hist && d[-1]) *d++ = 0; }
        else *d++ = *s;
    }
    if (d > hist && d[-1]) *d++ = 0;
    hend = d - hist;
}

void hist_show()
{
    char *p;
    int i = 1;
    for (p = hist; p < hist + hend; p += strlen(p) + 1) outf("%4d  %s\r\n", i++, p);
}

/* The entry before (dir<0) or after `from` that starts with the first n characters of key. */
static char *hist_find(from, dir, key, n)
char *from, *key;
int dir, n;
{
    char *p, *best = 0;
    for (p = hist; p < hist + hend; p += strlen(p) + 1) {
        if (strncmp(p, key, n)) continue;
        if (dir < 0 && p < from) best = p;
        if (dir > 0 && p > from) return p;
    }
    return best;
}

/* ---- completion ---- */

static char common[80];
static int matches, listing, lower, column;

static void offer(name)
char *name;
{
    int i;
    char b[80];

    strcpy(b, name);
    if (lower) strlwr(b);
    if (listing) {
        outf("%-16s", b);
        column++;                               /* five columns of 16 fill a line */
        return;
    }
    if (!matches++) strcpy(common, b);
    else {
        for (i = 0; common[i] && common[i] == b[i]; i++) ;
        common[i] = 0;
    }
}

static void offerfiles(dir, dirlen, pre, progs)
char *dir, *pre;
int dirlen, progs;
{
    struct find_t f;
    char pat[140], n[20], *e;
    int k = strlen(pre);

    if (dirlen + k > 120) return;
    memcpy(pat, dir, dirlen);
    strcpy(pat + dirlen, pre);
    strcat(pat, strchr(pre, '.') ? "*" : "*.*");
    if (_dos_findfirst(pat, _A_SUBDIR, &f)) return;
    do {
        if (f.name[0] == '.' || strnicmp(f.name, pre, k)) continue;
        strcpy(n, f.name);
        if (progs) {
            e = strchr(n, '.');
            if (!e || (strcmp(e, ".COM") && strcmp(e, ".EXE") && strcmp(e, ".BAT") && strcmp(e, ".ASH"))) continue;
            *e = 0;
        } else if (f.attrib & _A_SUBDIR) strcat(n, "\\");
        offer(n);
    } while (!_dos_findnext(&f));
}

static void gather(word, first)
char *word;
int first;
{
    char *base = word, *p, *q, d[80];
    int i, k;

    for (p = word; *p; p++) if (*p == '\\' || *p == ':' || *p == '/') base = p + 1;
    if (!first || base != word) { offerfiles(word, (int)(base - word), base, 0); return; }
    k = strlen(word);
    for (i = 0; (p = builtin_name(i)) != 0; i++) if (!strnicmp(p, word, k)) { strcpy(d, p); strupr(d); offer(d); }
    offerfiles("", 0, word, 1);
    for (p = getenv("PATH"); p && *p; p = *q ? q + 1 : q) {
        for (q = p; *q && *q != ';'; q++) ;
        k = (int)(q - p);
        if (!k || k > 76) continue;
        memcpy(d, p, k);
        if (d[k - 1] != '\\') d[k++] = '\\';
        offerfiles(d, k, word, 1);
    }
}

/* Complete the word before the cursor. Returns the new cursor position. */
static int complete(buf, pos, again, prompt)
char *buf, *prompt;
int pos, again;
{
    char word[140], *base;
    int s, i, k, n, first = 1;

    for (s = pos; s > 0 && !strchr(" \t<>|&=", buf[s - 1]); s--) ;
    for (i = 0; i < s; i++) if (buf[i] != ' ' && buf[i] != '\t') first = 0;
    for (i = s - 1; i >= 0 && buf[i] == ' '; i--) ;
    if (i >= 0 && (buf[i] == '|' || buf[i] == '&')) first = 1;
    if (pos - s > 120) return pos;
    memcpy(word, buf + s, pos - s); word[pos - s] = 0;
    base = word;
    for (i = 0; word[i]; i++) if (word[i] == '\\' || word[i] == ':' || word[i] == '/') base = word + i + 1;
    lower = 1;
    for (i = 0; word[i]; i++) if (word[i] >= 'A' && word[i] <= 'Z') lower = 0;
    if (!strchr(base, '*')) {
        listing = matches = 0;
        gather(word, first);
    } else matches = 0;
    if (!matches) { outs("\007"); return pos; }
    k = strlen(base); n = strlen(common);
    if (matches == 1 && common[n - 1] != '\\') strcpy(common + n++, " ");
    if (n > k || matches == 1) {
        if ((int)strlen(buf) + n - k >= LMAX - 1) return pos;
        i = pos - k;
        memmove(buf + i + n, buf + pos, strlen(buf + pos) + 1);
        memcpy(buf + i, common, n);
        pos = i + n;
        draw(buf, i, pos);
    } else if (again) {
        gotopos(strlen(buf)); outs("\r\n");
        listing = 1; column = 0;
        gather(word, first);
        if (column % 5) outs("\r\n");
        outs(prompt);
        where(&row0, &col0);
        shown = 0;
        draw(buf, 0, pos);
    } else outs("\007");
    return pos;
}

/* ---- editing ---- */

static int isword(c)
int c;
{
    return c != ' ' && c != '\t' && c != '\\' && c != 0;
}

int readline(prompt, buf)
char *prompt, *buf;
{
    int pos = 0, n, c, k, lasttab = 0, plen = -1;
    char *h = hist + hend, *p;
    static char kept[LMAX];             /* what was typed before browsing history */
    unsigned got;
    char ch;

    buf[0] = 0;
    if (!isatty(0)) {                   /* input from a file: plain lines */
        for (n = 0; ; ) {
            if (_dos_read(0, &ch, 1, &got) || !got || ch == 26) { buf[n] = 0; return n > 0; }
            if (ch == '\n') { buf[n] = 0; return 1; }
            if (ch != '\r' && n < LMAX - 1) buf[n++] = ch;
        }
    }
    width = *(unsigned far *)0x0040004AL;
    if (width < 40) width = 80;
    outs(prompt);
    where(&row0, &col0);
    shown = 0;
    for (;;) {
        c = getkey();
        n = strlen(buf);
        if (c != K(72) && c != K(80)) { plen = -1; if (c != 9) h = hist + hend; }
        switch (c) {
        case 13:
            gotopos(n); outs("\r\n");
            return 1;
        case 3:
            gotopos(n); outs("^C\r\n");
            buf[0] = 0;
            return 1;
        case 27: buf[0] = 0; pos = 0; draw(buf, 0, 0); break;
        case 8:
            if (pos) { memmove(buf + pos - 1, buf + pos, n - pos + 1); pos--; draw(buf, pos, pos); }
            break;
        case 9: pos = complete(buf, pos, lasttab, prompt); lasttab = 2; break;
        case 127:                                               /* Ctrl-Backspace: word back */
        case 23:
            k = pos;
            while (pos && !isword(buf[pos - 1])) pos--;
            while (pos && isword(buf[pos - 1])) pos--;
            memmove(buf + pos, buf + k, n - k + 1); draw(buf, pos, pos);
            break;
        case 1: case K(71): pos = 0; gotopos(0); break;
        case 5: case K(79): pos = n; gotopos(n); break;
        case K(75): if (pos) gotopos(--pos); break;
        case K(77): if (pos < n) gotopos(++pos); break;
        case K(115):
            while (pos && !isword(buf[pos - 1])) pos--;
            while (pos && isword(buf[pos - 1])) pos--;
            gotopos(pos); break;
        case K(116):
            while (pos < n && isword(buf[pos])) pos++;
            while (pos < n && !isword(buf[pos])) pos++;
            gotopos(pos); break;
        case K(83): if (pos < n) { memmove(buf + pos, buf + pos + 1, n - pos); draw(buf, pos, pos); } break;
        case 11: case K(117): buf[pos] = 0; draw(buf, pos, pos); break;
        case K(61):                                             /* F3: rest of the last command */
            if ((p = hist_find(hist + hend, -1, "", 0)) != 0 && (int)strlen(p) > n) {
                strcpy(buf + n, p + n); pos = strlen(buf); draw(buf, n, pos);
            }
            break;
        case K(72): case K(80):                                 /* history, limited to what was typed */
            if (plen < 0) { plen = n; strcpy(kept, buf); }
            p = hist_find(h, c == K(72) ? -1 : 1, kept, plen);
            if (p) { h = p; strcpy(buf, p); }
            else if (c == K(80)) { h = hist + hend; strcpy(buf, kept); }
            else break;
            pos = strlen(buf); draw(buf, 0, pos);
            break;
        default:
            if (c < 32 || c > 255 || n >= LMAX - 1) break;
            memmove(buf + pos + 1, buf + pos, n - pos + 1);
            buf[pos++] = c;
            draw(buf, pos - 1, pos);
        }
        lasttab = lasttab == 2 ? 1 : 0;
    }
}
