"""Execute the production thunk key with provider/legacy identities."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5ScopedThunkIdentity(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_owner_nid_provider_and_version_form_thunk_key(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        binding = execution.block(runtime, "struct HleBinding {") + ";"
        function = execution.block(runtime, "std::uint64_t CreateHleStubLocked(")
        header = (ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h").as_posix()
        self.execute(r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <string_view>
#include <unordered_map>
#include "HEADER"
constexpr size_t Ps5HleSlabSize=4096, Ps5HleStubSize=64;
constexpr uint32_t LSX4_PS5_GUEST_READ=1, LSX4_PS5_GUEST_EXECUTE=4;
BINDING
uint8_t slab[Ps5HleSlabSize]{};
struct {
    std::unordered_map<uint64_t,HleBinding> hle_bindings;
    uint8_t* hle_slab=slab;
    size_t hle_slab_used{};
} g_runtime;
std::atomic<uint64_t> g_hle_binding_generation{};
uint64_t EnsureHleSlabLocked(){return reinterpret_cast<uint64_t>(slab);}
bool RegisterMappingLocked(uint64_t,size_t,uint32_t,const char*,bool){return true;}
FUNCTION
int main(){
    using Funnel::Ps5Desktop::LoaderSymbolScope;
    LoaderSymbolScope a{"module","library",0x0101,1};
    auto b=a; b.module="other";
    auto c=a; c.library="other";
    auto d=a; ++d.module_version;
    auto e=a; ++e.library_version;
    auto legacy=CreateHleStubLocked(1,"nid",0);
    assert(legacy && legacy==CreateHleStubLocked(1,"nid",0));
    auto first=CreateHleStubLocked(1,"nid",0,&a);
    assert(first!=legacy && first==CreateHleStubLocked(1,"nid",0,&a));
    auto used=g_runtime.hle_slab_used;
    auto generation=g_hle_binding_generation.load();
    assert(first==CreateHleStubLocked(1,"nid",0,&a));
    assert(used==g_runtime.hle_slab_used && generation==g_hle_binding_generation.load());
    for (const auto& other : {b,c,d,e}) {
        auto thunk=CreateHleStubLocked(1,"nid",0,&other);
        assert(thunk!=first && thunk!=legacy);
        assert(g_runtime.hle_bindings.at(thunk).scope==other);
    }
    assert(CreateHleStubLocked(2,"nid",0,&a)!=first);
    assert(CreateHleStubLocked(1,"otherNid",0,&a)!=first);
    assert(CreateHleStubLocked(1,"nid",0x1000,&a)==first);
    assert(g_runtime.hle_bindings.at(first).native_function==0x1000);
    assert(g_runtime.hle_bindings.at(legacy).native_function==0);
    assert(CreateHleStubLocked(1,"nid",0x2000)==legacy);
    assert(g_runtime.hle_bindings.at(first).native_function==0x1000);
    assert(g_runtime.hle_bindings.at(legacy).native_function==0x2000);
}
'''.replace("HEADER",header).replace("BINDING",binding).replace("FUNCTION",function))


if __name__ == "__main__":
    unittest.main()
