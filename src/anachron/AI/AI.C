/*
 * AI: the agent that lives in the machine.
 *
 * It talks to a relay on the host over COM2. The relay owns the conversation
 * and passes it to the model; everything else happens here: this program shows
 * the answer, carries out the tool calls on this very machine and decides
 * whether to go on.
 *
 * Frames as in AGENT.C, but this side asks and the host answers. A request that
 * gets no answer is sent again with the same number and is done only once.
 *
 * AI /AUTO ends at once unless QEMU was started with
 *   -fw_cfg name=opt/anachron/ai,string=1
 */
#include <conio.h>
#include <dos.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ai.h"
#include "low.h"

#define COM 0x2F8

unsigned char rx[MAXPAY + 16], tx[MAXPAY + 16];
unsigned rxlen;

static int seq, flags, percent, asking = 0;
static char title[40], doing[60];
static char line[1024];

static char keys[] = "Esc stop  PgUp back  /help";

static void bar()
{
    char r[80];
    sprintf(r, "%s  %d%%", title, percent);
    scr_bar(doing[0] ? doing : keys, r);
}

void stage(s)
char *s;
{
    strncpy(doing, s, 48); doing[48] = 0;
    bar();
}

/* ---- link ---- */

static int get(limit)                   /* -1 after so many clock ticks of silence */
int limit;
{
    long far *ticks = (long far *)MK_FP(0x40, 0x6C);
    long t = *ticks;
    unsigned n = 0;

    while (!(inp(COM + 5) & 1)) {
        if (*ticks - t > limit || *ticks < t) return -1;
        if (++n > 20000) { n = 0; halt(); }
    }
    return inp(COM);
}

static int frame(limit)                 /* one good reply into rx: 1, or 0 */
int limit;
{
    unsigned n, len;
    int c;

    do if ((c = get(limit)) < 0) return 0; while (c != 1);
    for (n = 0; n < 5; n++) { if ((c = get(9)) < 0) return 0; rx[n] = c; }
    len = rx[3] | (unsigned)rx[4] << 8;
    if (rx[0] != 'R' || len > MAXPAY) return 0;
    for (n = 0; n < len + 2; n++) { if ((c = get(9)) < 0) return 0; rx[5 + n] = c; }
    if (crc(rx, len + 5) != (rx[len + 5] | (unsigned)rx[len + 6] << 8)) return 0;
    rx[5 + len] = 0;
    rxlen = len;
    return 1;
}

int ask(op, len)
int op;
unsigned len;
{
    unsigned c, i;
    int tries;

    seq = (seq + 1) & 0xFF;
    tx[0] = 1; tx[1] = 'Q'; tx[2] = seq; tx[3] = op; tx[4] = len; tx[5] = len >> 8;
    c = crc(tx + 1, len + 5);
    tx[len + 6] = c; tx[len + 7] = c >> 8;
    for (tries = 0; ; tries++) {
        for (i = 0; i < len + 8; i++) {
            if (!(i & 15)) while (!(inp(COM + 5) & 0x20)) ;
            outp(COM, tx[i]);
        }
        while (frame(op == 'E' ? 36 : 90)) if (rx[1] == (unsigned char)seq) return rx[2];
        if (tries == 1) scr_line("The host does not answer. Still trying; Esc gives up.", C_ERR);
        if (signal_key() == 27) return 255;
    }
}

int arg(call, name, off, crlf)
int call, crlf;
char *name;
long off;
{
    tx[6] = call; tx[7] = crlf; *(long *)(tx + 8) = off;
    strcpy((char *)tx + 12, name);
    return ask('A', strlen(name) + 7) ? -1 : (int)rxlen;
}

/* ---- the model ---- */

/* Show what comes until the end of an answer. Tool calls go into calls[].
   1 = finished, 0 = failed or stopped. */
#define MAXCALLS 16
static struct { char index, name[16], what[90]; } calls[MAXCALLS];
static int ncalls;

static int listen(quiet)
int quiet;
{
    char *d = (char *)rx + 5;
    int ok = 1;
    static char spin[] = "|/-\\", now[60];
    static int turn;
    long far *ticks = (long far *)MK_FP(0x40, 0x6C);
    long t0 = *ticks;
    int k;

    if (!quiet) ncalls = 0;             /* a model switch happens in the middle of the calls */
    strcpy(now, quiet ? "summarising" : "reading");
    for (;;) {
        if (ask('E', 0)) return 0;
        while ((k = signal_key()) != 0) {
            if (k == 27 || k == 3) { ask('S', 0); ok = 0; strcpy(now, "stopping"); d[0] = '-'; }
            else if (k == K(73)) scr_back(20);
            else if (k == K(81)) scr_back(-20);
        }
        switch (d[0]) {
        case 'R': strcpy(now, "thinking"); if (!quiet) scr_text(d + 1, rxlen - 1, C_THINK); break;
        case 'T': if (!quiet) { strcpy(now, "writing"); scr_text(d + 1, rxlen - 1, C_TEXT); } break;
        case 'W': strncpy(now, d + 1, 34); now[34] = 0; break;
        case 'C':
            if (ncalls < MAXCALLS) {
                calls[ncalls].index = d[1];
                strncpy(calls[ncalls].name, d + 2, 15);
                strncpy(calls[ncalls].what, d + 3 + strlen(d + 2), 88);
                ncalls++;
            }
            break;
        case 'X': scr_line(d + 1, C_ERR); return 0;
        case 'D':
            percent = (unsigned char)d[1];
            strncpy(title, d + 2, 30);
            doing[0] = 0; bar();
            return ok;
        }
        if (d[0] == '-' || !turn) {
            char b[60];
            sprintf(b, "%c %s %lds", spin[turn = (turn + 1) & 3], now, (*ticks - t0) * 10 / 182);
            stage(b);
        } else turn = (turn + 1) & 3;
    }
}

int consent(q)
char *q;
{
    if (flags & 1) return 1;
    if (flags & 2) return 0;
    return yes(q);
}

int choose(model)
char *model;
{
    strcpy((char *)tx + 6, model);
    if (ask('M', strlen(model) + 1)) { scr_line((char *)rx + 5, C_ERR); return 0; }
    if (rx[5] != 1) { scr_line((char *)rx + 5, C_NOTE); return 0; }
    return listen(1);
}

/* 'G' or 'K', with the question whether to start a model where one is needed. 1 = under way */
static int begin(op)
int op;
{
    int e;
    char model[32], q[100];

    for (;;) {
        if (!(e = ask(op, 0))) return 1;
        if (e == 10) {
            strncpy(model, (char *)rx + 5, 31); model[31] = 0;
            strncpy(q, (char *)rx + 6 + strlen((char *)rx + 5), 99); q[99] = 0;
            if (!consent(q)) { scr_line("No model, so nothing happens. /model shows what there is.", C_ERR); return 0; }
            if (!choose(model)) return 0;
            continue;
        }
        if (e == 11) {
            scr_line("(conversation nearly full: summarising it)", C_NOTE);
            if (!begin('K') || !listen(1)) return 0;
            continue;
        }
        if (e != 255) scr_line((char *)rx + 5, C_ERR);
        return 0;
    }
}

/* The agent's loop: ask the model, carry out what it wants, tell it the result, again. */
static void work()
{
    int i, stop = 0;
    char b[120], *end = "stopped";

    while (!stop) {
        if (!begin('G')) break;
        if (!listen(0)) break;
        if (!ncalls) { end = ""; break; }
        for (i = 0; i < ncalls; i++) {
            if (!stop && signal_key() == 27) stop = 1;
            sprintf(b, "%s%s: %s", "\020 ", calls[i].name, calls[i].what);
            if (strlen(b) > 78) strcpy(b + 75, "...");
            scr_line(b, C_TOOL);
            if (!stop && asking && !yes("Do this?")) stop = 1;
            if (stop) {
                tx[6] = calls[i].index; tx[7] = 3;
                strcpy((char *)tx + 8, "Not done: the user stopped here.");
                ask('O', 2 + 32);
                continue;
            }
            stage(calls[i].name);
            dotool(calls[i].index, calls[i].name);
        }
    }
    doing[0] = 0; bar();
    strcpy((char *)tx + 6, end);
    ask('F', strlen(end));
    scr_line("", C_TEXT);
}

static void say(s, n, part)             /* part: 1 first, 2 last */
char *s;
unsigned n;
int part;
{
    tx[6] = part; memcpy(tx + 7, s, n);
    ask('U', n + 1);
}

static void sendfile(name)
char *name;
{
    int h, first = 1;
    unsigned got;
    static char b[512];

    while (*name == ' ') name++;
    if (_dos_open(name, 0, &h)) { scr_line("No such file.", C_ERR); return; }
    do {
        if (_dos_read(h, b, 512, &got)) got = 0;
        say(b, got, first | (got < 512 ? 2 : 0));
        first = 0;
    } while (got == 512);
    _dos_close(h);
    work();
}

static char *help[] = {
    "Type what you want done. The agent works on this machine and reports back.",
    "/model            show the models       /model NAME  start or switch     /model off",
    "/undo             put the machine and the conversation back before the last request",
    "/new              new conversation      /compact     shorten this one by a summary",
    "/send FILE        send a text file as the request",
    "/ask on|off       confirm every step    /shell       a command prompt; EXIT returns",
    "/quit             leave the agent",
    "Esc stops the model. Ctrl-C ends a program the agent started. PgUp looks back.",
    0
};

static void kernel()                    /* say which system this is; see src/heart/service.c */
{
    union REGS r;
    char b[80];
    r.x.ax = 0x4845; r.x.bx = r.x.cx = 0;
    int86(0x15, &r, &r);
    if (r.x.cflag || r.x.ax != 0x4845) strcpy(b, "This is DOS without the 32-bit kernel.");
    else sprintf(b, "DOS runs inside the 32-bit kernel, Heart (M2, step %u).", r.x.bx & 0xFF);
    scr_line(b, C_NOTE);
}

static int command(s)                   /* 0 = leave */
char *s;
{
    int i;
    char *a = strchr(s, ' ');

    if (a) { *a++ = 0; while (*a == ' ') a++; } else a = "";
    if (!stricmp(s, "/quit") || !stricmp(s, "/exit")) return 0;
    if (!stricmp(s, "/help")) for (i = 0; help[i]; i++) scr_line(help[i], C_NOTE);
    else if (!stricmp(s, "/model")) { if (choose(a)) scr_line("Ready.", C_NOTE); }
    else if (!stricmp(s, "/new")) { ask('N', 0); percent = 0; scr_line("New conversation.", C_NOTE); }
    else if (!stricmp(s, "/compact")) { if (begin('K') && listen(1)) { scr_line("Shortened.", C_NOTE); ask('F', 0); } }
    else if (!stricmp(s, "/send")) sendfile(a);
    else if (!stricmp(s, "/ask")) { asking = stricmp(a, "off") != 0; scr_line(asking ? "Every step will be confirmed." : "Steps are no longer confirmed.", C_NOTE); }
    else if (!stricmp(s, "/shell")) shell();
    else if (!stricmp(s, "/undo")) {
        if (!yes("Put machine and conversation back to before the last request?")) return 1;
        if (ask('Z', 0)) { scr_line((char *)rx + 5, C_ERR); return 1; }
        stage("going back"); for (;;) halt();   /* the relay restarts the machine */
    } else scr_line("Unknown command; /help lists them.", C_ERR);
    doing[0] = 0; bar();
    return 1;
}

int main(argc, argv)
int argc;
char **argv;
{
    int state, call;
    char *p, tool[32];

    if (argc > 1 && !stricmp(argv[1], "/AUTO") && !invited("opt/anachron/ai")) return 0;
    mkcrc();
    ctlcoff();
    outp(COM + 1, 0);
    outp(COM + 3, 0x80); outp(COM, 1); outp(COM + 1, 0);
    outp(COM + 3, 3); outp(COM + 2, 7); outp(COM + 4, 3);
    inp(COM);
    seq = (int)*(long far *)MK_FP(0x40, 0x6C) & 0xFF;
    scr_init();
    strcpy(title, "no host"); bar();
    if (ask('H', 0)) { scr_line("No relay. Start this machine with:  ./anachron ai", C_ERR); return 1; }
    state = rx[5]; flags = rx[6]; call = rx[7]; percent = rx[8];
    p = (char *)rx + 9; strncpy(title, p, 30);
    p += strlen(p) + 1; strncpy(tool, p, 31);
    p += strlen(p) + 1;
    bar();
    scr_line("I live in this machine and can change it. Say what you want; /help lists commands.", C_NOTE);
    kernel();
    if (*p) scr_line(p, state == 2 ? C_USER : C_NOTE);
    if (state == 1) restarted(call, tool);
    if (state) work();
    for (;;) {
        if (!input(line, sizeof(line))) continue;
        scr_line("", C_TEXT);
        scr_line(line, C_USER);
        if (line[0] == '/') { if (!command(line)) break; continue; }
        say(line, strlen(line), 3);
        work();
    }
    system("cls");
    return 0;
}
