"""Execute the production post-restart reset with two real longjmp retries."""
import argparse
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fex-source',type=Path,required=True)
    args=parser.parse_args()
    source=(args.fex_source/'FEXCore/Source/Interface/Core/JIT/JIT.cpp').read_text()
    start=source.index('CPUBackend::CompiledCode Arm64JITCore::CompileCode(')
    boundary='  default: LOGMAN_MSG_A_FMT("Unhandled Arm64 restart condition!");\n  }\n'
    begin=source.index(boundary,start)+len(boundary)
    end=source.index('  // Fairly excessive buffer range',begin)
    reset=source[begin:end]
    cache_source=(args.fex_source/'FEXCore/Source/Interface/Core/CodeCache.cpp').read_text()
    import re
    cache_version=re.search(r'  uint32_t FormatVersion = \d+;',cache_source)[0]
    guard_begin=cache_source.index('  if (header.FormatVersion != CodeCacheHeader {}.FormatVersion) {')
    guard_end=cache_source.index('\n  }',guard_begin)+len('\n  }')
    cache_guard=cache_source[guard_begin:guard_end]
    assert 'CodeData.EntryPoints.clear();' in reset
    unit=r'''
#include <cassert>
#include <csetjmp>
#include <cstdint>
#include <map>
#include <vector>
namespace FEXCore::CPU {struct Relocation {static int Default(){return 0;}};}
struct Pair {uint64_t guest,host;};
struct Debug {std::vector<Pair> GuestOpcodes;std::vector<int> Subblocks;};
struct Header {uint32_t BlockCount=2;};
struct Ir {Header header;uint32_t GetSSACount(){return 100;}Header*GetHeader(){return &header;}};
struct State {
  Debug debug;Ir ir;std::vector<int> JumpTargets,CallReturnTargets,PendingJumpThunks,Relocations{41,42};
  struct Code {std::map<uint64_t,uint64_t> EntryPoints;} CodeData;
  std::jmp_buf jump;
} state;
void compile(){
  auto *DebugData=&state.debug;auto *IR=&state.ir;
  auto &JumpTargets=state.JumpTargets;auto &CallReturnTargets=state.CallReturnTargets;
  auto &PendingJumpThunks=state.PendingJumpThunks;auto &Relocations=state.Relocations;
  auto &CodeData=state.CodeData;
  const auto PrevNumAllocations=Relocations.size();
  const int attempt=setjmp(state.jump);
''' + reset + r'''
  (void)SSACount;
  // Every code buffer starts at host offset 4; failed attempts cannot remain.
  assert(DebugData->GuestOpcodes.empty());assert(DebugData->Subblocks.empty());
  assert(CallReturnTargets.empty()&&PendingJumpThunks.empty()&&CodeData.EntryPoints.empty());
  assert(Relocations.size()==PrevNumAllocations&&Relocations[0]==41&&Relocations[1]==42);
  DebugData->GuestOpcodes.push_back({0,4});
  DebugData->GuestOpcodes.push_back({8,uint64_t(24+attempt*16)});
  DebugData->Subblocks.push_back(attempt);
  CallReturnTargets.push_back(1);PendingJumpThunks.push_back(2);
  CodeData.EntryPoints.emplace(0,4);Relocations.push_back(99);
  // Exercise both far-branch and guard-page/buffer-size restart paths.
  if(attempt<2)std::longjmp(state.jump,attempt+1);
}
''' + r'''
namespace LogMan::Msg {template<class... A> void IFmt(const char*,A...) {}}
struct CodeCacheHeader {
''' + cache_version + r'''
};
void* accept_cache_version(uint32_t version){
  CodeCacheHeader header{};header.FormatVersion=version;
''' + cache_guard + r'''
  return reinterpret_cast<void*>(1);
}
int main(){
  assert(CodeCacheHeader{}.FormatVersion==7);
  assert(accept_cache_version(6)==nullptr);
  assert(accept_cache_version(7)!=nullptr);
  assert(accept_cache_version(8)==nullptr);
  compile();
  assert(state.debug.GuestOpcodes.size()==2&&state.debug.Subblocks.size()==1);
  assert(state.debug.Subblocks[0]==2);
  assert(state.debug.GuestOpcodes[0].host==4&&state.debug.GuestOpcodes[1].host==56);
  for(size_t i=1;i<state.debug.GuestOpcodes.size();i++)
    assert(state.debug.GuestOpcodes[i-1].host<=state.debug.GuestOpcodes[i].host);
}
'''
    env=os.environ.copy()
    if compiler:=shutil.which('cl.exe'):
        command=[compiler,'/nologo','/std:c++20','/EHsc','/O2','/UNDEBUG'];msvc=True
    else:
        compiler=next((p for n in ('c++','g++','clang++') if (p:=shutil.which(n))),None)
        if compiler:
            command=[compiler,'-std=c++20','-O2','-UNDEBUG'];msvc=False
        else:


            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
            from tests.test_ps4_shader_mbcnt_execution import compiler_command
            command,env,msvc=compiler_command()
            command+=[ '/UNDEBUG' ] if msvc else ['-UNDEBUG']
    with tempfile.TemporaryDirectory(prefix='lsx4-jit-retry-') as folder:
        root=Path(folder);cpp=root/'retry.cpp';cpp.write_text(unit)
        exe=root/('retry.exe' if msvc else 'retry')
        compile_args=[*command,str(cpp),('/Fe:'+str(exe))] if msvc else [*command,str(cpp),'-o',str(exe)]
        completed=subprocess.run(compile_args,cwd=root,env=env,capture_output=True)
        if completed.returncode:
            print(completed.stdout.decode(errors='replace')[-2000:]);print(completed.stderr.decode(errors='replace')[-2000:])
            return 2
        completed=subprocess.run([str(exe)],cwd=root,capture_output=True,timeout=15)
        if completed.returncode:
            print('FEX JIT retry metadata regression FAILED: stale debug metadata survived a discarded code buffer')
            return 1
    print('FEX_JIT_RETRY_METADATA_EXECUTION_OK: incoming, far-branch retry, guard-page retry; metadata and relocation boundaries preserved; actual cache guard rejects v6/v8 and accepts v7')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
