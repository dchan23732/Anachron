/* Heart: Anachron's 32-bit kernel. Plain C that GCC and TCC both accept. */
#ifndef HEART_H
#define HEART_H

typedef unsigned char  u8;
typedef unsigned short u16;
typedef unsigned int   u32;

/* What the loader (stub.S) tells the kernel. Same order there. */
struct boot {
    u32 size;           /* bytes of kernel copied to BASE */
    u32 ext_kb;         /* memory above 1 MB, from the BIOS */
    u32 stub;           /* linear address of the loader */
    u32 cmdline;        /* linear address of the text after DEVICE= */
};

/* What entry.S saves when the processor reports a fault. */
struct frame {
    u32 edi, esi, ebp, esp0, ebx, edx, ecx, eax;
    u32 vector, error, eip, cs, eflags;
};

static inline void outb(u16 port, u8 v) { __asm__ volatile("outb %0, %1" : : "a"(v), "d"(port)); }

extern char log_text[];
extern u32 log_used;
void log_char(int c);
void logf(const char *fmt, ...);        /* %s %c %d %u %x %X (8 digits) %b (2 digits) %% */

void trap_init(void);
void trap(struct frame *f);
void panic(struct frame *f, const char *why);

u32 kmain(struct boot *b);              /* 0 = all is well */
#endif
