"""Real bounded title-header selection and activation environment restoration."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class FexMemoryTrial(unittest.TestCase):
    def test_scoped_profile_and_environment_restore(self):
        support.ExactSnapshotRetry().execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define __ANDROID__ 1
#include <cstdlib>
bool fail_environment{};
#ifdef _WIN32
int setenv(const char*n,const char*v,int){if(fail_environment)return -1;return _putenv_s(n,v);}
int unsetenv(const char*n){return _putenv_s(n,"");}
#endif
#include "''' + (ROOT/'src/executor/ps5_desktop/gen5_fex_memory_trial.h').as_posix() + r'''"
#include <cassert>
#include <fstream>
using namespace Lsx4::Ps5Desktop;
int main(){
 const char*n="LSX4_PS5_SCALAR_TSO_TRIAL";
 unsetenv(n);
 {Gen5FexMemoryTrialEnvironment e{true};assert(e.Ready()&&std::string(std::getenv(n))=="1");}
 assert(!std::getenv(n));setenv(n,"previous",1);
 {Gen5FexMemoryTrialEnvironment e{false};assert(e.Ready()&&std::string(std::getenv(n))=="0");}
 assert(std::string(std::getenv(n))=="previous");
#ifdef _WIN32
 fail_environment=true;
 {Gen5FexMemoryTrialEnvironment e{true};assert(!e.Ready()&&std::string(std::getenv(n))=="previous");}
 fail_environment=false;
#endif
 const auto root=std::filesystem::current_path();std::filesystem::create_directory(root/"runtime-config");
 const auto ini=root/"runtime-config/android-cpu-tuning-v1.ini";
 for(const auto*title:{"PPSA28997","global","PPSA28998","CUSA28997","PPSA289970","PPSA28997 other"}){
  {std::ofstream f{ini};f<<"# LSX4 Android CPU tuning v1\n# title_id="<<title<<"\npreset=4\n";}
  assert(Gen5FexSonsProfile(root)==(std::string(title)=="PPSA28997"));
 }
 {std::ofstream f{ini};f<<"# LSX4 Android CPU tuning v1\n# title_id=global\n# title_id=PPSA28997\n";}
 assert(!Gen5FexSonsProfile(root));
 {std::ofstream f{ini,std::ios::binary};f<<"# LSX4 Android CPU tuning v1\r\n# title_id=PPSA28997\r\npreset=4\r\n";}
 assert(Gen5FexSonsProfile(root));
}
''')


if __name__ == '__main__':
    unittest.main()
