#!/usr/bin/env python3
"""Compare host lookup and read-watch CPU costs with the 108 git tree.

Run in a checkout containing commit 8971214c. A single thread uses a regular
mutex for both builds to isolate table costs, not global-lock contention or
emulated game FPS. Compiles local sources and the pinned 108 baseline only.
"""
from pathlib import Path
import os
import statistics
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = '8971214c0e456bd9d4f3f66e6a6faadb64370f34'
XENIA = Path('emulator-core/src/main/cpp/xenia/src/xenia')
BENCH = r'''#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <numeric>
#include <random>
#include <memory>
#include <iostream>
#include "xenia/cpu/entry_table.h"
namespace xe::cpu{class Function{};}
using namespace xe::cpu;
struct SharedMemory {static constexpr uint32_t kBufferSize=512u<<20;};
struct Watch{
  std::unique_ptr<std::atomic<uint64_t>[]> resolve_read_pages_ = std::make_unique<std::atomic<uint64_t>[]>(2048);
  #include "watch.inc"
};
int main() {
  auto timestamp=[](){return std::chrono::steady_clock::now();};
  auto now=timestamp();
  auto record=[&](){auto next=timestamp();std::cout<<std::chrono::duration<double,std::milli>(next-now).count()<<" ";now=timestamp();};
  EntryTable tab; Function f;
  constexpr size_t n=32768;
  std::array<uint32_t,n> addresses;
  std::iota(addresses.begin(), addresses.end(),0u);
  std::mt19937 random(109);
  std::shuffle(addresses.begin(),addresses.end(),random);
  for(auto& a:addresses) a=0x82000000+a*128;
  now=timestamp();
  for(uint32_t a:addresses){
    Entry* entry;
    if(tab.GetOrCreate(a,&entry)!=Entry::STATUS_NEW)abort();
    #ifdef UPDATED
    if(!tab.Publish(entry,&f,a+124))abort();
    #else
    entry->function=&f;entry->end_address=a+124;entry->status=Entry::STATUS_READY;
    #endif
  }
  record();
  uint64_t sum=0;
  for(int i=0;i<10;++i)for(auto a:addresses)sum+=tab.Get(a)->address;
  record();
  for(int i=0;i<2000;++i)sum+=tab.FindWithAddress(addresses[i]+4).size();
  record();
  Watch w;
  for(int i=0;i<2000000;++i)sum+=w.AnyResolvePageRead((i&0xFFF)<<12,225280);
  record();
  std::cout<<sum<<"\n";
}
'''


def build(tmp, old):
    directory = tmp / ('108' if old else 'local')
    directory.mkdir()
    def source(path):
        file = XENIA / path
        if old:
            return subprocess.check_output(['git', 'show', f'{BASE}:{file}'], cwd=ROOT)
        return (ROOT / file).read_bytes()
    cpu = directory / 'xenia/cpu'
    cpu.mkdir(parents=True)
    for file in ('entry_table.h', 'entry_table.cc'):
        (cpu / file).write_bytes(source('cpu/' + file))
    if old:
        base = directory / 'xenia/base'
        base.mkdir()
        (base / 'split_map.h').write_bytes(source('base/split_map.h'))
        (base / 'mutex.h').write_text('''#include <mutex>
namespace xe { class global_critical_region {
  std::mutex m_;
 public: std::unique_lock<std::mutex> Acquire(){return std::unique_lock<std::mutex>(m_);}
}; }
''')
        (base / 'profiling.h').touch()
        (base / 'threading.h').write_text('''#include <thread>
namespace xe::threading{void Sleep(std::chrono::microseconds t){std::this_thread::sleep_for(t);}}
''')
    watch = source('gpu/command_processor_resolve_readwatch.inc')
    (directory / 'watch.inc').write_bytes(
        watch[watch.index(b'void MarkResolvePagesRead('):watch.index(b'// Arms a resolve range')])
    (directory / 'bench.cc').write_text(BENCH)
    args = [os.environ.get('CXX', 'c++'), '-O3', '-std=c++20', '-pthread', '-I.']
    if not old:
        args.append('-DUPDATED')
    subprocess.run(args + ['bench.cc', 'xenia/cpu/entry_table.cc', '-o', 'bench'],
                   cwd=directory, check=True)
    return directory / 'bench'


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        binaries = [build(Path(temp), old) for old in (True, False)]
        times = {exe: [] for exe in binaries}
        checksums = set()
        for trial in range(9):
            for exe in (reversed(binaries) if trial % 2 else binaries):
                *results, check = subprocess.check_output([exe], text=True).split()
                checksums.add(check)
                times[exe].append([float(result) for result in results])
        if len(checksums) != 1:
            raise ValueError('Different results between runs')
        print('Host median of 9 in ms: insert 32768, exact 327680, range 2000, watch 2000000')
        for exe, records in times.items():
            print(exe.parent.name, *(round(statistics.median(series), 3)
                                     for series in zip(*records)))
