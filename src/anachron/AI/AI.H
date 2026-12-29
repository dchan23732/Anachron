/* AI: the agent that lives in the machine */
#define MK_FP(s, o) ((void far *)((unsigned long)(s) << 16 | (unsigned)(o)))
#define MAXPAY 4096

/* AI.C: the link to the relay on the host */
extern unsigned char rx[], tx[];        /* payload of the last reply at rx+5; build requests at tx+6 */
extern unsigned rxlen;
extern int  ask(int op, unsigned len);  /* status of the reply; 255 = given up */
extern int  arg(int call, char *name, long off, int crlf);      /* a piece of a tool argument into rx+5; length, or -1 */

/* SCREEN.C */
#define C_TEXT  0x07
#define C_THINK 0x08
#define C_TOOL  0x0B
#define C_USER  0x0E
#define C_NOTE  0x02
#define C_ERR   0x0C
#define K(s) (0x100 + (s))
extern void scr_init(void);
extern void scr_bar(char *left, char *right);
extern void scr_text(char *s, unsigned n, int color);   /* streamed text, word wrap */
extern void scr_line(char *s, int color);               /* a line of its own */
extern void scr_save(void);             /* around other programs */
extern void scr_restore(void);
extern void scr_back(int lines);        /* look back; negative = towards the end */
extern int  keyhit(void);
extern int  getkey(void);
extern int  signal_key(void);
extern int  input(char *buf, int max);  /* the line at the bottom; 0 = Esc on an empty line */
extern int  yes(char *question);

/* TOOLS.C */
extern void dotool(int call, char *name);
extern void restarted(int call, char *name);    /* finish the call that the restart interrupted */
extern int  shell(void);
extern void stage(char *s);             /* AI.C: what the bar says is going on */
extern int  choose(char *model);        /* AI.C: start a model; 1 = ready */
extern int  consent(char *question);
