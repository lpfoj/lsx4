
#include "executor/ps5_desktop/runtime_api.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <sys/mman.h>
#include <initializer_list>
struct Record {
    std::array<std::uint64_t,2> left,right,expected;
    std::uint32_t mxcsr,result_mxcsr,control,reserved;
};
int main(int argc,char**argv){
    if(argc!=3)return 2;
    auto*lib=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);if(!lib){puts(dlerror());return 3;}
    auto init=reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_initialize)>(dlsym(lib,"executor_lsx4_ps5_runtime_initialize"));
    auto admit=reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_register_mapping)>(dlsym(lib,"executor_lsx4_ps5_runtime_register_mapping"));
    auto execute=reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_execute)>(dlsym(lib,"executor_lsx4_ps5_runtime_execute"));
    auto status=reinterpret_cast<decltype(&executor_lsx4_ps5_runtime_status)>(dlsym(lib,"executor_lsx4_ps5_runtime_status"));
    if(!init||!admit||!execute)return 4;
    Lsx4Ps5RuntimeConfig cfg{};if(init(&cfg))return 5;
    auto*mem=static_cast<unsigned char*>(mmap(reinterpret_cast<void*>(0x7000000000ull),0x10000,
        PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));if(mem==MAP_FAILED)return 6;
    auto base=reinterpret_cast<std::uint64_t>(mem);
    Lsx4Ps5GuestMapping mapping{ };mapping.guest_address=base;mapping.byte_count=0x10000;
    mapping.protection=7;mapping.label="isolated-dppd-oracle";if(admit(&mapping))return 7;
    for(unsigned control=0;control<2;++control)for(unsigned variant=0;variant<5;++variant){
        auto*p=mem+(control*5+variant)*128;
        auto emit=[&](std::initializer_list<unsigned char>b){for(auto v:b)*p++=v;};
        emit({0xc5,0x7e,0x6f,0x07,0xc5,0xfe,0x6f,0x36,0xc5,0x7e,0x6f,0x0f});
        emit({0x41,0x0f,0xae,0x10});
        emit({0x31,0xc0,0x85,0xc0,0x9c,0x58,0x48,0x89,0x42,0x20});
        if(variant==4)emit({0x66,0x44,0x0f,0x3a,0x41,0xc6});
        else if(variant==2)emit({0xc4,0xe3,0x39,0x41,0xf6});
        else emit({0xc4,0x63,0x39,0x41,static_cast<unsigned char>(variant==1?0xc6:variant==3?0x09:0xce)});
        *p++=control?0x33:0x31;
        emit({0x9c,0x58,0x48,0x89,0x42,0x28,0x41,0x0f,0xae,0x58,0x04});
        if(variant==1||variant==4)emit({0xc5,0x7e,0x7f,0x02});
        else if(variant==2)emit({0xc5,0xfe,0x7f,0x32});
        else emit({0xc5,0x7e,0x7f,0x0a});
        emit({0xb8,0,0,0,0,0xc3});
    }
    FILE*f=fopen(argv[2],"rb");if(!f)return 8;
    Record r{};unsigned cases=0,failures=0;
    while(fread(&r,sizeof(r),1,f)==1){
        if(r.control!=0x31&&r.control!=0x33)continue;
        for(unsigned variant=0;variant<5;++variant){
            std::memcpy(mem+0x2001,r.left.data(),16);std::memcpy(mem+0x2011,r.right.data(),16);
            std::memcpy(mem+0x2103,r.right.data(),16);std::memset(mem+0x2113,0x53,16);
            std::memset(mem+0x2200,0xa5,64);std::memcpy(mem+0x2300,&r.mxcsr,4);
            Lsx4Ps5GuestEntry e{};e.address=base+((r.control==0x33?5:0)+variant)*128;
            e.argument_count=5;e.arguments[0]=base+0x2001;e.arguments[1]=base+0x2103;
            e.arguments[2]=base+0x2200;e.arguments[3]=base+0x2103;e.arguments[4]=base+0x2300;
            e.stack_base=base+0x4000;e.stack_size=0xc000;
            Lsx4Ps5GuestResult result{};auto rc=execute(&e,&result);
            std::array<std::uint64_t,4> expected{r.expected[0],r.expected[1],0,0};
            if(variant==4){expected[2]=r.right[0];expected[3]=r.right[1];}
            std::uint64_t flags0{},flags1{};std::uint32_t mx{};
            std::memcpy(&flags0,mem+0x2220,8);std::memcpy(&flags1,mem+0x2228,8);std::memcpy(&mx,mem+0x2304,4);
            ++cases;
            if(rc||result.status||std::memcmp(mem+0x2200,expected.data(),32)||flags0!=flags1||mx!=r.result_mxcsr){
                if(failures++<12){std::printf("FAIL case=%u variant=%u imm=%02x mx=%x expectedmx=%x rc=%d/%d\n",
                    cases,variant,r.control,mx,r.result_mxcsr,rc,result.status);if(status)puts(status());}
            }
        }
    }
    fclose(f);std::printf("DPPD/VDPPD actual Current-JIT cases=%u failures=%u\n",cases,failures);
    return failures?9:0;
}
