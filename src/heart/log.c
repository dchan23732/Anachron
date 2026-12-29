/* The kernel's log: kept in memory, where the host can read it, and copied to QEMU's debug port. */
#include "heart.h"

#define LOG_SIZE 16384
char log_text[LOG_SIZE];                /* a ring: log_used counts every character ever written */
u32 log_used;

void log_char(int c)
{
    log_text[log_used++ % LOG_SIZE] = (char)c;
    outb(0xE9, (u8)c);
}

static void number(u32 v, u32 base, int width)
{
    char b[12];
    int n = 0;
    do { b[n++] = "0123456789ABCDEF"[v % base]; v /= base; } while (v);
    while (n < width) b[n++] = '0';
    while (n) log_char(b[--n]);
}

void logf(const char *fmt, ...)
{
    __builtin_va_list a;
    const char *s;
    int d;

    __builtin_va_start(a, fmt);
    for (; *fmt; fmt++) {
        if (*fmt != '%') { log_char(*fmt); continue; }
        switch (*++fmt) {
        case 's': for (s = __builtin_va_arg(a, const char *); *s; s++) log_char(*s); break;
        case 'c': log_char(__builtin_va_arg(a, int)); break;
        case 'd':
            d = __builtin_va_arg(a, int);
            if (d < 0) { log_char('-'); number(0u - (u32)d, 10, 1); } else number((u32)d, 10, 1);
            break;
        case 'u': number(__builtin_va_arg(a, u32), 10, 1); break;
        case 'x': number(__builtin_va_arg(a, u32), 16, 1); break;
        case 'b': number(__builtin_va_arg(a, u32), 16, 2); break;
        case 'X': number(__builtin_va_arg(a, u32), 16, 8); break;
        case 0: fmt--; break;
        default: log_char(*fmt);
        }
    }
    __builtin_va_end(a);
}
