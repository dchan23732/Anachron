/* POWEROFF: flush the disk and switch the machine off. POWEROFF /R restarts it. */
#include <stdio.h>
#include "low.h"

int main(argc, argv)
int argc;
char **argv;
{
    if (argc > 1 && (argv[1][1] == 'r' || argv[1][1] == 'R')) reboot();
    poweroff();
    fputs("The BIOS refused to switch off. It is safe to close the machine.\n", stderr);
    return 1;
}
