/* Freestanding M005 reader/writer workload.
 *
 * Raw Linux syscalls keep the ELF small enough to transfer through m5
 * readfile as a base64 shell payload.
 *
 * Frozen M005 semantics:
 *   - two threads pinned to distinct real cores (sched_setaffinity);
 *   - reader holds a valid, readable, CLEAN SHARED old line O;
 *   - writer acquires ownership (Upgrade, no data) and stores N, then
 *     release-publishes a flag epoch on an independent line;
 *   - the hook may skip exactly one reader-L1D invalidate;
 *   - reader observes the same epoch and reads POST.
 *
 * R4 requirements for the frozen eligible predicate ("reader line is clean
 * shared and non-writable") to be reachable in gem5 Classic:
 *   - the writer pre-touches every data line first, so the reader's fill is
 *     a shared fill (a read-miss fill is otherwise marked Writable and the
 *     ownership snoop is never eligible);
 *   - the flag is polled relaxed, an explicit acquire re-confirms the same
 *     epoch, so evict_l1d(cfi_conf, &cfi_data[i][0]); can evict a stale line between the two.
 *
 * evict_l1d(cfi_conf, &cfi_data[i][0]); runs after relaxed epoch observation and before the
 * acquire/POST read.  C03 uses it for real same-set conflict eviction.
 */
typedef unsigned long u64;
typedef unsigned int u32;

static inline long sc5(long n, long a, long b, long c, long d, long e)
{
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    __asm__ __volatile__("svc #0"
                         : "+r"(x0)
                         : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4)
                         : "memory");
    return x0;
}

/* aarch64 mmap takes six arguments (x0..x5); offset must be zero. */
static inline long sc6(long n, long a, long b, long c, long d, long e,
                       long f)
{
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    __asm__ __volatile__("svc #0"
                         : "+r"(x0)
                         : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4),
                           "r"(x5)
                         : "memory");
    return x0;
}

#define SYS_mmap 222
#define SYS_clone 220
#define SYS_sched_setaffinity 122
#define SYS_write 64
#define SYS_exit_group 94
#define CLONE_FLAGS (0x100 | 0x200 | 0x400 | 0x800 | 0x10000 | 0x40000)

static volatile u64 cfi_data[8][8] __attribute__((aligned(64)));
static volatile u64 cfi_flag[8][8] __attribute__((aligned(64)));
static volatile u64 cfi_ready[8][8] __attribute__((aligned(64)));
static volatile u64 cfi_pre __attribute__((aligned(64)));
static volatile u64 cfi_done __attribute__((aligned(64)));
static volatile u64 cfi_sink __attribute__((aligned(64)));
static volatile unsigned char cfi_conf[1 << 16] __attribute__((aligned(64)));
static u64 cfi_result[8];

static inline u64 ld_acq(volatile u64 *p)
{
    u64 v;
    __asm__ __volatile__("ldar %0, [%1]" : "=r"(v) : "r"(p) : "memory");
    return v;
}

static inline void st_rel(volatile u64 *p, u64 v)
{
    __asm__ __volatile__("stlr %0, [%1]" : : "r"(v), "r"(p) : "memory");
}

static inline u64 ld_relaxed(volatile u64 *p)
{
    return *p;
}

static void pin(int cpu)
{
    u64 mask = 1UL << cpu;
    sc5(SYS_sched_setaffinity, 0, 8, (long)&mask, 0, 0);
}

static long write_str(const char *s, long n)
{
    return sc5(SYS_write, 1, (long)s, n, 0, 0);
}

static void put_hex(u64 v)
{
    char b[17];
    for (int i = 15; i >= 0; --i) {
        b[i] = "0123456789abcdef"[v & 15];
        v >>= 4;
    }
    b[16] = '\n';
    write_str(b, 17);
}

static void exit0(void)
{
    sc5(SYS_exit_group, 0, 0, 0, 0, 0);
    for (;;)
        ;
}

/* Evict the caller's private L1D line containing *addr by touching 16
 * distinct lines in the same 32 KiB / 8-way / 64-set L1D set (stride 4 KiB). */
static void evict_l1d(volatile unsigned char *base, volatile u64 *addr)
{
    u64 b = (u64)base, x = (u64)addr;
    unsigned s1 = (unsigned)(((x >> 6) - (b >> 6)) & 63);
    for (int i = 0; i < 16; ++i)
        base[s1 * 64 + (unsigned)i * 4096] = (unsigned char)(i + 1);
}

/* C05: a real data-dependent conditional branch on the POST value (the C
 * ternary is otherwise auto-vectorised into a select with no branch). */
static u64 c05_cond(u64 post, u64 expect)
{
    u64 out;
    __asm__ __volatile__(
        "cmp %1, %2\n\t"
        "b.ne 1f\n\t"
        "mov %0, %1\n\t"
        "b 2f\n\t"
        "1:\n\t"
        "eor %0, %1, %3\n\t"
        "2:\n"
        : "=&r"(out)
        : "r"(post), "r"(expect), "r"((u64)0x8000)
        : "cc");
    return out;
}

static void writer(void)
{
    pin(1);
    /* Establish a sharer before the reader fills, so the reader line is
     * clean shared (non-writable) and the ownership snoop is eligible. */
    for (int i = 0; i < 8; ++i)
        cfi_sink += ld_relaxed(&cfi_data[i][0]);
    st_rel(&cfi_pre, 1);
    for (int i = 0; i < 8; ++i) {
        while (ld_acq(&cfi_ready[i][0]) == 0)
            ;
        st_rel(&cfi_data[i][0], (u64)(0x1000 + i));
        st_rel(&cfi_flag[i][0], (u64)(0x5000 + i));
    }
    st_rel(&cfi_done, 1);
    exit0();
}

void _start(void)
{
    u64 *stack = (u64 *)sc6(SYS_mmap, 0, 65536, 3, 0x22, (long)-1, 0);
    long child = sc5(SYS_clone, CLONE_FLAGS,
                     ((long)stack + 65536) & ~15L, 0, 0, 0);
    if (child == 0)
        writer();
    pin(0);
    while (ld_acq(&cfi_pre) == 0)
        ;
    for (int i = 0; i < 8; ++i) {
        (void)ld_relaxed(&cfi_data[i][0]);      /* preload clean shared O */
        st_rel(&cfi_ready[i][0], 1);
        while (ld_relaxed(&cfi_flag[i][0]) != (u64)(0x5000 + i))
            ;                                    /* relaxed epoch observe */
        evict_l1d(cfi_conf, &cfi_data[i][0]);
        while (ld_acq(&cfi_flag[i][0]) != (u64)(0x5000 + i))
            ;                                    /* acquire same epoch */
        u64 post = ld_relaxed(&cfi_data[i][0]);
        
        write_str("M005 i=", 7);
        put_hex((u64)i);
        write_str("post=", 5);
        put_hex(post);
        cfi_result[i] = post;
    }
    while (ld_acq(&cfi_done) == 0)
        ;
    u64 sum = 0;
    for (int i = 0; i < 8; ++i) {
        sum += cfi_result[i];
    }
    write_str("M005_SUM=", 9);
    put_hex(sum);
    exit0();
}
