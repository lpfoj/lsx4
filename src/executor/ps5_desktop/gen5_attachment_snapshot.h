// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <list>
#include <memory>
#include <new>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {


class Gen5AttachmentSnapshotPool {
public:
    struct Block { std::unique_ptr<std::uint8_t[]> data; std::size_t capacity{}; };
    explicit Gen5AttachmentSnapshotPool(std::size_t budget=256u*1024u*1024u,
                                       std::size_t limit=12u):budget_(budget),limit_(limit){}
    Block Take(std::size_t bytes) {
        ++requests;
        auto best=blocks_.end();
        for(auto i=blocks_.begin();i!=blocks_.end();++i)
            if(i->capacity>=bytes&&(best==blocks_.end()||i->capacity<best->capacity))best=i;
        if(best!=blocks_.end()) {
            auto result=std::move(*best);retained_-=result.capacity;blocks_.erase(best);++hits;return result;
        }


        while(!blocks_.empty() && (bytes>budget_ || retained_>budget_-bytes)) {
            retained_-=blocks_.back().capacity;blocks_.pop_back();
        }
        return {std::unique_ptr<std::uint8_t[]>(new std::uint8_t[bytes]),bytes};
    }
    void Return(Block block) noexcept {
        if(!block.data || !block.capacity || block.capacity>budget_ || !limit_)return;
        while(!blocks_.empty() && (blocks_.size()>=limit_ || retained_>budget_-block.capacity)) {
            retained_-=blocks_.back().capacity;blocks_.pop_back();
        }
        const auto bytes=block.capacity;
        try { blocks_.push_front(std::move(block));retained_+=bytes; }
        catch(const std::bad_alloc&) {}
    }
    std::size_t RetainedBytes()const{return retained_;}
    std::uint64_t requests{},hits{};
private:
    std::list<Block> blocks_;
    std::size_t budget_{},limit_{},retained_{};
};

class Gen5AttachmentSnapshot {
public:
    Gen5AttachmentSnapshot()=default;
    Gen5AttachmentSnapshot(const Gen5AttachmentSnapshot&)=delete;
    Gen5AttachmentSnapshot& operator=(const Gen5AttachmentSnapshot&)=delete;
    ~Gen5AttachmentSnapshot(){Reset();}
    template<class Reader> bool Read(Gen5AttachmentSnapshotPool* pool,std::size_t bytes,Reader&& reader) {
        Reset();pool_=pool;

        block_=pool ? pool->Take(bytes) : Gen5AttachmentSnapshotPool::Block{
            std::unique_ptr<std::uint8_t[]>(new std::uint8_t[bytes]()),bytes};
        if(bytes&&!reader(block_.data.get(),bytes))return false;
        size_=bytes;return true;
    }
    std::uint8_t* data(){return size_?block_.data.get():nullptr;}
    const std::uint8_t* data()const{return size_?block_.data.get():nullptr;}
    std::size_t size()const{return size_;}
    bool empty()const{return !size_;}
    operator std::span<std::uint8_t>(){return {data(),size_};}
    operator std::span<const std::uint8_t>()const{return {data(),size_};}
private:
    void Reset()noexcept{size_=0;if(pool_)pool_->Return(std::move(block_));block_={};pool_=nullptr;}
    Gen5AttachmentSnapshotPool* pool_{};
    Gen5AttachmentSnapshotPool::Block block_;
    std::size_t size_{};
};
}
