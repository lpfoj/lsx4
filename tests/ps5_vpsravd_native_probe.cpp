
#include "executor/ps5_desktop/runtime_api.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <sys/mman.h>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    auto* lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) { puts(dlerror()); return 3; }
    auto init = reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_initialize)>(dlsym(lib,"executor_lsx4_ps5_runtime_initialize"));
    auto admit = reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_register_mapping)>(dlsym(lib,"executor_lsx4_ps5_runtime_register_mapping"));
    auto execute = reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_execute)>(dlsym(lib,"executor_lsx4_ps5_runtime_execute"));
    auto status = reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_status)>(dlsym(lib,"executor_lsx4_ps5_runtime_status"));
    if (!init || !admit || !execute) return 4;
    Lsx4Ps5RuntimeConfig cfg{}; if (init(&cfg)) return 5;
    auto* mem = static_cast<unsigned char*>(mmap(reinterpret_cast<void*>(0x7000000000ull),
        0x10000,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));
    if (mem == MAP_FAILED) return 6;
    const auto base = reinterpret_cast<std::uint64_t>(mem);
    Lsx4Ps5GuestMapping map{}; map.guest_address=base; map.byte_count=0x10000;
    map.protection=7; map.label="isolated-vpsravd-oracle";
    if (admit(&map)) return 7;


    constexpr unsigned char shifts[4][5] = {
        {0xc4,0xe2,0x11,0x46,0xe2}, {0xc4,0x62,0x11,0x46,0xea},
        {0xc4,0xe2,0x11,0x46,0xd2}, {0xc4,0xe2,0x11,0x46,0x21}};
    unsigned failures=0, cases=0;
    for (unsigned wide=0;wide<2;++wide) for (unsigned variant=0;variant<4;++variant) {
        auto* code=mem+(wide*4+variant)*128; auto* p=code;
        const auto emit=[&](std::initializer_list<unsigned char> b){for(auto v:b)*p++=v;};
        emit({0xc5,0x7e,0x6f,0x2f});
        emit({0xc5,0xfe,0x6f,0x16});
        emit({0xc5,0xfe,0x6f,0x26});
        emit({0x31,0xc0,0x85,0xc0,0x9c,0x58,0x48,0x89,0x42,0x20});
        for(unsigned i=0;i<5;++i)*p++=shifts[variant][i]|(i==2&&wide?4:0);
        emit({0x9c,0x58,0x48,0x89,0x42,0x28});
        if(variant==1) emit({0xc5,0x7e,0x7f,0x2a});
        else if(variant==2) emit({0xc5,0xfe,0x7f,0x12});
        else emit({0xc5,0xfe,0x7f,0x22});
        emit({0xb8,0,0,0,0,0xc3});
        for(unsigned trial=0;trial<9;++trial) {
            constexpr std::uint32_t values[]={0x80000000,0x7fffffff,0xffffffff,0,0x87654321,1,0x55555555,0xaaaaaaaa};
            constexpr std::uint32_t counts[]={0,1,15,30,31,32,255,0x80000000,0xffffffff};
            std::array<std::uint32_t,8> expected{}, shift{};
            for(unsigned i=0;i<8;++i) {
                shift[i]=counts[(i+trial)%9];
                auto v=values[i];for(unsigned j=0;j<std::min(shift[i],32u);++j)v=(v>>1)|(v&0x80000000);
                expected[i]=wide||i<4?v:0;
            }
            std::memcpy(mem+0x1001,values,32);std::memcpy(mem+0x1103,shift.data(),32);
            std::memset(mem+0x1200,0xa5,64);
            Lsx4Ps5GuestEntry e{};e.address=reinterpret_cast<std::uint64_t>(code);e.argument_count=4;
            e.arguments[0]=base+0x1001;e.arguments[1]=base+0x1103;e.arguments[2]=base+0x1200;e.arguments[3]=base+0x1103;
            e.stack_base=base+0x4000;e.stack_size=0xc000;
            Lsx4Ps5GuestResult out{};const auto rc=execute(&e,&out);
            std::uint64_t flags0{},flags1{};std::memcpy(&flags0,mem+0x1220,8);std::memcpy(&flags1,mem+0x1228,8);
            ++cases;
            if(rc||out.status||std::memcmp(expected.data(),mem+0x1200,32)||flags0!=flags1) {
                ++failures;std::printf("FAIL width=%u variant=%u trial=%u rc=%d/%d flags=%llx/%llx\n",
                    wide?256:128,variant,trial,rc,out.status,(unsigned long long)flags0,(unsigned long long)flags1);
                if(status) puts(status());
            }
        }
    }
    std::printf("VPSRAVD actual Current-JIT cases=%u failures=%u\n",cases,failures);
    return failures?8:0;
}
