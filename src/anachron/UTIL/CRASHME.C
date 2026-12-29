/* CRASHME: misbehave on purpose, to test crash handling. */
#include <dos.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <conio.h>

static unsigned char ud[] = { 0x0F, 0x0B, 0xC3 };       /* no such instruction */

int main(argc, argv)
int argc;
char **argv;
{
    char *a = argc > 1 ? argv[1] : "";
    void (far *f)();

    if (!stricmp(a, "exit")) return atoi(argv[2]);
    printf("about to %s\n", a); fflush(stdout);
    if (!stricmp(a, "opcode")) { f = (void (far *)())(void far *)ud; (*f)(); }
    if (!stricmp(a, "hang")) for (;;) ;
    if (!stricmp(a, "hangcli")) { _disable(); for (;;) ; }
    if (!stricmp(a, "key")) return getch();
    fputs("usage: CRASHME exit N | opcode | hang | hangcli | key\n", stderr);
    return 1;
}
