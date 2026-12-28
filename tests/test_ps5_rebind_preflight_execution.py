"""Execute PS5 family-rebind preflight with deterministic resolver/OS doubles.

No OS-transaction guarantee is inferred: injected mprotect failure must report
MappingStateUnsafe, retaining partial bytes rather than pretending rollback.
Resolution, range and width failures must precede any guest write/protection call.
"""
from pathlib import Path
import re
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.cpp"
HEADER = ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h"


class Ps5RebindPreflight(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_family_preflight_is_nonmutating_until_every_image_validates(self):
        text = SOURCE.read_text(encoding="utf-8")
        names = (
            "bool AddFits(", "std::uint64_t AlignDown(", "bool AlignUp(",
            "int NativeProtection(", "std::size_t RelocationWriteSize(",
            "bool WriteRelocationValue(",
            "int BindLoaderImport(",
            "bool EncodeTlsImport(", "int BindTlsImport(",
        )
        pieces = [execution.block(text, name) for name in names]
        pieces.extend(execution.block(text, name) + ";" for name in (
            "struct PreparedImportPatch", "struct PreparedImportImage"))
        pieces.extend(execution.block(text, name) for name in (
            "bool PrepareNextGenImports(", "ImportRebindOutcome RebindNextGenImportFamilyDetailed(",
            "bool RebindNextGenImportFamily(",
            "bool RebindNextGenImports("))
        constants = "\n".join(re.findall(
            r"constexpr std::uint32_t Reloc\w+ = \d+;", text))
        self.execute(r'''
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
#include <span>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>
#include "HEADER"
constexpr int PROT_NONE=0, PROT_READ=1, PROT_WRITE=2, PROT_EXEC=4;
constexpr int _SC_PAGESIZE=30;
static int protect_calls=0;
static int fail_protect_call=0;
static long page_size=4096;
static std::vector<int> protection_trace;
long sysconf(int) { return page_size; }
int mprotect(void*,size_t,int protection) {
 ++protect_calls;protection_trace.push_back(protection);
 return protect_calls==fail_protect_call?-1:0;
}
namespace Funnel::Ps5Desktop {
''' .replace("HEADER", HEADER.as_posix()) + constants + '\n' + '\n'.join(pieces) + r'''
}
using namespace Funnel::Ps5Desktop;
struct Answer { int status; uint64_t value; uint64_t size{}; };
std::unordered_map<std::string,Answer> answers;
int Resolve(void*,const char* name,uint32_t flags,uint64_t* value,uint64_t* size) {
 assert(flags & LoaderImportRebind);
 auto found=answers.find(name);
 if(found==answers.end()) return LoaderBindError;
 *value=found->second.value; *size=found->second.size;
 return found->second.status;
}
struct Fixture {
 alignas(4096) std::array<uint8_t,4096> bytes;
 LoadedImage image;
 Fixture() {
  bytes.fill(0xa5);
  image.registered_ranges.push_back({reinterpret_cast<uint64_t>(bytes.data()),
                                    bytes.size(),LoaderRead|LoaderExecute});
 }
 uint64_t address(size_t offset=0) const {
  return reinterpret_cast<uint64_t>(bytes.data()+offset);
 }
 void add(std::string name,size_t offset=0,uint32_t type=Reloc64,int64_t addend=0) {
  ImportedRelocation relocation{};
  relocation.name=std::move(name); relocation.patch=address(offset);
  relocation.flags=LoaderImportFunction; relocation.type=type; relocation.addend=addend;
  image.deferred_imports.push_back(std::move(relocation));
 }
 void pristine() const { for(auto b:bytes) assert(b==0xa5); }
};
template<class T> T read(const Fixture& f,size_t offset=0) {
 T value;std::memcpy(&value,f.bytes.data()+offset,sizeof(value));return value;
}
int main() {
 LoaderHost host{};host.bind_import=&Resolve;
 std::string error;
 answers={{"deferred",{LoaderBindDeferred,0}}, {"valid",{LoaderBindResolved,0x123400,32}},
          {"fail",{LoaderBindError,0}}, {"wide",{LoaderBindResolved,0x100000000ull}}};
 // Distinguish clean semantic failure from every unsafe OS commit failure.
 {
  Fixture a,b;a.add("valid");b.add("fail");
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(RebindNextGenImportFamilyDetailed(host,family,error)==ImportRebindOutcome::CleanFailure);
  a.pristine();b.pristine();assert(protect_calls==0);
 }
 for(int failure:{1,2,3,4}) { // first/late unlock and first/late restore
  Fixture a,b;a.add("valid");a.add("deferred",8);b.add("valid");
  std::array<LoadedImage*,2> family{&a.image,&b.image};
  protect_calls=0;fail_protect_call=failure;
  assert(RebindNextGenImportFamilyDetailed(host,family,error)==ImportRebindOutcome::MappingStateUnsafe);
  assert(protect_calls==failure);
  assert(read<uint64_t>(a)==(failure>=2?0x123400:0xa5a5a5a5a5a5a5a5ull));
  assert(read<uint64_t>(b)==(failure>=4?0x123400:0xa5a5a5a5a5a5a5a5ull));
  assert(a.image.deferred_imports.size()==2 && a.image.deferred_imports[0].name=="valid");
  assert(a.image.deferred_imports[1].name=="deferred");
  assert(b.image.deferred_imports.size()==1 && b.image.deferred_imports[0].name=="valid");
  assert(error.find(failure%2?"cannot unlock":"cannot restore")!=std::string::npos);
 }
 fail_protect_call=0;
 {
  Fixture a,b;a.add("valid");a.add("deferred",8);b.add("valid");
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(RebindNextGenImportFamilyDetailed(host,family,error)==ImportRebindOutcome::Success);
  assert(protect_calls==4 && read<uint64_t>(a)==0x123400 && read<uint64_t>(b)==0x123400);
  assert(a.image.deferred_imports.size()==1 && a.image.deferred_imports[0].name=="deferred");
  assert(b.image.deferred_imports.empty());
 }
 // A deferred entry is copied, not moved out before a later error is known.
 {
  Fixture a;a.add("deferred");a.add("fail",8);
  protect_calls=0;
  assert(!RebindNextGenImports(host,a.image,error));
  a.pristine();assert(protect_calls==0);
  assert(a.image.deferred_imports.size()==2);
  assert(a.image.deferred_imports[0].name=="deferred");
  assert(a.image.deferred_imports[1].name=="fail");
 }
 // Failure in image two must not patch a successfully resolved image one.
 {
  Fixture a,b;a.add("valid");b.add("fail");
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
  assert(a.image.deferred_imports.size()==1 && a.image.deferred_imports[0].name=="valid");
 }
 // Resolved value that cannot fit unsigned32 is rejected during preparation.
 {
  Fixture a,b;a.add("valid");b.add("wide",0,RelocUnsigned32);
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
  assert(b.image.deferred_imports[0].name=="wide");
 }
 // An unmapped or partially covered second patch also leaves the whole family intact.
 {
  Fixture a,b;a.add("valid");b.add("valid",4092);
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
  b.image.deferred_imports[0].patch=b.address()+8192;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
 }
 // Signed PC-relative overflow is preflighted using the original guest patch PC.
 {
  Fixture a,b;a.add("valid");b.add("far",0,RelocPc32);
  answers["far"]={LoaderBindResolved,b.address()+0x80000000ull};
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
  answers["far"]={LoaderBindResolved,b.address()-0x80000001ull};
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
 }
 // Address/page-end overflow is rejected without dereferencing the fake patch.
 {
  Fixture a,b;a.add("valid");b.add("valid");
  b.image.deferred_imports[0].patch=UINT64_MAX-7;
  b.image.registered_ranges={{UINT64_MAX-7,8,LoaderRead}};
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;
  assert(!RebindNextGenImportFamily(host,family,error));
  a.pristine();b.pristine();assert(protect_calls==0);
 }
 // Successful prepare commits selected entries, keeps unresolved entries and
 // applies symbol-size/addend/PC-relative arithmetic at the original location.
 {
  Fixture a,b;a.add("deferred");a.add("valid",8,Reloc64,7);
  a.add("valid",16,RelocSize32,5);a.add("valid",24,RelocGlobDat,123);
  b.add("relative",0,RelocPc32,-3);
  answers["relative"]={LoaderBindResolved,b.address()+103};
  std::array<LoadedImage*,2> family{&a.image,&b.image};protect_calls=0;protection_trace.clear();
  assert(RebindNextGenImportFamily(host,family,error));
  assert(protect_calls==8);
  for(size_t i=0;i<protection_trace.size();i+=2) {
   assert(protection_trace[i]==(PROT_READ|PROT_WRITE));
   assert(protection_trace[i+1]==(PROT_READ|PROT_EXEC));
  }
  assert(read<uint64_t>(a)==0xa5a5a5a5a5a5a5a5ull);
  assert(read<uint64_t>(a,8)==0x123407);
  assert(read<uint32_t>(a,16)==37);
  assert(read<uint64_t>(a,24)==0x123400); // GLOB_DAT ignores addend
  assert(read<int32_t>(b)==100);
  assert(a.image.deferred_imports.size()==1 && a.image.deferred_imports[0].name=="deferred");
  assert(b.image.deferred_imports.empty());
  for(size_t i=32;i<a.bytes.size();++i) assert(a.bytes[i]==0xa5);
  for(size_t i=4;i<b.bytes.size();++i) assert(b.bytes[i]==0xa5);
 }
 // The existing single-image API remains functional, including signed limits.
 for(int64_t delta: {INT64_C(2147483647),INT64_C(-2147483648)}) {
  Fixture a;a.add("edge",0,RelocPc32);
  answers["edge"]={LoaderBindResolved,a.address()+static_cast<uint64_t>(delta)};
  protect_calls=0;assert(RebindNextGenImports(host,a.image,error));
  assert(read<int32_t>(a)==delta && a.image.deferred_imports.empty());
 }
 // Invalid host page geometry is rejected before any memory protection/write.
 {
  Fixture a;a.add("valid");protect_calls=0;page_size=3000;
  assert(!RebindNextGenImports(host,a.image,error));a.pristine();assert(protect_calls==0);
  page_size=4096;
 }
 // Empty families/images remain legal without a resolver; null image and missing
 // resolver for a nonempty image are errors and cannot mutate preceding images.
 {
  LoaderHost no_resolver{};Fixture empty,a;a.add("valid");protect_calls=0;
  assert(RebindNextGenImportFamily(no_resolver,{},error));
  assert(RebindNextGenImports(no_resolver,empty.image,error));
  assert(!RebindNextGenImports(no_resolver,a.image,error));a.pristine();
  std::array<LoadedImage*,2> family{&a.image,nullptr};
  assert(!RebindNextGenImportFamily(host,family,error));a.pristine();assert(protect_calls==0);
  assert(a.image.deferred_imports[0].name=="valid");
 }
}
''')


if __name__ == "__main__":
    unittest.main()
