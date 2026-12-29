/* The screen: a bar on top, text that scrolls between, an input line at the bottom.
   Lines that scroll away go into the unused part of video memory, so looking back costs no RAM. */
#include <bios.h>
#include <dos.h>
#include <string.h>
#include "ai.h"
#include "low.h"

#define TOP   1
#define BOT   22
#define RULE  23
#define INP   24
#define KEEP  170                       /* lines kept, from offset 4096 of video memory */
#define CELL(r, c) ((unsigned far *)MK_FP(0xB800, ((r) * 80 + (c)) * 2))
#define OLD(n) ((unsigned far *)MK_FP(0xB800, 4096 + ((n) % KEEP) * 160))

static int row, col;                    /* where the next character goes */
static int space;                       /* last blank in this row, for wrapping */
static unsigned long kept;              /* lines ever scrolled away */
static int back;                        /* lines looked back */
static int bold, code, stars, ticks_, linestart = 1;

static void copy(d, s, n)
unsigned far *d, far *s;
int n;
{
    while (n--) *d++ = *s++;
}

static void fill(r, c, n, cell)
int r, c, n;
unsigned cell;
{
    unsigned far *p = CELL(r, c);
    while (n-- > 0) *p++ = cell;
}

static void cursor(r, c)
int r, c;
{
    union REGS x;
    x.h.ah = 2; x.h.bh = 0; x.h.dh = r; x.h.dl = c;
    int86(0x10, &x, &x);
}

static void puts_at(r, c, s, color)
int r, c, color;
char *s;
{
    unsigned far *p = CELL(r, c);
    while (*s && c++ < 80) *p++ = color << 8 | (unsigned char)*s++;
}

void scr_init()
{
    union REGS x;
    int r;

    x.x.ax = 3; int86(0x10, &x, &x);
    x.x.ax = 0x1003; x.h.bl = 0; int86(0x10, &x, &x);          /* bright backgrounds instead of blinking */
    for (r = TOP; r <= BOT; r++) fill(r, 0, 80, 0x0720);
    fill(RULE, 0, 80, 0x03C4);
    fill(INP, 0, 80, 0x0720);
    row = BOT; col = 0;
}

void scr_bar(left, right)
char *left, *right;
{
    fill(0, 0, 80, 0x3020);
    puts_at(0, 1, "\360 ANACHRON", 0x30);
    puts_at(0, 13, left, 0x3F);
    puts_at(0, 79 - (int)strlen(right), right, 0x30);
}

static void newline()
{
    int r;
    if (row < BOT) row++;
    else {
        copy(OLD((unsigned)(kept % KEEP)), CELL(TOP, 0), 80); kept++;
        for (r = TOP; r < BOT; r++) copy(CELL(r, 0), CELL(r + 1, 0), 80);
        fill(BOT, 0, 80, 0x0720);
    }
    col = 0; space = -1;
}

static void put(c, color)
int c, color;
{
    int n, i;

    if (c == '\r') return;
    if (c == '\n') { newline(); return; }
    if (c == '\t') { do put(' ', color); while (col % 8 && col); return; }
    if (col >= 80) {
        if (c == ' ') { newline(); return; }
        if (space > 0 && space > 40) {          /* take the unfinished word along */
            unsigned word[40];
            n = 79 - space;
            for (i = 0; i < n; i++) word[i] = *CELL(row, space + 1 + i);
            fill(row, space, 80 - space, 0x0720);
            newline();
            for (i = 0; i < n; i++) *CELL(row, col++) = word[i];
        } else newline();
    }
    if (c == ' ') space = col;
    *CELL(row, col++) = color << 8 | (c & 0xFF);
}

/* Model text. **bold**, `code` and ``` blocks become colours. */
void scr_text(s, n, color)
char *s;
unsigned n;
int color;
{
    static int lastcolor = -1;
    int c, i;

    if (back) scr_back(-1000);
    if (color != lastcolor) { bold = code = stars = ticks_ = 0; lastcolor = color; if (col) newline(); linestart = 1; }
    while (n--) {
        c = (unsigned char)*s++;
        if (c == '`' && color == C_TEXT) { ticks_++; continue; }
        if (ticks_) {
            if (ticks_ >= 3) code = code == 2 ? 0 : 2; else if (code != 2) code = !code; else for (i = 0; i < ticks_; i++) put('`', 0x0B);
            ticks_ = 0;
        }
        if (c == '*' && color == C_TEXT && !code) { stars++; continue; }
        if (stars) { if (stars == 2) bold = !bold; else for (i = 0; i < stars; i++) put('*', color); stars = 0; }
        if (linestart && c == '\n' && row == BOT && !col && color == C_THINK) continue;
        put(c, code ? 0x0B : bold ? 0x0F : color);
        linestart = c == '\n';
        if (linestart && code == 1) code = 0;
        if (linestart) bold = 0;
    }
}

void scr_line(s, color)
char *s;
int color;
{
    if (back) scr_back(-1000);
    if (col) newline();
    scr_text("", 0, -2);                /* forget colours of the text before */
    while (*s) put(*s++, color);
    newline();
}

/* ---- other programs may draw on the screen ---- */
void scr_save()                         /* the link is idle meanwhile, so its buffer is free */
{
    copy((unsigned far *)tx, CELL(0, 0), 2000);
}
void scr_restore()
{
    union REGS x;
    x.h.ah = 0x0F; int86(0x10, &x, &x);
    if (x.h.al != 3) { x.x.ax = 3; int86(0x10, &x, &x); x.x.ax = 0x1003; x.h.bl = 0; int86(0x10, &x, &x); kept = 0; }
    copy(CELL(0, 0), (unsigned far *)tx, 2000);
}

/* ---- looking back ---- */
void scr_back(n)
int n;
{
    int max = kept > KEEP - BOT ? KEEP - BOT : (int)kept, r, want;

    want = back + n;
    if (want < 0) want = 0;
    if (want > max) want = max;
    if (want == back) return;
    if (!back) for (r = 0; r < BOT; r++) copy(OLD((unsigned)((kept + r) % KEEP)), CELL(TOP + r, 0), 80);       /* the live screen follows the kept lines */
    back = want;
    for (r = 0; r < BOT; r++) copy(CELL(TOP + r, 0), OLD((unsigned)((kept + r - back) % KEEP)), 80);
}

/* ---- keys ---- */
static int ahead[64], nahead;           /* typed while the agent was busy, kept for the next line */

static int ready() { return _bios_keybrd(_KEYBRD_READY) != 0; }
int keyhit() { return nahead || ready(); }

static int readkey()
{
    unsigned k;
    while (!ready()) { union REGS r; int86(0x28, &r, &r); halt(); }
    k = _bios_keybrd(_KEYBRD_READ);
    return (k & 0xFF) && (k & 0xFF) != 0xE0 ? k & 0xFF : K(k >> 8);
}

int getkey()
{
    int i, k;
    if (!nahead) return readkey();
    k = ahead[0]; nahead--;
    for (i = 0; i < nahead; i++) ahead[i] = ahead[i + 1];
    return k;
}

/* While busy: the next key that means something now (Esc, Ctrl-C, PgUp, PgDn), or 0. Others wait for the next line. */
int signal_key()
{
    int k;
    while (ready()) {
        k = readkey();
        if (k == 27 || k == 3 || k == K(73) || k == K(81)) return k;
        if (nahead < 64) ahead[nahead++] = k;
    }
    return 0;
}

static char hist[1024];                 /* earlier lines, one after another */
static int hend;

int input(buf, max)
char *buf;
int max;
{
    int n = 0, pos = 0, from = 0, c, k;
    char *h = hist + hend, *p, *q;

    buf[0] = 0;
    for (;;) {
        if (pos < from) from = pos;
        if (pos - from > 76) from = pos - 76;
        fill(INP, 0, 80, 0x0F20);
        puts_at(INP, 0, "\020", 0x0E);
        for (k = 0; k < 78 && from + k < n; k++) *CELL(INP, 2 + k) = 0x0F00 | (unsigned char)buf[from + k];
        cursor(INP, 2 + pos - from);
        c = getkey();
        if (back && c != K(73) && c != K(81)) scr_back(-1000);
        switch (c) {
        case 13:
            if (!n) break;
            fill(INP, 0, 80, 0x0720); cursor(INP, 0);
            while (hend + n + 1 > sizeof(hist)) { if (!hend) return 1; k = strlen(hist) + 1; memmove(hist, hist + k, hend -= k); }
            memcpy(hist + hend, buf, n + 1); hend += n + 1;
            return 1;
        case 27: if (!n) return 0; n = pos = 0; break;
        case 8: if (pos) { memmove(buf + pos - 1, buf + pos, n - pos); pos--; n--; } break;
        case K(83): if (pos < n) { memmove(buf + pos, buf + pos + 1, n - pos - 1); n--; } break;
        case K(75): if (pos) pos--; break;
        case K(77): if (pos < n) pos++; break;
        case K(71): pos = 0; break;
        case K(79): pos = n; break;
        case K(73): scr_back(BOT - 2); break;
        case K(81): scr_back(2 - BOT); break;
        case K(72):
            for (q = 0, p = hist; p < h; p += strlen(p) + 1) q = p;
            if (q) { h = q; strcpy(buf, h); n = pos = strlen(buf); }
            break;
        case K(80):
            if (h < hist + hend) h += strlen(h) + 1;
            if (h < hist + hend) strcpy(buf, h); else buf[0] = 0;
            n = pos = strlen(buf); break;
        default:
            if (c < 32 || c > 255 || n >= max - 1) break;
            memmove(buf + pos + 1, buf + pos, n - pos); buf[pos++] = c; n++;
        }
        buf[n] = 0;
    }
}

int yes(q)
char *q;
{
    int c;
    char b[80];

    fill(INP, 0, 80, 0x0E20);
    strncpy(b, q, 70); b[70] = 0; strcat(b, " (y/n) ");
    puts_at(INP, 1, b, 0x0E); cursor(INP, 1 + (int)strlen(b));
    while (keyhit()) getkey();
    do c = getkey() | 0x20; while (c != 'y' && c != 'n' && c != (27 | 0x20));
    fill(INP, 0, 80, 0x0720); cursor(INP, 0);
    return c == 'y';
}
