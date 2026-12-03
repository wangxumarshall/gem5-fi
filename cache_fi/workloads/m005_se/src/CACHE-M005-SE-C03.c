#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>

static volatile uint64_t cfi_data[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_flag[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_ready[8][8] __attribute__((aligned(64)));
static volatile uint64_t cfi_pre __attribute__((aligned(64)));
static volatile unsigned char cfi_conf[1 << 16] __attribute__((aligned(64)));
static volatile uint64_t cfi_aux[8];
static uint64_t cfi_result[8];

static void pin(int cpu)
{
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    if (sched_setaffinity(0, sizeof(set), &set) != 0)
        perror("sched_setaffinity");
}

static void evict(volatile unsigned char *base, volatile uint64_t *addr)
{
    uintptr_t b = (uintptr_t)base, x = (uintptr_t)addr;
    unsigned s = (unsigned)(((x >> 6) - (b >> 6)) & 63);
    for (int i = 0; i < 16; ++i)
        base[s * 64 + (unsigned)i * 4096] = (unsigned char)(i + 1);
}



static void *writer(void *arg)
{
    (void)arg;
    pin(1);
    volatile uint64_t sink = 0;
    for (int i = 0; i < 8; ++i)
        sink += cfi_data[i][0];
    __atomic_store_n(&cfi_pre, 1, __ATOMIC_RELEASE);
    for (int i = 0; i < 8; ++i) {
        while (__atomic_load_n(&cfi_ready[i][0], __ATOMIC_ACQUIRE) == 0)
            ;
        __atomic_store_n(&cfi_data[i][0], (uint64_t)((0x1000 + i)),
                         __ATOMIC_RELAXED);
        evict(cfi_conf, &cfi_data[i][0]);
        __atomic_store_n(&cfi_flag[i][0], (uint64_t)((0x5000 + i)),
                         __ATOMIC_RELEASE);
    }
    return NULL;
}

int main(void)
{
    pthread_t wt;
    pthread_create(&wt, NULL, writer, NULL);
    pin(0);
    while (__atomic_load_n(&cfi_pre, __ATOMIC_ACQUIRE) == 0)
        ;
    for (int i = 0; i < 8; ++i) {
        (void)cfi_data[i][0];
        __atomic_store_n(&cfi_ready[i][0], 1, __ATOMIC_RELEASE);
        while (__atomic_load_n(&cfi_flag[i][0], __ATOMIC_RELAXED) !=
               (uint64_t)((0x5000 + i)))
            ;
        evict(cfi_conf, &cfi_data[i][0]); __atomic_thread_fence(__ATOMIC_SEQ_CST);
        while (__atomic_load_n(&cfi_flag[i][0], __ATOMIC_ACQUIRE) !=
               (uint64_t)((0x5000 + i)))
            ;
        uint64_t post = cfi_data[i][0];
        
        printf("M005SE i=%d post=%016llx\n", i,
               (unsigned long long)post);
        cfi_result[i] = post;
    }
    pthread_join(wt, NULL);
    uint64_t sum = 0;
    for (int i = 0; i < 8; ++i) {
        sum += cfi_result[i];
    }
    printf("M005SE_SUM=%016llx\n", (unsigned long long)sum);
    return 0;
}
