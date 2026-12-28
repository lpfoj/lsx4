#pragma once

#include <array>
#include <cstdint>
#include <cstring>
#include <limits>
#include <span>
#include <string>
#include <vector>
#include <utility>

namespace Lsx4::Ps5Desktop {

struct Gen5VertexFetch {
    std::array<std::uint32_t, 4> descriptor{};
    std::uint32_t semantic{};
    std::uint32_t register_start{};
    std::uint32_t components{};
    std::uint32_t fetch_index{};
};

struct Gen5VertexFetchInfo {
    bool embedded{};
    std::uint32_t attrib_reg{};
    std::uint32_t buffer_reg{};
    std::vector<Gen5VertexFetch> attributes;
};

inline std::uint32_t Gen5BufferFormatComponents(std::uint32_t format) {
    if (format >= 1u && format <= 13u) return 1u;
    if (format >= 14u && format <= 19u) return 2u;
    if (format >= 20u && format <= 22u) return 1u;
    if (format >= 23u && format <= 29u) return 2u;
    if (format >= 30u && format <= 43u) return 3u;
    if (format >= 44u && format <= 61u) return 4u;
    if (format >= 62u && format <= 64u) return 2u;
    if (format >= 65u && format <= 71u) return 4u;
    if (format >= 72u && format <= 74u) return 3u;
    if (format >= 75u && format <= 77u) return 4u;
    return 0u;
}

inline bool Gen5VertexByteExtent(const Gen5VertexFetch& fetch,
                                std::uint32_t element_bytes,
                                std::uint64_t& bytes) {
    const auto stride=(fetch.descriptor[1]>>16u)&0x3fffu;
    const auto count=fetch.descriptor[2];
    if (!element_bytes || !count || (stride && stride<element_bytes)) return false;
    const auto extent=stride ? std::uint64_t(count-1u)*stride+element_bytes : element_bytes;
    if (extent>0x10000000u) return false;
    bytes=extent;
    return true;
}





inline bool Gen5VertexUsedByteExtent(const Gen5VertexFetch& fetch,
                                    std::uint32_t element_bytes,
                                    std::uint64_t last_index,
                                    std::uint64_t& bytes) {
    std::uint64_t declared{};
    if (!Gen5VertexByteExtent(fetch, element_bytes, declared)) return false;
    const auto stride=(fetch.descriptor[1]>>16u)&0x3fffu;
    if (stride && last_index>=fetch.descriptor[2]) return false;
    const auto used=stride ? last_index*stride+element_bytes : element_bytes;
    if (used>declared) return false;
    bytes=used;
    return true;
}





inline bool Gen5MaximumIndex(std::span<const std::uint8_t> data,
                            std::uint32_t index_bytes, std::uint32_t count,
                            std::uint32_t& maximum) {
    if ((index_bytes!=2u && index_bytes!=4u) || !count ||
        std::uint64_t(count)*index_bytes!=data.size()) return false;
    std::uint32_t next{};
    if (index_bytes==2u) {
        for (std::uint32_t i=0;i<count;++i) {
            std::uint16_t value;
            std::memcpy(&value,data.data()+std::size_t(i)*2u,2u);
            if(value>next)next=value;
        }
    } else {
        for (std::uint32_t i=0;i<count;++i) {
            std::uint32_t value;
            std::memcpy(&value,data.data()+std::size_t(i)*4u,4u);
            if(value>next)next=value;
        }
    }
    maximum=next;
    return true;
}



template<class Read>
bool ResolveGen5VertexFetch(std::uint64_t header, std::uint64_t code,
                           std::span<const std::uint32_t> user_data,
                           Read&& read, Gen5VertexFetchInfo& output,
                           std::string& error) {
    Gen5VertexFetchInfo next;
    const auto fail = [&](const char* reason) { error=reason; return false; };
    const auto read_at = [&](std::uint64_t base, std::uint64_t offset,
                             void* destination, std::size_t bytes) {
        return base != 0u && offset <= UINT64_MAX-base &&
               bytes <= UINT64_MAX-(base+offset) &&
               read(base+offset, destination, bytes);
    };
    if (header == 0u) { output=std::move(next); return true; }
    std::array<std::uint32_t,2> identity{};
    std::uint64_t actual_code{}, userdata{}, semantics{};
    std::uint32_t semantic_count{};
    if (!read_at(header,0,identity.data(),8u) || identity[0]!=0x34333231u || identity[1]!=0x18u ||
        !read_at(header,0x10,&actual_code,8u) || actual_code!=code ||
        !read_at(header,8,&userdata,8u) || !read_at(header,0x30,&semantics,8u) ||
        !read_at(header,0x50,&semantic_count,4u)) return fail("invalid AGC vertex header");
    std::uint64_t offsets{};
    std::uint16_t direct_count{};
    if (!read_at(userdata,0,&offsets,8u) || !read_at(userdata,44,&direct_count,2u) ||
        direct_count>11u) return fail("invalid AGC direct-resource header");
    std::array<std::uint16_t,11> direct;
    direct.fill(0xffffu);
    if (direct_count && !read_at(offsets,0,direct.data(),direct_count*2u))
        return fail("unreadable AGC direct-resource offsets");
    const auto buffer_reg=direct[8], attrib_reg=direct[10];
    if (buffer_reg==0xffffu && attrib_reg==0xffffu) { output=std::move(next); return true; }
    if (buffer_reg==0xffffu || attrib_reg==0xffffu ||
        buffer_reg+1u>=user_data.size() || attrib_reg+1u>=user_data.size() ||
        semantic_count==0u || semantic_count>32u) return fail("invalid AGC vertex table domain");
    const auto pointer = [&](std::uint32_t reg) {
        return std::uint64_t(user_data[reg]) | (std::uint64_t(user_data[reg+1u])<<32u);
    };
    const auto attrib_table=pointer(attrib_reg), buffer_table=pointer(buffer_reg);
    next.embedded=true;next.attrib_reg=attrib_reg;next.buffer_reg=buffer_reg;
    for (std::uint32_t i=0;i<semantic_count;++i) {
        std::uint32_t semantic{}, attribute{};
        if (!read_at(semantics,i*4u,&semantic,4u)) return fail("unreadable AGC vertex semantic");
        Gen5VertexFetch fetch;
        fetch.semantic=semantic&0xffu;fetch.register_start=(semantic>>8u)&0xffu;
        fetch.components=(semantic>>16u)&0xfu;
        if ((semantic & (3u<<25u))!=0u || fetch.components==0u || fetch.components>4u ||
            fetch.register_start+fetch.components>256u)
            return fail("unsupported AGC static vertex semantic");
        if (!read_at(attrib_table,fetch.semantic*4u,&attribute,4u) ||
            !read_at(buffer_table,(attribute&31u)*16u,fetch.descriptor.data(),16u))
            return fail("unreadable AGC vertex attribute or buffer");
        const auto vertex_format=(attribute>>5u)&0x1ffu;
        if (vertex_format!=0u) {
            const auto buffer_format=vertex_format>>2u;
            const auto components=Gen5BufferFormatComponents(buffer_format);
            if (!components || (vertex_format&3u)!=components-1u)
                return fail("unsupported AGC vertex attribute format");
            fetch.descriptor[3]=(fetch.descriptor[3]&~(0x7f000u|0xfffu)) |
                                  (buffer_format<<12u) | 0xfacu;
        }
        const auto base=std::uint64_t(fetch.descriptor[0]) |
                        (std::uint64_t(fetch.descriptor[1]&0xffffu)<<32u);
        const auto offset=(attribute>>14u)&0xfffu;
        if (base>0xffffffffffffull-offset) return fail("AGC vertex address overflow");
        const auto address=base+offset;
        fetch.descriptor[0]=std::uint32_t(address);
        fetch.descriptor[1]=(fetch.descriptor[1]&0xffff0000u)|std::uint32_t(address>>32u);
        fetch.fetch_index=(attribute>>26u)&1u;
        next.attributes.push_back(fetch);
    }
    output=std::move(next);
    return true;
}

}
