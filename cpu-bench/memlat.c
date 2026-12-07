// STREAM-style triad/copy/read + pointer-chase latency. Matches the Strata mem-bench methodology
// (768 MiB working set) so numbers are comparable to ~/.local/state/strata/mem-bench-2400.json.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <omp.h>
static double now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec+1e-9*t.tv_nsec; }
int main(int argc,char**argv){
  int threads = argc>1?atoi(argv[1]):10;
  size_t n = (size_t)(argc>2?atoi(argv[2]):768)<<20;  // bytes
  size_t N = n/sizeof(double);
  double *a=aligned_alloc(64,N*8),*b=aligned_alloc(64,N*8),*c=aligned_alloc(64,N*8);
  #pragma omp parallel for schedule(static)
  for(size_t i=0;i<N;i++){a[i]=1.0;b[i]=2.0;c[i]=0.0;}
  omp_set_num_threads(threads);
  double t0,t1; size_t stride=N/threads;
  t0=now();
  #pragma omp parallel
  { size_t s=omp_get_thread_num()*stride, e=s+stride; if(e>N)e=N;
    for(size_t i=s;i<e;i++) a[i]=b[i]+3.0*c[i]; }
  t1=now(); double triad=3.0*n/(t1-t0)/1e9;
  t0=now();
  #pragma omp parallel
  { size_t s=omp_get_thread_num()*stride, e=s+stride; if(e>N)e=N;
    for(size_t i=s;i<e;i++) c[i]=a[i]; }
  t1=now(); double copy=2.0*n/(t1-t0)/1e9;
  t0=now(); double sink=0;
  #pragma omp parallel reduction(+:sink)
  { size_t s=omp_get_thread_num()*stride, e=s+stride; if(e>N)e=N; double acc=0;
    for(size_t i=s;i<e;i++) acc+=b[i]; sink+=acc; }
  t1=now(); double read=1.0*n/(t1-t0)/1e9;
  // pointer chase: 64-byte nodes inside buffer a, random cycle, latency per dependent load
  size_t slots = n/64;
  unsigned char *buf = (unsigned char*)a;
  for(size_t i=0;i<slots;i++) *(size_t*)(buf + i*64) = (i+1)%slots;
  for(size_t i=slots-1;i>0;i--){ size_t j=(size_t)(((double)rand()/RAND_MAX)*(i+1));
     size_t ti=*(size_t*)(buf+i*64), tj=*(size_t*)(buf+j*64);
     *(size_t*)(buf+i*64)=tj; *(size_t*)(buf+j*64)=ti; }
  size_t cur=0; size_t steps=20000000;
  t0=now();
  for(size_t i=0;i<steps;i++){ cur = *(volatile size_t*)(buf + cur*64); __asm__ __volatile__("":::"memory"); }
  t1=now(); double lat=(t1-t0)/steps*1e9;
  printf("{\"threads\":%d,\"working_set_mib\":%zu,\"triad_gbs\":%.2f,\"copy_gbs\":%.2f,\"read_gbs\":%.2f,\"latency_ns\":%.1f}",
      threads, n>>20, triad, copy, read, lat);
  return 0;
}
