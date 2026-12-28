"""Execute optional PS5 provider-identity transport; no runtime opt-in implied."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.cpp"


class Ps5ScopedImports(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_metadata_scope_resolution_rebind_and_bounded_strings(self):
        text = LOADER.read_text(encoding="utf-8")
        constants = text.split("namespace {", 1)[1].split("#pragma pack", 1)[0]
        structs = "\n".join(execution.block(text, "struct " + name) + ";" for name in (
            "Symbol", "Rela", "DynamicEntry", "DynamicView",
            "PreparedImportPatch", "PreparedImportImage"))
        def function(signature):
            if signature == "void AppendExportAlias(":
                start = text.index(signature)
                body = text.index(") {", start) + 2

                return text[start:body] + execution.block(text[body:], "{")
            return execution.block(text, signature)
        functions = "\n".join(function(signature) for signature in (
            "bool AddFits(", "std::uint64_t AlignDown(", "bool AlignUp(",
            "int NativeProtection(", "bool AddressInImage(",
            "bool AddressInDynamicMetadata(", "bool AddressInLoaderData(",
            "bool ParseDynamic(", "bool ReadDynamicString(",
            "bool CollectNamedIdentities(", "bool CollectSymbolScopes(",
            "bool DecodeScopeId(", "bool ResolveSymbolScope(", "int BindLoaderImport(",
            "void AppendExportAlias(", "bool ResolveDefinedSymbolValue(",
            "bool ReadDynamicSymbol(", "bool ResolveSymbol(",
            "bool EncodeTlsImport(", "int BindTlsImport(",
            "bool ResolveTlsSymbolOffset(", "std::size_t RelocationWriteSize(",
            "bool WriteRelocationValue(", "bool ApplyRelaTable(",
            "bool PrepareNextGenImports(", "ImportRebindOutcome RebindNextGenImportFamilyDetailed(",
            "bool RebindNextGenImportFamily(",
            "bool RebindNextGenImports("))
        header = (ROOT / "funnel-arm/src/ps5_desktop/nextgen_loader.h").as_posix()
        self.execute(r'''
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstring>
#include <limits>
#include <span>
#include <string_view>
#include <vector>
#include "HEADER"
constexpr int PROT_NONE=0,PROT_READ=1,PROT_WRITE=2,PROT_EXEC=4,_SC_PAGESIZE=30;
int protect_calls=0;
long sysconf(int){return 4096;}
int mprotect(void*,size_t,int){++protect_calls;return 0;}
namespace Funnel::Ps5Desktop {
'''.replace("HEADER", header) + constants + structs + functions + r'''
}
using namespace Funnel::Ps5Desktop;
static int legacy_calls=0,scoped_calls=0,scoped_status=LoaderBindResolved;
static uint64_t scoped_value=0x1234;
static LoaderSymbolScope observed_scope;
static uint32_t observed_flags=0;
static LoaderTlsSymbol tls_provider{17,32,512,128,8};
static int tls_status=LoaderBindResolved;
int Tls(void*,const char* name,const LoaderSymbolScope* scope,uint32_t flags,LoaderTlsSymbol* out){
 assert(std::string_view(name)=="nid" && scope->module=="module" && scope->library=="library");
 assert(flags & LoaderImportTls);*out=tls_provider;return tls_status;
}
int Legacy(void*,const char* name,uint32_t,uint64_t* value,uint64_t* size){
 ++legacy_calls;assert(std::string_view(name)=="nid");*value=0x5678;*size=8;return LoaderBindResolved;
}
int Scoped(void*,const char* name,const LoaderSymbolScope* scope,uint32_t flags,
           uint64_t* value,uint64_t* size){
 ++scoped_calls;assert(std::string_view(name)=="nid");assert(scope);
 observed_scope=*scope;observed_flags=flags;*value=scoped_status==LoaderBindResolved?scoped_value:0;
 *size=8;return scoped_status;
}
std::string Encode(uint16_t id){
 constexpr char digits[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-";
 std::string result;do{result.insert(result.begin(),digits[id%64]);id/=64;}while(id);return result;
}
struct Fixture {
 alignas(4096) std::array<uint8_t,4096> bytes{};
 LoadedImage image;
 DynamicView dynamic;
 Fixture(){
  image.base=reinterpret_cast<uint64_t>(bytes.data());image.mapped_size=bytes.size();
  image.registered_ranges.push_back({image.base,bytes.size(),LoaderRead});
  dynamic.string_table=image.base;dynamic.string_size=128;
  dynamic.symbol_table=image.base+256;dynamic.symbol_table_size=2*sizeof(Symbol);
  put(1,"module");put(16,"library");put(32,"nid#C#B");
  auto* syms=reinterpret_cast<Symbol*>(dynamic.symbol_table);
  syms[1]={32,0x12,0,0,0,8};
 }
 void put(size_t offset,const char* text){std::memcpy(bytes.data()+offset,text,std::strlen(text)+1);}
 void metadata(uint16_t module_id=1,uint16_t library_id=2){
  dynamic.import_modules={(uint64_t(module_id)<<48)|(uint64_t(0x1234)<<32)|1};
  dynamic.import_libraries={(uint64_t(library_id)<<48)|(uint64_t(0xabcd)<<32)|16};
  dynamic.export_modules=dynamic.import_modules;dynamic.export_libraries=dynamic.import_libraries;
 }
};
int main(){
 std::string error;
 // Every possible local16-bit ID round-trips; malformed/overflow stays rejected.
 uint16_t decoded=0;
 for(uint32_t id=0;id<=65535;++id){assert(DecodeScopeId(Encode(uint16_t(id)),decoded));assert(decoded==id);}
 for(auto bad:{"","AA","AB","AAAA","QAA","---","A=","A/","A#"," "})
  assert(!DecodeScopeId(bad,decoded));
 assert(DecodeScopeId("+",decoded)&&decoded==62);
 assert(DecodeScopeId("-",decoded)&&decoded==63);
 // Old/new SCE tags feed identical module/library raw bit layouts.
 static_assert(DtSceNeededModule==0x6100000f && DtSceNeededModule1==0x61000045);
 static_assert(DtSceModuleInfo==0x6100000d && DtSceModuleInfo1==0x61000043);
 static_assert(DtSceImportLibrary==0x61000015 && DtSceImportLibrary1==0x61000049);
 static_assert(DtSceExportLibrary==0x61000013 && DtSceExportLibrary1==0x61000047);
 for(bool newer:{false,true}){
  Fixture f;DynamicView d{};
  uint64_t module=(uint64_t(65535)<<48)|(uint64_t(0x1234)<<32)|1;
  uint64_t library=(uint64_t(64)<<48)|(uint64_t(0xabcd)<<32)|16;
  std::array<DynamicEntry,7> entries{{
   {DtSceStringTable,0},{DtSceStringSize,128},
   {newer?DtSceNeededModule1:DtSceNeededModule,module},
   {newer?DtSceModuleInfo1:DtSceModuleInfo,module},
   {newer?DtSceImportLibrary1:DtSceImportLibrary,library},
   {newer?DtSceExportLibrary1:DtSceExportLibrary,library},{DtNull,0}}};
  std::span<const uint8_t> raw{reinterpret_cast<const uint8_t*>(entries.data()),sizeof(entries)};
  assert(ParseDynamic(f.image,raw,f.bytes,d,error));
  assert(CollectSymbolScopes(f.image,d,error));
  assert(f.image.import_modules[0].id==65535 && f.image.import_modules[0].version==0x1234);
  assert(f.image.import_libraries[0].id==64 && f.image.import_libraries[0].version==0xabcd);
  assert(f.image.export_modules[0].name=="module" && f.image.export_libraries[0].name=="library");
 }
 Fixture f;f.metadata();assert(CollectSymbolScopes(f.image,f.dynamic,error));
 LoaderSymbolScope scope;
 assert(ResolveSymbolScope(f.image,"nid#C#B",true,scope,error));
 assert(scope.module=="module" && scope.library=="library");
 assert(scope.module_version==0x1234 && scope.library_version==0xabcd);
 // Same canonical provider, distinct IDs local to a second ELF.
 Fixture other;other.metadata(65,4096);assert(CollectSymbolScopes(other.image,other.dynamic,error));
 LoaderSymbolScope other_scope;
 assert(ResolveSymbolScope(other.image,"nid#BAA#BB",true,other_scope,error));assert(other_scope==scope);
 for(auto bad:{"nid#C#D","nid#D#B","nid#C","nid##B","nid#C#","#C#B","nid#C#B#A"})
  assert(!ResolveSymbolScope(f.image,bad,true,other_scope,error));
 assert(ResolveSymbolScope(f.image,"nid",true,other_scope,error)&&other_scope.module.empty());
 // Conflicting duplicateID is not accepted; equal duplicates are benign.
 auto records=f.dynamic.import_modules;records.push_back(records[0]);
 std::vector<LoaderNamedIdentity> ids;
 assert(CollectNamedIdentities(f.image,f.dynamic,records,ids,error)&&ids.size()==1);
 records.push_back((uint64_t(1)<<48)|(uint64_t(0x1234)<<32)|16);
 assert(!CollectNamedIdentities(f.image,f.dynamic,records,ids,error));
 // Bare NID aliases can coexist when their provider scope differs.
 AppendExportAlias(f.image,"nid",0x1111,8,scope);
 auto different=scope;different.module="other";
 AppendExportAlias(f.image,"nid",0x2222,8,different);
 AppendExportAlias(f.image,"nid",0x1111,8,scope);
 assert(f.image.exported_symbols.size()==2);
 assert(f.image.exported_symbols[1].address==0x2222);
 // Real relocation path publishes resolved scope and preserves it for rebinding.
 LoaderHost host{};host.bind_import=&Legacy;host.bind_scoped_import=&Scoped;
 auto* rela=reinterpret_cast<Rela*>(f.bytes.data()+512);
 *rela={1024,(uint64_t(1)<<32)|Reloc64,7};scoped_status=LoaderBindDeferred;
 assert(ApplyRelaTable(f.image,f.dynamic,host,reinterpret_cast<uint64_t>(rela),sizeof(Rela),error));
 assert(scoped_calls==1 && legacy_calls==0 && observed_scope==scope);
 assert(!(observed_flags&LoaderImportRebind));
 assert(f.image.deferred_imports.size()==1 && f.image.deferred_imports[0].scope==scope);
 // Rebind uses canonical names captured at load, not whatever IDs exist later.
 f.image.import_modules.clear();f.image.import_libraries.clear();
 scoped_status=LoaderBindResolved;
 assert(RebindNextGenImports(host,f.image,error));
 assert(scoped_calls==2 && legacy_calls==0 && observed_scope==scope);
 assert(observed_flags&LoaderImportRebind);assert(f.image.deferred_imports.empty());
 uint64_t patched=0;std::memcpy(&patched,f.bytes.data()+1024,8);assert(patched==0x123b);
 // Established scope can never fall back to name-only HLE, including scoped miss.
 uint64_t value=0,size=0;host.bind_scoped_import=nullptr;
 assert(BindLoaderImport(host,"nid",scope,0,&value,&size)==LoaderBindError&&legacy_calls==0);
 host.bind_scoped_import=&Scoped;scoped_status=LoaderBindDeferred;
 assert(BindLoaderImport(host,"nid",scope,0,&value,&size)==LoaderBindDeferred&&legacy_calls==0);
 scoped_status=LoaderBindError;
 assert(BindLoaderImport(host,"nid",scope,0,&value,&size)==LoaderBindError&&legacy_calls==0);
 // Metadata-free input keeps its existing stripped-NID legacy behavior.
 Fixture legacy;host.bind_scoped_import=nullptr;std::string name;uint32_t flags;bool deferred;
 assert(ResolveSymbol(legacy.image,legacy.dynamic,host,1,value,size,name,flags,deferred,error));
 assert(legacy_calls==1&&name=="nid"&&value==0x5678&&!deferred);
 LoaderHost no_callbacks{};
 assert(ResolveSymbol(legacy.image,legacy.dynamic,no_callbacks,1,value,size,name,flags,deferred,error));
 assert(name=="nid"&&value==0&&deferred&&legacy_calls==1);
 // External TLS carries the provider's ID and offset, not this consumer's TLS.
 for(auto type:{RelocDtpMod64,RelocDtpOff64,RelocTpOff64}) {
  for(bool weak:{false,true}) {
   Fixture tls;tls.metadata();assert(CollectSymbolScopes(tls.image,tls.dynamic,error));
   tls.image.tls_memory_size=128;tls.image.tls_module_id=9;tls.image.tls_static_offset=256;
   auto* sym=reinterpret_cast<Symbol*>(tls.dynamic.symbol_table)+1;
   sym->info=(weak?0x20:0x10)|SymbolTypeTls;sym->section=0;sym->value=0;
   auto* tr=reinterpret_cast<Rela*>(tls.bytes.data()+512);
   *tr={1024,(uint64_t(1)<<32)|type,7};
   uint64_t sentinel=0xdeadbeef;std::memcpy(tls.bytes.data()+1024,&sentinel,8);
   host.bind_scoped_import=&Scoped;
   host.bind_tls_import=nullptr;
   assert(ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);assert(patched==0);
   assert(tls.image.deferred_imports.size()==1);
   host.bind_tls_import=&Tls;tls_status=LoaderBindDeferred;
   auto protects_before=protect_calls;
   assert(RebindNextGenImports(host,tls.image,error));
   assert(tls.image.deferred_imports.size()==1 && protect_calls==protects_before);
   tls_status=LoaderBindResolved;tls_provider.offset=128;
   assert(!RebindNextGenImports(host,tls.image,error));
   assert(tls.image.deferred_imports.size()==1 && protect_calls==protects_before);
   std::memcpy(&patched,tls.bytes.data()+1024,8);assert(patched==0);
   tls_provider.offset=32;tls_status=LoaderBindError;
   assert(!RebindNextGenImports(host,tls.image,error));
   assert(tls.image.deferred_imports.size()==1 && protect_calls==protects_before);
   tls_status=LoaderBindResolved;
   assert(RebindNextGenImports(host,tls.image,error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);
   assert(patched==(type==RelocDtpMod64?17:type==RelocDtpOff64?39:uint64_t(39)-512));
   assert(tls.image.deferred_imports.empty());
   // Direct resolution also works without any PT_TLS in the consumer image.
   tls.image.tls_memory_size=0;
   assert(ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);
   assert(patched==(type==RelocDtpMod64?17:type==RelocDtpOff64?39:uint64_t(39)-512));
   tls.image.tls_memory_size=128;
   // Bad provider metadata and explicit error do not modify the slot, even weak.
   tls_provider.offset=128;
   assert(!ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   uint64_t unchanged;std::memcpy(&unchanged,tls.bytes.data()+1024,8);assert(unchanged==patched);
   tls_provider.offset=32;tls_status=LoaderBindError;
   assert(!ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   tls_status=LoaderBindResolved;
   // Existing default0 semantics are intentionally unchanged.
   host.bind_scoped_import=nullptr;
   assert(ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);
   assert(patched==(type==RelocDtpMod64?9:type==RelocDtpOff64?7:uint64_t(7)-256));
   // A locally defined TLS symbol uses this image, including under opt-in.
   host.bind_scoped_import=&Scoped;sym->section=1;sym->value=32;
   assert(ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);
   assert(patched==(type==RelocDtpMod64?9:type==RelocDtpOff64?39:uint64_t(39)-256));
   // Symbol zero identifies the current TLS module, not an imported provider.
   tr->info=type;
   assert(ApplyRelaTable(tls.image,tls.dynamic,host,reinterpret_cast<uint64_t>(tr),sizeof(Rela),error));
   std::memcpy(&patched,tls.bytes.data()+1024,8);
   assert(patched==(type==RelocDtpMod64?9:type==RelocDtpOff64?7:uint64_t(7)-256));
  }
 }
 // Export descriptors survive aliases and distinguish provider TLS coordinates.
 Fixture exported;exported.image.tls_module_id=17;exported.image.tls_memory_size=128;
 exported.image.tls_static_offset=512;
 LoaderSymbolScope provider_scope{"module","library",0x1234,0xabcd};
 AppendExportAlias(exported.image,"tls",exported.image.base+32,8,provider_scope,LoaderImportTls);
 assert(exported.image.exported_symbols[0].tls==tls_provider);
 // Offset zero is valid; negative addends encode two's-complement displacement.
 auto zero_tls=tls_provider;zero_tls.offset=0;uint64_t encoded{};
 assert(EncodeTlsImport(zero_tls,RelocDtpOff64,0,encoded,error)&&encoded==0);
 assert(EncodeTlsImport(zero_tls,RelocTpOff64,-8,encoded,error)&&encoded==uint64_t(-520));
 for(auto field:{0,1,2,3}) {
  auto bad=tls_provider;
  if(field==0)bad.module_id=0;
  if(field==1)bad.static_offset=64;
  if(field==2)bad.symbol_size=97;
  if(field==3)bad.static_offset=UINT64_MAX;
  assert(!EncodeTlsImport(bad,RelocDtpOff64,0,encoded,error));
 }
 // An exact resolved scoped Data export may carry SHN_ABS value zero.
 // Resolved status, not a non-null pointer, is authoritative for these imports.
 for(bool data:{false,true}) {
  Fixture zero;zero.metadata();assert(CollectSymbolScopes(zero.image,zero.dynamic,error));
  auto* sym=reinterpret_cast<Symbol*>(zero.dynamic.symbol_table)+1;
  sym->info=0x10|(data?SymbolTypeObject:SymbolTypeFunction);
  auto* zr=reinterpret_cast<Rela*>(zero.bytes.data()+512);
  *zr={1024,(uint64_t(1)<<32)|Reloc64,0};
  host.bind_scoped_import=&Scoped;scoped_status=LoaderBindResolved;scoped_value=0;
  uint64_t sentinel=0xcafefeed;std::memcpy(zero.bytes.data()+1024,&sentinel,8);
  assert(ApplyRelaTable(zero.image,zero.dynamic,host,reinterpret_cast<uint64_t>(zr),sizeof(Rela),error)==data);
  std::memcpy(&patched,zero.bytes.data()+1024,8);assert(patched==(data?0:sentinel));
  assert(zero.image.deferred_imports.empty());
  scoped_status=LoaderBindDeferred;
  assert(ApplyRelaTable(zero.image,zero.dynamic,host,reinterpret_cast<uint64_t>(zr),sizeof(Rela),error));
  assert(zero.image.deferred_imports.size()==1);
  scoped_status=LoaderBindResolved;
  const auto before_protect=protect_calls;
  assert(RebindNextGenImports(host,zero.image,error)==data);
  assert(zero.image.deferred_imports.size()==(data?0:1));
  assert(data || protect_calls==before_protect);
  // No scope: preserve the legacy zero-address rejection.
  zero.image.import_modules.clear();zero.image.import_libraries.clear();
  LoaderHost zero_legacy{};
  zero_legacy.bind_import=+[](void*,const char*,uint32_t,uint64_t* v,uint64_t* n){
   *v=0;*n=8;return int(LoaderBindResolved);
  };
  assert(!ResolveSymbol(zero.image,zero.dynamic,zero_legacy,1,value,size,name,flags,deferred,error));
 }
 scoped_value=0x1234;
 // String validation includes the entire scan span, arithmetic overflow and NUL.
 Fixture strings;std::string out;
 assert(ReadDynamicString(strings.image,strings.dynamic,1,out,error)&&out=="module");
 strings.dynamic.string_table=UINT64_MAX-1;strings.dynamic.string_size=8;
 assert(!ReadDynamicString(strings.image,strings.dynamic,3,out,error));
 strings.dynamic.string_table=strings.image.base+4094;strings.dynamic.string_size=8;
 assert(!ReadDynamicString(strings.image,strings.dynamic,0,out,error));
 strings.dynamic.string_table=strings.image.base;strings.dynamic.string_size=4;
 std::memset(strings.bytes.data(),'x',4);
 assert(!ReadDynamicString(strings.image,strings.dynamic,0,out,error));
 strings.bytes[3]=0;assert(ReadDynamicString(strings.image,strings.dynamic,0,out,error)&&out=="xxx");
 assert(!ReadDynamicString(strings.image,strings.dynamic,4,out,error));
}
''')

    def test_runtime_scoped_provider_path_is_explicit_opt_in(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        host = execution.block(runtime, "Funnel::Ps5Desktop::LoaderHost Ps5LoaderHost(")
        self.assertIn(".bind_import = &LoaderBindImport", host)
        self.assertIn(".bind_scoped_import = context != nullptr && context->scoped_imports", host)
        self.assertIn("? &LoaderBindScopedImport : nullptr", host)
        context = execution.block(runtime, "struct LoaderBindingContext {")
        self.assertIn("bool scoped_imports{};", context)
        self.assertIn("(config->reserved & LSX4_PS5_CONFIG_SCOPED_IMPORTS) != 0", runtime)
        config = (ROOT / "src/executor/ps5_desktop/runtime_api.h").read_text(encoding="utf-8")
        self.assertIn("std::uint32_t reserved{};", execution.block(config, "struct Lsx4Ps5RuntimeConfig {"))


if __name__ == "__main__":
    unittest.main()
