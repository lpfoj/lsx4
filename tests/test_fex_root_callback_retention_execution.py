"""Execute actual root callback ownership and complete-generation reclamation.

Counter transitions are deterministic inputs, not an ARM/signal emulator.
The production callback scope/eligibility and core method bodies are compiled.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]
MODEL='\n#include <algorithm>\n#include <atomic>\n#include <cassert>\n#include <cstdint>\n#include <cstdio>\n#include <memory>\n#include <stdexcept>\n#include <vector>\nnamespace fextl { using std::shared_ptr; }\nstruct CodeBuffer { unsigned generation; static inline unsigned live=0; CodeBuffer(unsigned g):generation(g){++live;} ~CodeBuffer(){--live;} };\nstruct Frame{uint32_t SignalHandlerRefCounter=0;};struct Thread{Frame*CurrentFrame;};\nstruct Owner {\n Thread*ThreadState;uint32_t RootCallbackRetentionFloor{};\n std::vector<std::shared_ptr<CodeBuffer>>SignalHandlerCodeBuffers;\n bool BeginRootCallbackRetentionScope() noexcept BEGIN\n void EndRootCallbackRetentionScope() noexcept END\n void RegisterForSignalHandler(std::shared_ptr<CodeBuffer> CodeBuffer) REGISTER\n};\nstruct Manager {\n std::vector<std::vector<std::shared_ptr<CodeBuffer>>>RetiredGenerations;\n std::vector<std::shared_ptr<CodeBuffer>>current;\n std::atomic<uint64_t>TelemetryRetiredGenerations{},TelemetryRetiredSegments{};\n void PruneRetiredGenerations() PRUNE\n void Next(unsigned g,Owner&o){\n  if(!current.empty()){o.RegisterForSignalHandler(current.back());RetiredGenerations.emplace_back(std::move(current));}\n  current={std::make_shared<CodeBuffer>(g),std::make_shared<CodeBuffer>(g)};PruneRetiredGenerations();\n }\n};\nnamespace FEXCore::CPU { using CPUBackend=Owner; }\nSCOPE\nusing Scope=RootCallbackRetentionScope;\nstruct BackendPointer {Owner* value;Owner*get(){return value;}};\nstruct BridgeThread {BackendPointer CPUBackend;};struct Record {BridgeThread*thread;};\nstruct Binding {unsigned thunk_depth;};static Binding g_thread_binding{};\nbool ActualRootEligibility(Owner& core,bool owns_activity,unsigned depth) {\n BridgeThread thread{{&core}};Record recordValue{&thread};auto*record=&recordValue;\n g_thread_binding.thunk_depth=depth;\n RootCallbackRetentionScope ROOT_INITIALIZER\n return root_retention.owned;\n}\nint main(){\n {Frame f;Thread t{&f};Owner o{&t};\n  assert(ActualRootEligibility(o,true,0));assert(o.RootCallbackRetentionFloor==0);\n  assert(!ActualRootEligibility(o,false,0));assert(!ActualRootEligibility(o,true,1));\n  assert(!ActualRootEligibility(o,true,2));assert(o.RootCallbackRetentionFloor==0);\n }\n // Root callback: real counter remains1 for its entire lifetime but no suspended JIT caller.\n {Frame f;Thread t{&f};Owner o{&t};Manager m;\n  {Scope root{&o,true};assert(root.owned);assert(f.SignalHandlerRefCounter==0);\n   m.Next(1,o); // pre-dispatch window has no guest JIT caller\n   ++f.SignalHandlerRefCounter;\n   for(unsigned i=2;i<=42;++i)m.Next(i,o);\n   assert(CodeBuffer::live==2);assert(m.RetiredGenerations.empty());\n   assert(f.SignalHandlerRefCounter==1);\n   // Ineligible nested scope cannot lower/clear its parent\'s floor.\n   {Scope nested{&o,false};assert(!nested.owned);assert(o.RootCallbackRetentionFloor==1);}\n   {Scope malformedNested{&o,true};assert(!malformedNested.owned);}\n   assert(o.RootCallbackRetentionFloor==1);\n   // Real nested callback/signal1 suspends generation42; nested2 suspends43.\n   ++f.SignalHandlerRefCounter;m.Next(43,o);assert(CodeBuffer::live==4);\n   ++f.SignalHandlerRefCounter;m.Next(44,o);assert(CodeBuffer::live==6);\n   --f.SignalHandlerRefCounter;m.Next(45,o);assert(CodeBuffer::live==8);\n   assert(m.RetiredGenerations[0][0]->generation==42);\n   // Return from both nested frames; old plain-FEX reclamation conditions now apply.\n   --f.SignalHandlerRefCounter;m.Next(46,o);assert(CodeBuffer::live==2);\n   // Host ThreadStop resume does not CALLBACKRET/re-enter: counter and root scope survive.\n   assert(f.SignalHandlerRefCounter==1 && o.RootCallbackRetentionFloor==1);\n   m.Next(47,o);assert(CodeBuffer::live==2);\n   --f.SignalHandlerRefCounter; // actual CALLBACKRET balances the original reference\n   m.Next(48,o);assert(CodeBuffer::live==2); // post-return host window has no JIT caller\n  }assert(o.RootCallbackRetentionFloor==0 && f.SignalHandlerRefCounter==0);\n }assert(CodeBuffer::live==0);\n // Native/reentrant call with a real existing counter is never admitted as a root.\n {Frame f{1};Thread t{&f};Owner o{&t};Manager m;Scope denied{&o,true};assert(!denied.owned);\n  m.Next(1,o);m.Next(2,o);assert(CodeBuffer::live==4);assert(o.RootCallbackRetentionFloor==0);\n }assert(CodeBuffer::live==0);\n // Terminal/failed resumes and C++ unwinding always revoke only the owned floor.\n for(int outcome=0;outcome<3;++outcome){Frame f;Thread t{&f};Owner o{&t};\n  try{Scope root{&o,true};assert(root.owned);f.SignalHandlerRefCounter=1;\n   if(outcome==0)f.SignalHandlerRefCounter=0; // existing terminal-frame unwind\n   if(outcome==2)throw std::runtime_error("test");\n  }catch(const std::runtime_error&){}\n  assert(o.RootCallbackRetentionFloor==0);\n  if(outcome!=0)assert(f.SignalHandlerRefCounter==1); // never manually conceal an unbalanced frame\n }\n {Frame f;Thread t{&f};Owner recreated{&t};assert(recreated.RootCallbackRetentionFloor==0);}\n puts("PASS root42generations bounded; nesteddepth2/3 preserved; pre/post windows; resume; denied nested scopes; terminal/error unwind; recreated context");\n}\n'

def body(text,signature):
    start=text.index('{',text.index(signature));end=start+1;depth=1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]

def run_execution(root):
    core=(root/'build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.cpp').read_text()
    manager=(root/'build/l65/fex-source/FEXCore/Source/Interface/Core/SharedCodeBufferManager.cpp').read_text()
    bridge=(root/'build/l65/adapter-source/src/fex_context_bridge.cpp').read_text()
    scope='struct RootCallbackRetentionScope '+body(bridge,'struct RootCallbackRetentionScope {')+';'
    initializer=re.search(r'root_retention\{.*?\};',bridge,re.S).group(0)
    source=MODEL
    for tag,sig in [('BEGIN','bool CPUBackend::BeginRootCallbackRetentionScope('),('END','void CPUBackend::EndRootCallbackRetentionScope('),('REGISTER','void CPUBackend::RegisterForSignalHandler(')]:
        source=source.replace(tag,body(core,sig))
    source=source.replace('PRUNE',body(manager,'void SharedCodeBufferManager::PruneRetiredGenerations(')).replace('SCOPE',scope).replace('ROOT_INITIALIZER',initializer)
    with tempfile.TemporaryDirectory(prefix='lsx4-root-retention-') as temp:
        temp=Path(temp);cpp=temp/'retention.cpp';exe=temp/'retention.exe';cpp.write_text(source)
        command,env,msvc=compiler_command()
        flags=[str(cpp),f'/Fe:{exe}',f'/Fo:{temp}/retention.obj'] if msvc else [str(cpp),'-o',str(exe)]
        result=subprocess.run(command+flags,cwd=temp,env=env,capture_output=True,text=True,timeout=60)
        if result.returncode:raise AssertionError(result.stdout+result.stderr)
        result=subprocess.run([str(exe)],cwd=temp,capture_output=True,text=True,timeout=30)
        if result.returncode:raise AssertionError(result.stdout+result.stderr)
        return result.stdout

class RootCallbackRetentionExecutionTests(unittest.TestCase):
    def test_root_nested_signal_and_scope_lifetime(self):
        self.assertIn('PASS root42generations bounded',run_execution(ROOT))


def run_export_link(root):
    """Real Android ELF shared-library boundary, including a hidden negative control."""
    import os
    ndk=Path(os.environ.get('ANDROID_NDK_HOME',Path.home()/'AppData/Local/Android/Sdk/ndk/29.0.14206865'))
    tools=ndk/'toolchains/llvm/prebuilt/windows-x86_64/bin'
    clang=tools/'clang++.exe'
    if not clang.exists():raise unittest.SkipTest('Android NDK clang is required for ELF export-link test')
    header=(root/'build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.h').read_text()
    core=(root/'build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.cpp').read_text()
    defs=(root/'build/l65/fex-source/FEXCore/include/FEXCore/Utils/CompilerDefs.h').read_text()
    macro=re.search(r'^#define FEX_DEFAULT_VISIBILITY .+$',defs,re.M).group(0)
    declarations=[]
    for name in ('BeginRootCallbackRetentionScope','EndRootCallbackRetentionScope'):
        declarations.append(re.search(r'^\s*[^\n;]*\b'+name+r'\(\) noexcept;',header,re.M).group(0).strip())
    prefix=macro+'\nnamespace FEXCore::CPU {\nstruct Frame{unsigned SignalHandlerRefCounter;};struct Thread{Frame*CurrentFrame;};\nstruct CPUBackend {Thread*ThreadState;unsigned RootCallbackRetentionFloor;\n'+'\n'.join(declarations)+'\n};\n'
    definitions='bool CPUBackend::BeginRootCallbackRetentionScope() noexcept '+body(core,'bool CPUBackend::BeginRootCallbackRetentionScope(')+'\nvoid CPUBackend::EndRootCallbackRetentionScope() noexcept '+body(core,'void CPUBackend::EndRootCallbackRetentionScope(')+'\n}\n'
    caller=prefix+'}\nextern "C" FEX_DEFAULT_VISIBILITY bool bridge_probe(FEXCore::CPU::CPUBackend* p){bool result=p->BeginRootCallbackRetentionScope();p->EndRootCallbackRetentionScope();return result;}\n'
    with tempfile.TemporaryDirectory(prefix='lsx4-root-export-') as temp:
        temp=Path(temp);c=temp/'core.cpp';b=temp/'bridge.cpp';c.write_text(prefix+definitions);b.write_text(caller)
        command=[str(clang),'--target=aarch64-linux-android26','-shared','-nostdlib','-fPIC','-fvisibility=hidden','-fno-exceptions','-fno-rtti','-Wl,--no-undefined']
        def build(args,expected=0):
            result=subprocess.run(command+args,cwd=temp,capture_output=True,text=True,timeout=60)
            if (result.returncode==0)!=(expected==0):raise AssertionError(result.stdout+result.stderr)
            return result
        build([str(c),'-Wl,-soname,libfloor.so','-o',str(temp/'libfloor.so')])
        build([str(b),'-L'+str(temp),'-lfloor','-o',str(temp/'libbridge.so')])
        symbols=subprocess.run([str(tools/'llvm-nm.exe'),'-D','--defined-only','--demangle',str(temp/'libfloor.so')],check=True,capture_output=True,text=True).stdout
        for name in ('BeginRootCallbackRetentionScope','EndRootCallbackRetentionScope'):
            if 'CPUBackend::'+name+'()' not in symbols:raise AssertionError('Missing dynamic export '+name)

        c.write_text((prefix+definitions).replace(macro,'#define FEX_DEFAULT_VISIBILITY __attribute__((visibility("hidden")))'))
        build([str(c),'-Wl,-soname,libhidden.so','-o',str(temp/'libhidden.so')])
        failure=build([str(b),'-L'+str(temp),'-lhidden','-o',str(temp/'librejected.so')],expected=1)
        for name in ('BeginRootCallbackRetentionScope','EndRootCallbackRetentionScope'):
            if name not in failure.stderr:raise AssertionError('Negative control did not reject '+name)
    return 'PASS Android shared-library exports and actual adapter-style link; hidden negative control rejected both methods'

class RootCallbackExportExecutionTests(unittest.TestCase):
    def test_android_shared_library_export_contract(self):
        self.assertIn('PASS Android shared-library exports',run_export_link(ROOT))

if __name__=='__main__':unittest.main()
