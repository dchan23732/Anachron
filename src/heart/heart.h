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
    u32 cs, ip, ss, sp; /* where DOS goes on, as a guest */
    u32 int15;          /* offset of the loader's INT 15h entry */
};

/* What entry.S saves when the processor reports a fault. */
struct frame {
    u32 edi, esi, ebp, esp0, ebx, edx, ecx, eax;
    u32 vector, error, eip, cs, eflags;
    u32 esp, ss, es, ds, fs, gs;        /* only there when the guest was interrupted */
};

#define PAGE     4096
#define KERNEL   0x110000               /* the kernel's own megabyte: code, data, page tables */
#define RESERVED 0x100000
#define F_TF     0x100
#define F_IF     0x200
#define F_VM     0x20000
#define IS_GUEST(f) ((f)->eflags & F_VM)
#define IRQ_BASE 0x50                   /* hardware interrupts, clear of the processor's own vectors */

static inline void outb(u16 port, u8 v) { __asm__ volatile("outb %0, %1" : : "a"(v), "d"(port)); }
static inline u8 inb(u16 port) { u8 v; __asm__ volatile("inb %1, %0" : "=a"(v) : "d"(port)); return v; }

extern char log_text[];
extern u32 log_used;
void log_char(int c);
void logf(const char *fmt, ...);        /* %s %c %d %u %x %X (8 digits) %b (2 digits) %% */

void trap_init(void);
void trap(struct frame *f);
void panic(struct frame *f, const char *why);

void paging_init(u32 ext_kb);
int bios_memory(struct frame *f);       /* memory.c: INT 15h calls about memory above 1 MB; 0 = not one of them */
extern u32 guest_ext_kb;
int service(struct frame *f);           /* service.c: questions to the kernel itself; 0 = not one */

void pic_init(void);                    /* pic.c */
void pic_raise(u32 irq);
int  pic_pending(void);
u32  pic_accept(void);
void pic_write(u32 port, u8 v);
u8   pic_read(u32 port);

void ports_init(u8 *map);               /* ports.c */
u32  port_in(u32 port, u32 size);
void port_out(u32 port, u32 size, u32 v);
void restart(const char *why);
extern u32 a20;

/* The guest: DOS and all it runs, in virtual 8086 mode (vm86.c). */
void guest_fault(struct frame *f);      /* the processor stopped the guest */
void guest_irq(struct frame *f, u32 irq);
void guest_nmi(struct frame *f);
void guest_start(struct boot *b);       /* does not return */
void enter_guest(struct frame *f);      /* entry.S; does not return */
void load_tables(void);                 /* entry.S: use the kernel's own GDT and task register */
extern u8 tss[];
extern u32 gdt[];

struct stats { u32 faults, ints, irqs, held, cli, sti, pushf, popf, iret, hlt, odd, io; };
extern struct stats stats;

u32 kmain(struct boot *b);              /* returns only if it cannot start; not 0 */
#endif
