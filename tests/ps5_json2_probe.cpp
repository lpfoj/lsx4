// SPDX-License-Identifier: GPL-2.0-or-later
#include "executor/ps5_desktop/json2_provider.h"
#include <cassert>
#include <cstring>
#include <map>
#include <set>
#include <string>
#include <vector>
#include <iostream>
using namespace Lsx4::Ps5Desktop::Json2;
using U=std::uint64_t;
struct Machine {
    std::map<U,std::vector<unsigned char>> memory;
    std::set<U> owned;
    U next=0x100000000, fail_alloc=0;bool fail_write=false;
    unsigned allocations=0,frees=0;
    unsigned char* Ptr(U p,std::size_t n) {
        auto it=memory.upper_bound(p);if(it==memory.begin())return nullptr;--it;
        auto offset=p-it->first;
        return offset<=it->second.size() && n<=it->second.size()-offset?it->second.data()+offset:nullptr;
    }
    U Alloc(std::size_t n) {if(fail_alloc)return 0;auto p=next;next+=n+256;memory[p].resize(n);++allocations;return p;}
    GuestAccess access{
        [this](U p,void* dst,std::size_t n){auto src=Ptr(p,n);if(!src)return false;std::memcpy(dst,src,n);return true;},
        [this](U p,const void* src,std::size_t n){auto dst=Ptr(p,n);if(!dst||fail_write)return false;std::memcpy(dst,src,n);return true;},
        [this](U p,std::size_t n){return Ptr(p,n)!=nullptr;},
        [this](std::size_t n){auto p=Alloc(n);if(p)owned.insert(p);return p;},
        [this](U p){assert(owned.erase(p)==1);assert(memory.erase(p)==1);++frees;}};
    U Call(const char* nid,U a=0,U b=0,U c=0,U fp=0) {U out=99;U args[]={a,b,c};assert(Dispatch(nid,args,fp,out,access));return out;}
    U Text(const std::string& s) {auto p=Alloc(s.size()+1);std::memcpy(Ptr(p,s.size()+1),s.c_str(),s.size()+1);return p;}
    U Read(U p){U v{};assert(access.read(p,&v,8));return v;}
};
int main() {
    Machine m;auto root=m.Alloc(32),copy=m.Alloc(32),str=m.Alloc(8);
    assert(m.Call("qBMjqyBn3OM",root)==root);
    const std::string json=R"({"name":"Astro\n\u263a","flag":true,"signed":-9,"uint":42,"arr":[null,1,2.5,{"x":"yes"}]})";
    auto input=m.Text(json);
    assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0);
    assert(m.Call("SHtAad20YYM",root)==7 && m.Call("RBw+4NukeGQ",root)==5);
    auto name=m.Call("HwDt5lD9Bfo",root,m.Text("name"));
    auto wrapper=m.Call("epJ6x2LV0kU",name);auto text=m.Call("L1KAkYWml-M",wrapper);
    assert(m.Call("EUH+EmT-v9E",wrapper)==9);
    assert(std::string(reinterpret_cast<char*>(m.Ptr(text,10)))=="Astro\n\xe2\x98\xba");
    auto flag=m.Call("HwDt5lD9Bfo",root,m.Text("flag"));
    assert(m.Read(m.Call("zTwZdI8AZ5Y",flag))==1);
    auto integer=m.Call("HwDt5lD9Bfo",root,m.Text("signed"));
    assert(static_cast<std::int64_t>(m.Read(m.Call("DIxvoy7Ngvk",integer)))==-9);
    auto array=m.Call("HwDt5lD9Bfo",root,m.Text("arr"));
    auto array_wrapper=m.Call("ONT8As5R1ug",array);
    assert(m.Call("rQGJeNjOuUk",array_wrapper)==4);
    auto real=m.Call("XlWbvieLj2M",array,2);double number{};
    assert(m.access.read(m.Call("3qrge7L-AU4",real),&number,8));assert(number==2.5);
    auto missing=m.Call("XlWbvieLj2M",array,99);
    assert(missing && m.Call("SHtAad20YYM",missing)==0);

    assert(m.Call("4zrm6VrgIAw",root,root)==root);
    assert(m.Call("4zrm6VrgIAw",copy,root)==copy);
    assert(m.Call("WTtYf+cNnXI",root)==0);
    assert(m.Call("RBw+4NukeGQ",copy)==5);
    assert(m.Call("qSmqLXXCPas",str)==str);
    assert(m.Call("R7FDWtcN6f8",copy,str)==0);
    auto serialized=m.Call("L1KAkYWml-M",str);auto size=m.Call("EUH+EmT-v9E",str);
    assert(m.Call("S5JxQnoGF3E",root,serialized,size)==0);
    assert(m.Call("RBw+4NukeGQ",root)==5);

    assert(m.Call("S5JxQnoGF3E",root,input,0)==0x80848101);
    assert(m.Call("S5JxQnoGF3E",root,m.Text("{"),1)==0x80848101);
    assert(m.Call("S5JxQnoGF3E",root,input,json.size()+200)==0x80848120);
    assert(m.Call("S5JxQnoGF3E",root+1,input,json.size())==0x80848120);
    assert(m.Call("RBw+4NukeGQ",root)==5);
    m.fail_alloc=1;assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0x80848120);m.fail_alloc=0;
    m.fail_write=true;assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0x80848120);m.fail_write=false;
    assert(m.Call("RBw+4NukeGQ",root)==5);
    std::string deep(140,'[');deep+='0';deep+=std::string(140,']');
    assert(m.Call("S5JxQnoGF3E",root,m.Text(deep),deep.size())==0x80848101);


    Reset();assert(m.owned.empty());
    const auto remaining=m.memory.size();assert(m.allocations-m.frees==remaining);

    const U alloc_fn=0x80001000,free_fn=0x80002000,user=0x123456789abc;
    auto allocator=m.Alloc(8),vtable=m.Alloc(32),params=m.Alloc(40),init=m.Alloc(8);
    U methods[]={0,0,alloc_fn,free_fn},parameters[]={allocator,user,512,0,0};
    assert(m.access.write(allocator,&vtable,8));assert(m.access.write(vtable,methods,32));
    assert(m.access.write(params,parameters,40));
    assert(m.Call("IXW-z8pggfg",init,params)==0x8002004e);
    m.access.executable=[&](U p){return p==alloc_fn||p==free_fn;};
    std::set<U> custom_owned;unsigned custom_allocs=0,custom_frees=0;
    bool fail_custom=false,bad_custom=false;U alias=0;
    auto control=m.Alloc(32);assert(m.Call("qBMjqyBn3OM",control)==control);
    m.access.invoke=[&](U fn,std::span<const U> args,U& value) {
        assert(args.size()==3 && args[0]==allocator && args[2]==user);

        assert(m.Call("SHtAad20YYM",control)==0);
        if(fn==alloc_fn) {
            ++custom_allocs;
            if(fail_custom){value=0;return true;}
            if(bad_custom){value=0xbad;return true;}
            if(alias){value=alias;return true;}
            value=m.Alloc(args[1]);custom_owned.insert(value);return true;
        }
        assert(fn==free_fn);assert(custom_owned.erase(args[1])==1);
        assert(m.memory.erase(args[1])==1);++m.frees;++custom_frees;value=0;return true;
    };
    methods[2]=0xdead;assert(m.access.write(vtable,methods,32));
    assert(m.Call("IXW-z8pggfg",init,params)==0x80848120);
    methods[2]=alloc_fn;assert(m.access.write(vtable,methods,32));
    assert(m.Call("IXW-z8pggfg",init,params+8)==0x80848120);
    assert(m.Call("IXW-z8pggfg",init,params)==0);
    assert(m.Call("IXW-z8pggfg",init,params)==0x80848120);
    assert(m.Call("IXW-z8pggfg",0,0)==0);
    assert(m.Call("qBMjqyBn3OM",root)==root && custom_allocs==1);
    assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0);
    assert(custom_frees==1 && m.Call("RBw+4NukeGQ",root)==5);
    fail_custom=true;
    assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0x80848120);
    fail_custom=false;assert(m.Call("RBw+4NukeGQ",root)==5);
    bad_custom=true;assert(m.Call("qBMjqyBn3OM",copy)==0);bad_custom=false;
    alias=*custom_owned.begin();assert(m.Call("qBMjqyBn3OM",copy)==0);alias=0;
    assert(m.Call("RBw+4NukeGQ",root)==5);
    m.fail_write=true;assert(m.Call("S5JxQnoGF3E",root,input,json.size())==0x80848120);m.fail_write=false;
    assert(custom_owned.size()==1);
    assert(m.Call("PR5k1penBLM",init)==0x80848120);
    assert(m.Call("WTtYf+cNnXI",root)==0);assert(custom_owned.empty());
    assert(m.Call("PR5k1penBLM",init)==0);
    assert(m.Call("qBMjqyBn3OM",copy)==copy);
    Reset();assert(m.owned.empty());

    assert(m.Call("qBMjqyBn3OM",control)==control);
    assert(m.Call("IXW-z8pggfg",init,params)==0);
    assert(m.Call("qBMjqyBn3OM",root)==root);
    auto frees_before_shutdown=custom_frees;
    Reset();assert(custom_frees==frees_before_shutdown);
    for(auto address:custom_owned){assert(m.memory.erase(address)==1);++m.frees;}
    custom_owned.clear();
    assert(m.owned.empty());
    std::cout<<"JSON2 real tree, getters, deep copy, Unicode, serialization, bounds and allocation rollback PASS\n";
    std::cout<<"JSON2 custom allocator ABI, lock-free callbacks, ownership, failure rollback and shutdown PASS\n";
}
