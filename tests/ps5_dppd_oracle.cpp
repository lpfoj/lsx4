
#include "executor/dynamic_translation/ps5_dot_product.h"
#include <cstdio>
#include <utility>

struct Record {
    std::array<std::uint64_t,2> left, right, expected;
    std::uint32_t mxcsr, result_mxcsr, control, reserved{};
};
static_assert(sizeof(Record)==64);

#if defined(__x86_64__) || defined(_M_X64)
template<unsigned Control> void oracle(Record& record) {
    const auto saved=_mm_getcsr();
    _mm_setcsr(record.mxcsr);
    const auto a=_mm_loadu_pd(reinterpret_cast<const double*>(record.left.data()));
    const auto b=_mm_loadu_pd(reinterpret_cast<const double*>(record.right.data()));
    const auto v=_mm_dp_pd(a,b,Control);
    _mm_storeu_pd(reinterpret_cast<double*>(record.expected.data()),v);
    record.result_mxcsr=_mm_getcsr();
    _mm_setcsr(saved);
}
template<std::size_t... I> constexpr auto functions(std::index_sequence<I...>) {
    return std::array{&oracle<I>...};
}
#endif

int main(int argc,char**argv) {
    using Executor::Jit::VectorSemantic::DotProductDoublePrecision;
    if(argc!=2)return 2;
    unsigned total=0,failures=0;
    const auto check=[&](const Record&r){
        auto mx=r.mxcsr; std::array<std::uint64_t,2> result{};
        const bool ok=DotProductDoublePrecision(result.data(),r.left.data(),r.right.data(),r.control,16,mx);
        ++total;
        if(!ok||result!=r.expected||mx!=r.result_mxcsr) {
            if(failures++<16)std::printf("FAIL #%u imm=%02x mx=%04x got=%llx/%llx flags=%x expected=%llx/%llx flags=%x\n",
                total,r.control,r.mxcsr,(unsigned long long)result[0],(unsigned long long)result[1],mx,
                (unsigned long long)r.expected[0],(unsigned long long)r.expected[1],r.result_mxcsr);
        }
    };
#if defined(__x86_64__) || defined(_M_X64)
    FILE*f=std::fopen(argv[1],"wbx");if(!f)return 3;
    constexpr auto native=functions(std::make_index_sequence<256>{});
    constexpr std::array<std::array<std::uint64_t,4>,12> inputs{{
        {0x3ff0000000000000,0x4000000000000000,0x4008000000000000,0x4010000000000000},
        {0x8000000000000000,0x8000000000000000,0x3ff0000000000000,0x3ff0000000000000},
        {0x3ff0000000000001,0xbff0000000000000,0x3feffffffffffffe,0x3ff0000000000000},
        {0x3ff0000000000000,0x3ca0000000000000,0x3ff0000000000000,0x3ff0000000000000},
        {0x7ff0000000000000,0xfff0000000000000,0x3ff0000000000000,0x3ff0000000000000},
        {0x7ff0000000000000,0x3ff0000000000000,0,0x3ff0000000000000},
        {0x7ff8000000000123,0x3ff0000000000000,0x3ff0000000000000,0x3ff0000000000000},
        {0x7ff0000000000123,0x3ff0000000000000,0x3ff0000000000000,0x3ff0000000000000},
        {1,0x000fffffffffffff,0x3ff0000000000000,0x3ff0000000000000},
        {0x0010000000000000,0,0x3fe0000000000000,0x3ff0000000000000},
        {0x0010000000000001,0,0x3fe0000000000000,0x3ff0000000000000},
        {0x7fefffffffffffff,0xffefffffffffffff,0x4000000000000000,0x4000000000000000}
    }};
    for(unsigned imm=0;imm<256;++imm)for(unsigned rounding=0;rounding<4;++rounding)
    for(unsigned denorm=0;denorm<4;++denorm)for(const auto& v:inputs){
        Record r{{v[0],v[1]},{v[2],v[3]}, {},0x1f80u|(rounding<<13)|((denorm&1)?0x40u:0)|((denorm&2)?0x8000u:0),0,imm};
        native[imm](r);check(r);if(std::fwrite(&r,sizeof(r),1,f)!=1)return 4;
    }
    std::fclose(f);
#else
    FILE*f=std::fopen(argv[1],"rb");if(!f)return 3;
    Record r{};while(std::fread(&r,sizeof(r),1,f)==1)check(r);
    if(std::ferror(f))return 4;std::fclose(f);
#endif

    const std::array<std::uint64_t,2> inf{0x7ff0000000000000,0},zero{};
    std::array<std::uint64_t,2> out{123,456},before=out;
    std::uint32_t mx=0x1f00;
    if(DotProductDoublePrecision(out.data(),inf.data(),zero.data(),0x11,16,mx)||out!=before||!(mx&1))++failures;
    if(DotProductDoublePrecision(out.data(),inf.data(),zero.data(),0x11,32,mx)||out!=before)++failures;
    std::printf("DPPD native x86 oracle cases=%u failures=%u\n",total,failures);
    return failures?8:0;
}
