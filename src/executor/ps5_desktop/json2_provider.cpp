// SPDX-License-Identifier: GPL-2.0-or-later

// (GPL-2.0, LICENSES/GEN5-TRANSLATOR-GPL-2.0.txt). This implementation uses registered

#include "json2_provider.h"
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "exact_nid_index.h"
#endif
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <bit>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>
#ifdef __ANDROID__
#include <android/log.h>
#endif

namespace Lsx4::Ps5Desktop::Json2 {
namespace {
using U = std::uint64_t;
using Json = nlohmann::json;
constexpr U Invalid = 0x80848120, ParseError = 0x80848101, Unsupported = 0x8002004e;
constexpr std::size_t MaxText = 16 * 1024 * 1024, MaxNodes = 131072, MaxDepth = 128;
struct Wire { U parent{}, root{}, payload{}; std::uint32_t padding{}, type{}; };
static_assert(sizeof(Wire) == 32 && offsetof(Wire, type) == 28);
enum Op { None, ValueCtor, ValueDtor, Parse, Type, IndexString, IndexUInt,
    GetString, GetArray, GetObject, ReferArray, ReferObject, GetBool, GetInt, GetReal,
    Count, StringCtor, StringCStringCtor, StringDtor, StringCStr, StringLength,
    StringAssign, ValueCStringCtor, ValueStringCtor, BoolCtor, IntCtor, DoubleCtor,
    SetBool, SetInt, SetUInt, SetDouble, SetString, SetType, Assign, Serialize,
    ArraySize, ArrayBack, ObjectCtor, ObjectCopyCtor, ObjectDtor, ObjectAssign,
    ObjectClear, ObjectValueCtor, ParameterCtor, SetAllocator, SetFileSize,
    SetFloatFormat, InitializerCtor, Initialize, InitializeV1, Terminate,
    InitializerDtor, AllocatorCtor, AllocatorDtor, NullCallback, UnsupportedMutation };
Op Lookup(std::string_view s) {
    static constexpr std::pair<std::string_view, Op> symbols[] = {
        {"qBMjqyBn3OM",ValueCtor},{"-wa17B7TGnw",ValueCtor},
        {"WTtYf+cNnXI",ValueDtor},{"0eUrW9JAxM0",ValueDtor},
        {"S5JxQnoGF3E",Parse},{"SHtAad20YYM",Type},{"HwDt5lD9Bfo",IndexString},
        {"XlWbvieLj2M",IndexUInt},{"epJ6x2LV0kU",GetString},{"ONT8As5R1ug",GetArray},
        {"IlsmvBtMkak",GetObject},{"nM5XqdeXFPw",ReferArray},{"-NxEk7XLkDY",ReferObject},
        {"zTwZdI8AZ5Y",GetBool},{"DIxvoy7Ngvk",GetInt},{"3qrge7L-AU4",GetReal},
        {"RBw+4NukeGQ",Count},{"qSmqLXXCPas",StringCtor},{"9KUZFjI1IxA",StringCStringCtor},
        {"cG1VE2HMl6c",StringDtor},{"L1KAkYWml-M",StringCStr},{"EUH+EmT-v9E",StringLength},
        {"cn9svYGWKDQ",StringAssign},{"b9V6fmppLXY",ValueCStringCtor},
        {"sZIoMRGO+jk",ValueStringCtor},{"UeuWT+yNdCQ",BoolCtor},{"0lLK8+kDqmE",IntCtor},
        {"sOmU4vnx3s0",DoubleCtor},{"5yHuiWXo2gg",SetBool},{"QxVVYhP-mvg",SetInt},
        {"SIe1ZmW7e7s",SetUInt},{"BSmWDIkV4w4",SetDouble},{"6l3Bv2gysNc",SetString},
        {"IKQimvG9Wqs",SetType},{"4zrm6VrgIAw",Assign},{"R7FDWtcN6f8",Serialize},
        {"rQGJeNjOuUk",ArraySize},{"bAM9Qwofus0",ArrayBack},{"OJPTonqdg0I",ObjectCtor},
        {"a+W7HHlwpBs",ObjectCopyCtor},{"5JmzZt8twAo",ObjectDtor},
        {"urOpESTBZmo",ObjectAssign},{"oH8aBmLU+fc",ObjectClear},{"3xUXnmUkXfo",ObjectValueCtor},
        {"WSOuge5IsCg",ParameterCtor},{"GvGvswb0v34",ParameterCtor},
        {"I2QC8PYhJWY",SetAllocator},{"W72B9ylU2JA",SetAllocator},
        {"Eu95jmqn5Rw",SetFileSize},{"WVZBP4IyM+E",SetFloatFormat},
        {"cK6bYHf-Q5E",InitializerCtor},{"IXW-z8pggfg",Initialize},
        {"Cxwy7wHq4J0",InitializeV1},{"PR5k1penBLM",Terminate},{"RujUxbr3haM",InitializerDtor},
        {"-hJRce8wn1U",AllocatorCtor},{"OcAgPxcq5Vk",AllocatorDtor},
        {"+drDFyAS6u4",NullCallback},{"00oCq0RwSAY",NullCallback},
        {"ERuf9y0DY84",UnsupportedMutation},{"zQtLRTqceMY",UnsupportedMutation}};
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (s.size() == ExactNidBytes) {
        static constexpr auto index = MakeExactNidIndex(symbols);
        const auto ordinal = index.Find(s);
        return ordinal == index.NotFound ? None : symbols[ordinal].second;
    }
#endif
    for (const auto& [name,op] : symbols) if (s == name) return op;
    return None;
}
struct Node { Wire wire{}; std::size_t offset{}, wrapper{}, text{}; std::string string;
    std::vector<std::pair<std::string, std::size_t>> children; };
struct Allocator {
    U object{}, user{}, allocate{}, release{};
    GuestAccess access;
};
struct Release { GuestAccess access; U address{}; bool custom{}; };
std::vector<Release> retired;
std::shared_ptr<Allocator> current_allocator;
U initializer{};
std::uint64_t revision{};
std::map<U,std::size_t> allocation_spans;
void Retire(const GuestAccess& access, U address, bool custom) {
    if(address)retired.push_back({access,address,custom});
}


U Allocate(const GuestAccess& access,std::size_t size,bool custom,std::unique_lock<std::mutex>& lock,
           U root=0,std::size_t root_size=0) {
    const auto expected=revision;
    lock.unlock();
    U address{};
    try {address=access.allocate(size);} catch(...) {lock.lock();throw;}
    lock.lock();
    if(!address)return 0;
    if(address>UINT64_MAX-size || !access.writable(address,size))return 0;
    if(root && (root>UINT64_MAX-root_size || (address<root+root_size && root<address+size)))return 0;
    auto next=allocation_spans.lower_bound(address);
    if(next!=allocation_spans.end() && next->first<address+size)return 0;
    if(next!=allocation_spans.begin()) {const auto prev=std::prev(next);
        if(address-prev->first<prev->second)return 0;}
    allocation_spans.emplace(address,size);
    if(expected!=revision) {Retire(access,address,custom);return 0;}
    return address;
}
GuestAccess AllocationAccess(const GuestAccess& a,const std::shared_ptr<Allocator>& allocator) {
    if(!allocator)return a;
    auto effective=a;
    effective.allocate=[allocator](std::size_t size) {
        const std::array<U,3> args{allocator->object,size,allocator->user};U address{};
        return allocator->access.invoke(allocator->allocate,args,address)?address:U(0);
    };
    effective.release=[allocator](U address) {
        const std::array<U,3> args{allocator->object,address,allocator->user};U ignored{};
        if(!allocator->access.invoke(allocator->release,args,ignored))
            throw std::runtime_error("Json2 guest deallocator failed");
    };
    return effective;
}
struct Document {
    GuestAccess access;
    std::shared_ptr<Allocator> allocator;
    U base{}, self{};
    bool wrapper_root{};
    std::vector<std::uint8_t> bytes;
    std::vector<Node> nodes;
    ~Document() { Retire(access,base,bool(allocator)); }
    std::size_t Reserve(std::size_t n) {
        const auto pos = (bytes.size() + 7) & ~std::size_t(7);
        if (n > 64 * 1024 * 1024 || pos > 64 * 1024 * 1024 - n) throw std::bad_alloc();
        bytes.resize(pos + n); return pos;
    }
    std::size_t Build(const Json& value, std::size_t depth = 0) {
        if (depth > MaxDepth || nodes.size() == MaxNodes) throw std::length_error("Json2 bounds");
        const auto index = nodes.size(); nodes.emplace_back();
        nodes[index].offset = Reserve(sizeof(Wire));
        auto& w = nodes[index].wire;
        if (value.is_boolean()) { w.type=1; w.payload=value.get<bool>(); }
        else if (value.is_number_unsigned()) { w.type=3; w.payload=value.get<U>(); }
        else if (value.is_number_integer()) { w.type=2; w.payload=static_cast<U>(value.get<std::int64_t>()); }
        else if (value.is_number_float()) { w.type=4; w.payload=std::bit_cast<U>(value.get<double>()); }
        else if (value.is_string()) { w.type=5; nodes[index].string=value.get<std::string>(); }
        else if (value.is_array()) w.type=6;
        else if (value.is_object()) w.type=7;
        if (w.type >= 5) nodes[index].wrapper=Reserve(8);
        if (w.type == 5) nodes[index].text=Reserve(nodes[index].string.size()+1);
        if (value.is_structured()) for (auto it=value.begin();it!=value.end();++it) {
            const auto child=Build(*it,depth+1);
            nodes[index].children.emplace_back(value.is_object()?it.key():"",child);
        }
        return index;
    }
    U Address(std::size_t index) const { return index==0 && !wrapper_root ? self : base+nodes[index].offset; }
    bool Publish(std::unique_lock<std::mutex>& lock) {
        base=Allocate(access,bytes.size(),bool(allocator),lock,self,wrapper_root?8:32);
        if (!base || base > UINT64_MAX-bytes.size()) return false;
        for (std::size_t i=0;i<nodes.size();++i) {
            auto& n=nodes[i];
            if (n.wire.type>=5) n.wire.payload=(i==0 && wrapper_root) ? self : base+n.wrapper;
            for (auto& [key,child]:n.children) nodes[child].wire.parent=Address(i);
        }
        for (auto& n:nodes) {
            std::memcpy(bytes.data()+n.offset,&n.wire,sizeof(Wire));
            if (n.wire.type==5) {
                const U ptr=base+n.text;
                std::memcpy(bytes.data()+n.wrapper,&ptr,8);
                std::memcpy(bytes.data()+n.text,n.string.c_str(),n.string.size()+1);
            }
        }
        if (!access.write(base,bytes.data(),bytes.size())) return false;

        return wrapper_root ? access.write(self,bytes.data()+nodes[0].wrapper,8)
                            : access.write(self,&nodes[0].wire,sizeof(Wire));
    }
    Json Export(std::size_t index) const {
        const auto& n=nodes.at(index);
        switch(n.wire.type) {
        case 1:return n.wire.payload!=0;
        case 2:return static_cast<std::int64_t>(n.wire.payload);
        case 3:return n.wire.payload;
        case 4:return std::bit_cast<double>(n.wire.payload);
        case 5:return n.string;
        case 6:{auto j=Json::array();for(const auto& c:n.children)j.push_back(Export(c.second));return j;}
        case 7:{auto j=Json::object();for(const auto& c:n.children)j[c.first]=Export(c.second);return j;}
        default:return nullptr;
        }
    }
};
std::mutex mutex;
std::unordered_map<U,std::unique_ptr<Document>> documents;

struct Ref { Document* doc; std::size_t index; };
std::unordered_map<U,Ref> values, wrappers;
GuestAccess static_access;
std::shared_ptr<Allocator> static_allocator;
U defaults{};
void Remove(U root) {
    auto it=documents.find(root); if(it==documents.end())return;
    auto& d=*it->second;
    for(std::size_t i=0;i<d.nodes.size();++i) {
        values.erase(d.Address(i));
        if(d.nodes[i].wire.type>=5)wrappers.erase(d.nodes[i].wire.payload);
    }
    documents.erase(it);
    ++revision;
}
bool Replace(U self,const Json& json,const GuestAccess& a,std::unique_lock<std::mutex>& lock,bool wrapper=false) {
    if(!self||!a.writable(self,wrapper?8:32))return false;


    if(auto it=values.find(self);it!=values.end() && it->second.doc->self!=self)return false;
    if(auto it=wrappers.find(self);it!=wrappers.end() && it->second.doc->self!=self)return false;
    auto d=std::make_unique<Document>();d->self=self;d->allocator=current_allocator;
    d->access=AllocationAccess(a,d->allocator);d->wrapper_root=wrapper;
    d->Build(json); if(!d->Publish(lock))return false;
    Remove(self);
    auto* ptr=d.get();documents.emplace(self,std::move(d));
    for(std::size_t i=0;i<ptr->nodes.size();++i) {
        values.emplace(ptr->Address(i),Ref{ptr,i});
        if(ptr->nodes[i].wire.type>=5)wrappers.emplace(ptr->nodes[i].wire.payload,Ref{ptr,i});
    }
    ++revision;
    return true;
}
bool Defaults(const GuestAccess& a,std::unique_lock<std::mutex>& lock) {
    if(defaults)return true;
    auto allocator=current_allocator;
    const auto effective=AllocationAccess(a,allocator);
    U ptr=Allocate(effective,64,bool(allocator),lock); if(!ptr)return false;
    std::array<std::uint8_t,64> bytes{};const U empty=ptr+56;
    std::memcpy(bytes.data()+32,&empty,8);
    if(!a.write(ptr,bytes.data(),bytes.size())){Retire(effective,ptr,bool(allocator));return false;}
    static_access=effective;static_allocator=std::move(allocator);defaults=ptr;++revision;return true;
}
std::string CString(U address,const GuestAccess& a) {
    if(!address)return {};
    std::string str;
    for(std::size_t n=0;n<MaxText;++n) {
        char c{};if(address>UINT64_MAX-n||!a.read(address+n,&c,1))throw std::invalid_argument("guest string");
        if(!c)return str;str.push_back(c);
    }
    throw std::length_error("guest string");
}
Json ExportValue(U address) {
    auto it=values.find(address);if(it==values.end())throw std::invalid_argument("Json2 value");
    return it->second.doc->Export(it->second.index);
}
Json ExportWrapper(U address,unsigned type) {
    if(address==defaults+(type==5?32:type==6?40:48))
        return type==5?Json(""):type==6?Json::array():Json::object();
    auto it=wrappers.find(address);
    if(it==wrappers.end()||it->second.doc->nodes[it->second.index].wire.type!=type)
        throw std::invalid_argument("Json2 wrapper");
    return it->second.doc->Export(it->second.index);
}
}
bool IsSymbol(std::string_view symbol){return Lookup(symbol)!=None;}
void Reset(){
    std::vector<Release> release;
    {const std::lock_guard lock{mutex};values.clear();wrappers.clear();documents.clear();
        Retire(static_access,defaults,bool(static_allocator));defaults=0;static_access={};
        static_allocator.reset();current_allocator.reset();initializer=0;++revision;
        release.swap(retired);allocation_spans.clear();}


    for(const auto& item:release)if(!item.custom)item.access.release(item.address);
}
bool Dispatch(std::string_view symbol,std::span<const U> args,U fp0,U& result,const GuestAccess& a) {
    const auto op=Lookup(symbol);if(op==None)return false;
    result=Invalid;
    const auto arg=[&](std::size_t i){return i<args.size()?args[i]:0;};
    const U self=arg(0),other=arg(1);
    std::unique_lock lock{mutex};
    try {
        if(!a.read||!a.write||!a.writable||!a.allocate||!a.release)return true;
        const auto replace=[&](const Json& j,bool wrapper=false) {return Replace(self,j,a,lock,wrapper)?self:U(0);};
        const auto wire=[&] {Wire w{};if(self && !a.read(self,&w,sizeof(w)))throw std::invalid_argument("value span");return w;};
        switch(op) {
        case ValueCtor:result=replace(nullptr);break;
        case ValueDtor:case StringDtor:case ObjectDtor: {
            const std::size_t n=op==ValueDtor?32:8;
            std::array<std::uint8_t,32> zero{};
            if(!self){result=0;break;}
            if(auto it=values.find(self);it!=values.end()&&it->second.doc->self!=self)break;
            if(auto it=wrappers.find(self);it!=wrappers.end()&&it->second.doc->self!=self)break;
            if(a.write(self,zero.data(),n)){Remove(self);result=0;}break;}
        case Parse: {
            const auto size=arg(2);
            if(!self||!other||size>MaxText||!a.writable(self,32))break;
            std::string input(size,'\0');
            if(size && !a.read(other,input.data(),size))break;
            bool within_bounds=true;
            auto j=Json::parse(input,[&](int depth,Json::parse_event_t,Json&){
                if(depth>int(MaxDepth))within_bounds=false;return within_bounds;},false);
            result=j.is_discarded()||!within_bounds?ParseError:replace(j)?0:Invalid;
#ifdef __ANDROID__
            static unsigned traces{};
            if(traces++<32)__android_log_print(ANDROID_LOG_INFO,"LSX4-PS5-JSON",
                "parse bytes=%llu result=%llx type=%u",(unsigned long long)size,
                (unsigned long long)result,result==0?wire().type:0);
#endif
            break;}
        case Type:result=wire().type;break;
        case GetBool:case GetInt:case GetReal: {
            const auto w=wire();const unsigned type=op==GetBool?1:op==GetInt?2:4;
            if(Defaults(a,lock))result=self&&w.type==type?self+16:defaults+16;break;}
        case GetString:case GetArray:case GetObject:case ReferArray:case ReferObject: {
            auto w=wire();const unsigned type=op==GetString?5:(op==GetArray||op==ReferArray)?6:7;
            if(w.type==type)result=w.payload;
            else if(op==ReferArray||op==ReferObject)result=0;
            else if(Defaults(a,lock))result=defaults+(type==5?32:type==6?40:48);
            break;}
        case IndexString:case IndexUInt: {
            if(!Defaults(a,lock))break;result=defaults;
            const auto w=wire();if(w.type!=(op==IndexString?7:6))break;
            auto it=wrappers.find(w.payload);if(it==wrappers.end()){result=Invalid;break;}
            auto& d=*it->second.doc;auto& n=d.nodes[it->second.index];
            if(op==IndexUInt) {if(other<n.children.size())result=d.Address(n.children[other].second);}
            else {const auto key=CString(other,a);for(const auto& c:n.children)if(c.first==key){result=d.Address(c.second);break;}}
            break;}
        case Count:case ArraySize:case ArrayBack: {
            U wrapper=self;if(op==Count){const auto w=wire();if(w.type<6){result=0;break;}wrapper=w.payload;}
            auto it=wrappers.find(wrapper);
            if(it==wrappers.end()) {if(Defaults(a,lock))result=op==ArrayBack?defaults:0;break;}
            auto& d=*it->second.doc;const auto& children=d.nodes[it->second.index].children;
            if(op!=ArrayBack)result=children.size();
            else if(!children.empty())result=d.Address(children.back().second);
            else if(Defaults(a,lock))result=defaults;break;}
        case StringCtor:result=replace("",true);break;
        case StringCStringCtor:result=replace(CString(other,a),true);break;
        case StringAssign:result=replace(ExportWrapper(other,5),true);break;
        case StringCStr:case StringLength: {
            if(!Defaults(a,lock))break;
            if(self==defaults+32){result=op==StringCStr?defaults+56:0;break;}
            auto it=wrappers.find(self);if(it==wrappers.end())break;
            const auto& n=it->second.doc->nodes[it->second.index];if(n.wire.type!=5)break;
            result=op==StringCStr?it->second.doc->base+n.text:n.string.size();break;}
        case ValueCStringCtor:result=replace(CString(other,a));break;
        case ValueStringCtor:case SetString:result=replace(ExportWrapper(other,5));break;
        case BoolCtor:case SetBool:result=replace(other!=0);break;
        case IntCtor:case SetInt:result=replace(static_cast<std::int64_t>(other));break;
        case SetUInt:result=replace(other);break;
        case DoubleCtor:case SetDouble:result=replace(std::bit_cast<double>(fp0));break;
        case SetType: {
            const Json types[]={nullptr,false,std::int64_t(0),U(0),0.0,"",Json::array(),Json::object()};
            if(other<std::size(types))result=replace(types[other]);break;}
        case Assign:result=replace(ExportValue(other));break;
        case Serialize: {
            const auto text=ExportValue(self).dump();
            result=Replace(other,Json(text),a,lock,true)?0:Invalid;break;}
        case ObjectCtor:case ObjectClear:result=replace(Json::object(),true);break;
        case ObjectCopyCtor:case ObjectAssign:result=replace(ExportWrapper(other,7),true);break;
        case ObjectValueCtor:result=replace(ExportWrapper(other,7));break;
        case ParameterCtor: {std::array<std::uint8_t,40> p{};if(a.write(self,p.data(),p.size()))result=self;break;}
        case SetAllocator: {std::array<U,2> p{other,arg(2)};if(a.write(self,p.data(),16))result=0;break;}
        case SetFileSize:if(self<=UINT64_MAX-16&&a.write(self+16,&other,8))result=0;break;
        case SetFloatFormat: {auto t=static_cast<std::uint32_t>(other);if(self<=UINT64_MAX-24&&a.write(self+24,&t,4))result=0;break;}
        case Initialize: {



            std::array<U,5> params{};
            if(other&&!a.read(other,params.data(),8))break;



            if(!params[0]) {result=0;break;}
            if(!self || !a.writable(self,8) || !a.read(other,params.data(),40))break;
            if(initializer) {result=Invalid;break;}
            if(params[3] || params[4]) {result=Unsupported;break;}
            if(params[0]) {
                U table{};std::array<U,4> methods{};
                if(!a.invoke || !a.executable) {result=Unsupported;break;}
                if(!a.read(params[0],&table,8) || !table ||
                   !a.read(table,methods.data(),sizeof(methods)) ||
                   !methods[2] || !methods[3] ||
                   !a.executable(methods[2]) || !a.executable(methods[3]))break;
                auto allocator=std::make_shared<Allocator>();allocator->object=params[0];
                allocator->user=params[1];allocator->allocate=methods[2];allocator->release=methods[3];
                allocator->access=a;current_allocator=std::move(allocator);
            }
            initializer=self;++revision;result=0;break;}
        case InitializeV1: {

            U allocator{};if(other&&!a.read(other,&allocator,8))break;
            result=allocator?Unsupported:0;break;}
        case InitializerCtor:case AllocatorCtor:result=self;break;
        case Terminate:case InitializerDtor: {
            if(initializer==self) {

                if(current_allocator && std::any_of(documents.begin(),documents.end(),
                    [&](const auto& entry){return entry.second->allocator==current_allocator;}))break;
                if(static_allocator==current_allocator && defaults) {
                    Retire(static_access,defaults,bool(static_allocator));defaults=0;
                    static_access={};static_allocator.reset();
                }
                current_allocator.reset();initializer=0;++revision;
            }
            result=0;break;}
        case AllocatorDtor:result=0;break;
        case NullCallback:result=other?Unsupported:0;break;
        case UnsupportedMutation:


            result=0;
#ifdef __ANDROID__
            __android_log_print(ANDROID_LOG_ERROR,"LSX4-PS5-JSON",
                "unsupported mutation nid=%.*s",int(symbol.size()),symbol.data());
#endif
            break;
        default:break;
        }
    } catch(const std::exception&) {result=Invalid;}
    std::vector<Release> release;release.swap(retired);
    lock.unlock();
    for(const auto& item:release) {
        try {
            item.access.release(item.address);
            const std::lock_guard released_lock{mutex};allocation_spans.erase(item.address);
        } catch(const std::exception&) {result=Invalid;}
    }
#ifdef __ANDROID__
    if(op==Initialize)__android_log_print(ANDROID_LOG_INFO,"LSX4-PS5-JSON",
        "initialize-v2 result=%llx self=%llx params=%llx",
        (unsigned long long)result,(unsigned long long)self,(unsigned long long)other);
#endif
    return true;
}
}
