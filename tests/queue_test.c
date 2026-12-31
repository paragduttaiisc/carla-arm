// Stress test of the lock-free queue Unreal 4.26 uses for its tasks (FLockFreePointerFIFOBase in LockFreeList.h).
// Like Unreal, it uses plain loads, which is only safe with x86 memory ordering.
//
//   gcc -O2 -o queue_test queue_test.c -lpthread              # on an x86 machine
//   BOX64_DYNAREC_STRONGMEM=0 box64 ./queue_test 5            # on ARM: FAIL within a second
//   BOX64_DYNAREC_STRONGMEM=1 box64 ./queue_test 5            # PASS
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
typedef uint64_t u64;
#define PTR(x) ((x) & 0x3ffffffULL)
#define NEXT(old, ptr) ((((old) + 0x4000000ULL) & ~0x3ffffffULL) | (ptr))
#define LOAD(p) (*(volatile u64 *)(p))
#define CAS(p, old, new) __sync_bool_compare_and_swap(p, old, new)
#define N 4096
#define THREADS 8
struct link { u64 next, payload; } links[N];
u64 head __attribute__((aligned(128))), tail __attribute__((aligned(128)));
static __thread u64 cache[N]; static __thread int ncache;  // links owned by this thread
volatile int stop; volatile u64 nulls; u64 pushed, popped, sum_in, sum_out;

static void push(u64 item, u64 payload) {
  LOAD(&links[item].next) = LOAD(&links[item].next) & ~0x3ffffffULL;
  *(volatile u64 *)&links[item].payload = payload;
  u64 t;
  for (;;) {
    t = LOAD(&tail);
    u64 n = LOAD(&links[PTR(t)].next);
    if (LOAD(&tail) != t) continue;
    if (!PTR(n)) { if (CAS(&links[PTR(t)].next, n, NEXT(n, item))) break; }
    else CAS(&tail, t, NEXT(t, PTR(n)));
  }
  CAS(&tail, t, NEXT(t, item));
}
static u64 pop(void) {
  for (;;) {
    u64 h = LOAD(&head), t = LOAD(&tail);
    if (!PTR(h)) { __sync_fetch_and_add(&nulls, 1); stop = 1; return 0; }  // Unreal dereferences null here
    u64 n = LOAD(&links[PTR(h)].next);
    if (LOAD(&head) != h) continue;
    if (PTR(h) == PTR(t)) { if (!PTR(n)) return 0; CAS(&tail, t, NEXT(t, PTR(n))); }
    else {
      u64 r = *(volatile u64 *)&links[PTR(n)].payload;
      if (CAS(&head, h, NEXT(h, PTR(n)))) { cache[ncache++] = PTR(h); return r; }
    }
  }
}
static void *work(void *arg) {
  u64 id = (u64)arg, in = 0, out = 0, si = 0, so = 0, x = id * 7919 + 1;
  for (int i = 0; i < 64; i++) cache[ncache++] = 2 + id * 64 + i;
  while (!stop) {
    x = x * 6364136223846793005ULL + 1;
    if ((x >> 40 & 1) && ncache) { u64 v = (x >> 20 & 0xffff) + 1; push(cache[--ncache], v); in++; si += v; }
    else { u64 v = pop(); if (v) { out++; so += v; } }
  }
  __sync_fetch_and_add(&pushed, in); __sync_fetch_and_add(&popped, out);
  __sync_fetch_and_add(&sum_in, si); __sync_fetch_and_add(&sum_out, so);
  return 0;
}
int main(int argc, char **argv) {
  int secs = argc > 1 ? atoi(argv[1]) : 10;
  head = tail = 1;
  pthread_t th[THREADS];
  for (u64 i = 0; i < THREADS; i++) pthread_create(&th[i], 0, work, (void *)i);
  struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
  do { usleep(1000); clock_gettime(CLOCK_MONOTONIC, &t1); } while (!stop && t1.tv_sec - t0.tv_sec < secs);
  double el = t1.tv_sec - t0.tv_sec + (t1.tv_nsec - t0.tv_nsec) / 1e9;
  stop = 1; alarm(5);  // a thread stuck in a broken queue never returns
  for (int i = 0; i < THREADS; i++) pthread_join(th[i], 0);
  if (!nulls) { ncache = 0; u64 v; while ((v = pop())) { popped++; sum_out += v; } }
  int ok = !nulls && pushed == popped && sum_in == sum_out;
  printf("%s after %.3f s: null head %llu, pushed %llu, popped %llu\n", ok ? "PASS" : "FAIL", el, (unsigned long long)nulls, (unsigned long long)pushed, (unsigned long long)popped);
  return !ok;
}
