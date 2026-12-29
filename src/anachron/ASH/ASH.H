/* ASH: Anachron's shell */
#define LMAX 1024               /* longest command line */

extern void outs(char *s);              /* write to standard output */
extern void outf(char *fmt, ...);
extern void errf(char *fmt, ...);       /* write to standard error */
extern int  getkey(void);               /* 0x100 + scan code for special keys */

/* EDIT.C */
extern int  readline(char *prompt, char *buf);          /* 0 = end of input */
extern void hist_load(void);
extern void hist_add(char *s);
extern void hist_show(void);

/* ASH.C */
extern char *builtin_name(int i);       /* names for completion, 0 at the end */
