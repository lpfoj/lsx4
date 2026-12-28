"""Execute production module lookup against real filesystem identities."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

PREAMBLE = r'''
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>
using u32 = std::uint32_t;
struct Module { std::filesystem::path file; };
#define __ANDROID__ 1
struct Lookup {
    std::vector<std::unique_ptr<Module>> m_modules;
    /*PRODUCTION_LOOKUP*/
};
void require(bool value, const char* text) { if (!value) throw std::runtime_error(text); }
int main() {
  try {
    namespace fs = std::filesystem;
    const auto root = fs::current_path();
    const auto original = root / "original.prx";
    const auto alias = root / "alias.prx";
    const auto copy = root / "separate-copy.prx";
    std::ofstream(original) << "same module bytes";
    std::ofstream(copy) << "same module bytes";
    fs::create_hard_link(original, alias);
    Lookup lookup;
    lookup.m_modules.push_back(std::make_unique<Module>(Module{original}));
    require(lookup.FindByName(original)==0,"exact path");
    require(lookup.FindByName(root/"."/"original.prx")==0,"lexical alias");
    require(lookup.FindByName(alias)==0,"same inode must not load twice");
    require(lookup.FindByName(copy)==u32(-1),"identical bytes in another file remain distinct");
    require(lookup.FindByName(root/"missing.prx")==u32(-1),"missing path is not equivalent");
    // On a case-sensitive host these are different files, never merge by folding names.
    const auto upper=root/"CASE.prx", lower=root/"case.prx";
    std::ofstream(upper) << "upper";
    std::ofstream(lower) << "lower";
    std::error_code ec;
    const bool same_case_file=fs::equivalent(upper,lower,ec);
    lookup.m_modules.push_back(std::make_unique<Module>(Module{upper}));
    require(lookup.FindByName(lower)==(same_case_file ? 1u : u32(-1)),"host case identity respected");
    fs::remove(original);
    require(lookup.FindByName(root/"never-existed.prx")==u32(-1),"stat errors cannot alias");
    std::cout << "module filesystem identity checks passed\n";
    return 0;
  } catch(const std::exception& error) { std::cerr << error.what() << '\n'; return 1; }
}
'''

class ModuleFileIdentityExecutionTests(unittest.TestCase):
    def test_actual_lookup_uses_file_identity_without_folding_distinct_names(self):
        text=(ROOT/'funnel-arm/src/core/linker.h').read_text(encoding='utf-8')
        body=text[text.index('    u32 FindByName('):text.index('    u32 MaxTlsIndex(')]
        source=PREAMBLE.replace('/*PRODUCTION_LOOKUP*/',body)
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-module-file-identity-') as tmp:
            path=Path(tmp); cpp=path/'identity.cpp'; binary=path/('identity.exe' if os.name=='nt' else 'identity')
            cpp.write_text(source,encoding='utf-8')
            flags=[str(cpp),f'/Fe:{binary}'] if msvc else [str(cpp),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            result=subprocess.run([str(binary)],cwd=tmp,env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
            self.assertIn('identity checks passed',result.stdout)

if __name__=='__main__':
    unittest.main()
