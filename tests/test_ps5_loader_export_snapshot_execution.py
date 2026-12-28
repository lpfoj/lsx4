"""Production export snapshot, compared byte-for-byte with the old selection policy."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_android_ps5_terminal_exit_execution import method
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ExportSnapshot(unittest.TestCase):
    def test_provider_order_owned_data_and_scoped_duplicates_are_preserved(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        actual = method(source, 'LoaderBindingContext SnapshotLoaderContext(')
        control = actual.replace('SnapshotLoaderContext(', 'OldSnapshotLoaderContext(', 1)
        control = control.replace('if (exported_names.emplace(symbol.name).second)',
                                  'if (!std::ranges::any_of(context.exports, [&](const auto& old) {return old.name == symbol.name;}))')
        code = r'''
#include <algorithm>
#include <cstdint>
#include <mutex>
#include <string>
#include <unordered_set>
#include <vector>
#include <iostream>
#include <stdexcept>
struct Symbol {std::string name;std::uint64_t address=0,size=0;bool operator==(const Symbol&)const=default;};
struct LoaderBindingContext {std::uint64_t owner_handle=0;bool rebind_only=false,scoped_imports=false;std::vector<Symbol>exports,scoped_exports,scoped_data_exports;};
struct Image {std::vector<Symbol>exported_symbols;};struct Program{std::uint64_t owner;Image image;};
struct Runtime{std::mutex mutex;bool scoped_imports=false;void*hle_data=nullptr;std::vector<Program>programs;}g_runtime;
using Ps5StackCanary=std::uint64_t;
constexpr std::uint64_t Ps5StackGuardOffset=0,Ps5ProgramNamePointerOffset=16,Ps5LibcNeedFlagOffset=24,Ps5LibcInternalNeedFlagOffset=28;
bool ProgramBelongsToOwner(const Program&p,std::uint64_t owner){return p.owner==owner;}
namespace Lsx4::Ps5Desktop{bool AppendScopedRuntimeDataExport(std::vector<Symbol>&v,const Symbol&s){v.push_back(s);return true;}}
ACTUAL
CONTROL
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
void compare(){auto a=SnapshotLoaderContext(7,true),b=OldSnapshotLoaderContext(7,true);require(a.exports==b.exports,"provider order/value changed");require(a.scoped_exports==b.scoped_exports,"scoped provider lost");require(a.scoped_data_exports==b.scoped_data_exports,"runtime data lost");require(a.rebind_only&&a.owner_handle==7,"context changed");}
int main(){try{
 for(bool scoped:{false,true})for(bool hle:{false,true}){
  g_runtime.scoped_imports=scoped;g_runtime.hle_data=hle?reinterpret_cast<void*>(4096):nullptr;
  g_runtime.programs={{8,{{{"ignored",99,9}}}},{7,{{{"a",1,2},{"f7uOxY9mM1U",777,3},{"a",8,9},{"",10,11}}}},{7,{{{"b",2,3},{"a",4,5},{"",12,13}}}}};
  compare();auto result=SnapshotLoaderContext(7,false);require(!result.rebind_only,"rebind flag changed");
 }
 g_runtime.scoped_imports=true;g_runtime.hle_data=nullptr;g_runtime.programs.clear();
 Program p{7,{}};for(std::uint64_t i=0;i<50000;++i)p.image.exported_symbols.push_back({"long-owned-symbol-"+std::to_string(i),i,8});
 g_runtime.programs.push_back(p);g_runtime.programs.push_back(p);
 auto r=SnapshotLoaderContext(7,true);require(r.exports==p.image.exported_symbols,"large provider order changed");require(r.scoped_exports.size()==100000,"large scoped duplicates lost");
 std::cout<<"PASS first provider, runtime data, owners, empty names, scoped duplicates, 100000 exports\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('ACTUAL', actual).replace('CONTROL', control)
        with tempfile.TemporaryDirectory(prefix='lsx4-export-snapshot-') as raw:
            path = Path(raw)
            cpp, exe = path / 'test.cpp', path / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            command, env, msvc = compiler_command()
            args = command + [str(cpp), '/Fe:' + str(exe), '/Fo:' + str(path / 'test.obj')] if msvc else command + [str(cpp), '-o', str(exe)]
            result = subprocess.run(args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
