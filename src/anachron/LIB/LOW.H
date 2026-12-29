/* Guarded program launch and crash records. See LOW.ASM. */

#define EXIT_CRASH  254         /* divide error or invalid opcode */
#define EXIT_KILL   253         /* stopped by the host */
#define EXIT_CTRLC  130

#pragma pack(1)
struct crash {
    char mark[6];
    unsigned char valid, type;
    unsigned ax, bx, cx, dx, si, di, bp, sp, ds, es, ss, ip, cs, fl;
    unsigned char code[8];
    unsigned stk[8];
};
#pragma pack()

extern int  gexec(char far *prog, void far *block);
extern int  getcrash(struct crash *p);
extern void ctlcoff(void);
extern void poweroff(void);
extern void reboot(void);
extern void halt(void);

/* LAUNCH.C */
extern int  launch(char *prog, char *tail, unsigned envseg, int *how);
extern char *crashtext(struct crash *p, char *buf);
extern struct crash lastcrash;

/* LINK.C */
extern void mkcrc(void);
extern unsigned crc(unsigned char *p, unsigned n);
extern int  invited(char *want);        /* was QEMU started with this -fw_cfg name? */
