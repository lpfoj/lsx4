// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <list>
#include <new>
#include <utility>
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <map>
#include <type_traits>
#endif

namespace Lsx4::Ps5Desktop {



template<class Key, class Resource>
class Gen5RetiredResourcePool {
public:
    explicit Gen5RetiredResourcePool(std::size_t budget=512u*1024u*1024u,
                                    std::size_t limit=64u):budget_(budget),limit_(limit){}
    Gen5RetiredResourcePool(const Gen5RetiredResourcePool&)=delete;
    Gen5RetiredResourcePool& operator=(const Gen5RetiredResourcePool&)=delete;
    Gen5RetiredResourcePool(Gen5RetiredResourcePool&&)=default;
    Gen5RetiredResourcePool& operator=(Gen5RetiredResourcePool&&)=default;
    bool Take(const Key& key,Resource& out){
        return TakeCompatible([&](const Key& candidate){return candidate==key;},out);
    }
    template<class Fits> bool TakeCompatible(Fits&& fits,Resource& out){
#if defined(LSX4_PS5_DESKTOP_PATH)
        return TakeCompatibleUntil(std::forward<Fits>(fits),[](const Key&){return false;},out);
#else
        ++requests;
        auto best=entries_.end();
        for(auto i=entries_.begin();i!=entries_.end();++i)
            if(fits(i->key)&&(best==entries_.end()||i->bytes<best->bytes))best=i;
        if(best==entries_.end())return false;
        out=std::exchange(best->resource,{});bytes_-=best->bytes;entries_.erase(best);++hits;return true;
#endif
    }
#if defined(LSX4_PS5_DESKTOP_PATH)


    template<class Fits,class Preferred> bool TakeCompatibleUntil(Fits&& fits,Preferred&& preferred,Resource& out){
        ++requests;
        auto best=entries_.end();
        for(auto i=entries_.begin();i!=entries_.end();++i) if(fits(i->key)){
            if(preferred(i->key)){best=i;break;}
            if(best==entries_.end()||i->bytes<best->bytes)best=i;
        }
        if(best==entries_.end())return false;
        out=std::exchange(best->resource,{});bytes_-=best->bytes;EraseIndex(*best);entries_.erase(best);++hits;return true;
    }



    bool TakeBufferShape(const Key& requested,Resource& out){
        static_assert(BufferIndexable);
        if(indexed_){
            ++requests;
            auto found=index_.lower_bound(BufferIndexKey(requested));
            if(found==index_.end()||found->first[0]!=requested[1]||found->first[1]!=requested[2])return false;
            auto entry=found->second;
            out=std::exchange(entry->resource,{});bytes_-=entry->bytes;
            index_.erase(found);entries_.erase(entry);++hits;return true;
        }
        return TakeCompatible([&](const Key& key){return key[0]>=requested[0]&&
            key[1]==requested[1]&&key[2]==requested[2];},out);
    }
#endif
    template<class Destroy>
    bool Return(const Key& key,Resource& resource,std::size_t bytes,bool retired,Destroy&& destroy){
        if(!retired||!bytes||bytes>budget_||!limit_)return false;
        while(!entries_.empty()&&(entries_.size()>=limit_||bytes_>budget_-bytes)){
            destroy(entries_.back().resource);
#if defined(LSX4_PS5_DESKTOP_PATH)
            EraseIndex(entries_.back());
#endif
            bytes_-=entries_.back().bytes;entries_.pop_back();
        }
        try{entries_.push_front({key,resource,bytes});}
        catch(const std::bad_alloc&){return false;}
#if defined(LSX4_PS5_DESKTOP_PATH)
        if constexpr(BufferIndexable) if(indexed_){
            try{entries_.front().indexed=index_.emplace(BufferIndexKey(key),entries_.begin());}
            catch(const std::bad_alloc&){entries_.pop_front();return false;}
        }
#endif
        resource={};bytes_+=bytes;return true;
    }
    template<class Destroy> void Clear(Destroy&& destroy){
        for(auto& entry:entries_)destroy(entry.resource);
        entries_.clear();bytes_=0;
#if defined(LSX4_PS5_DESKTOP_PATH)
        index_.clear();
#endif
    }
#if defined(LSX4_PS5_DESKTOP_PATH)


    bool SetEmptyEntryLimit(std::size_t limit){
        if(!limit||limit>4096u||requests||hits||!entries_.empty()||bytes_)return false;
        limit_=limit;indexed_=BufferIndexable&&limit>64u;return true;
    }


    template<class Destroy> void SetBudget(std::size_t budget, Destroy&& destroy){
        budget_=budget;
        while(!entries_.empty()&&bytes_>budget_){
            destroy(entries_.back().resource);EraseIndex(entries_.back());
            bytes_-=entries_.back().bytes;entries_.pop_back();
        }
    }
#endif
    std::size_t RetainedBytes()const{return bytes_;}
    std::size_t Count()const{return entries_.size();}
    std::uint64_t requests{},hits{};
private:
#if defined(LSX4_PS5_DESKTOP_PATH)
    static constexpr bool BufferIndexable=std::is_same_v<Key,std::array<std::uint64_t,3>>;
    struct Entry;
    using Entries=std::list<Entry>;
    using Index=std::multimap<Key,typename Entries::iterator>;
    struct Entry{Key key;Resource resource;std::size_t bytes;typename Index::iterator indexed{};};
    Entries entries_;
    Index index_;
    bool indexed_{};
    static Key BufferIndexKey(const Key& key){
        static_assert(BufferIndexable);return {key[1],key[2],key[0]};
    }
    void EraseIndex(Entry& entry){
        if constexpr(BufferIndexable) if(indexed_)index_.erase(entry.indexed);
    }
#else
    struct Entry{Key key;Resource resource;std::size_t bytes;};
    std::list<Entry> entries_;
#endif
    std::size_t budget_{},limit_{},bytes_{};
};
}
