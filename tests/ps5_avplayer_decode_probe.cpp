// SPDX-License-Identifier: GPL-2.0-or-later


#include "executor/ps5_desktop/avplayer_provider.h"
#include "executor/ps5_desktop/avplayer_abi.h"
#include <cassert>
#include <cstring>
#include <fstream>
#include <map>
#include <thread>
#include <vector>
#include <cstdio>
using namespace Lsx4::Ps5Desktop::AvPlayer;
struct Guest {
    std::map<std::uint64_t, std::vector<std::uint8_t>> memory;
    std::vector<std::uint8_t> movie;
    std::uint64_t next{0x100000}, player{}, event_count{};
    bool opened{}, reenter_close{}, fail_read{};
    bool expect_active{};
    unsigned allocs{}, frees{}, read_calls{};
    GuestAccess access;
    Guest(const char* path) {
        std::ifstream in(path, std::ios::binary);
        movie.assign(std::istreambuf_iterator<char>(in), {});
        assert(movie.size() > 100);
        access.read = [this](auto a, void* p, auto n) { auto* src = Span(a,n); if (!src) return false; std::memcpy(p,src,n); return true; };
        access.write = [this](auto a, const void* p, auto n) { auto* dst = Span(a,n); if (!dst) return false; std::memcpy(dst,p,n); return true; };
        access.writable = [this](auto a,auto n) { return Span(a,n) != nullptr; };
        access.call = [this](auto fn, auto a, auto& out) {
            out = 0;
            if (fn == 1 || fn == 3) {
                if (expect_active) assert(Call("UbQoYawOsfY",player)==1);
                out = Allocate(a[2]); ++allocs;
            }
            else if (fn == 2 || fn == 4) { assert(memory.erase(a[1]) == 1); ++frees; }
            else if (fn == 5) { assert(!opened); assert(Span(a[1],1)); opened = true; }
            else if (fn == 6) { assert(opened); opened = false; }
            else if (fn == 7) {
                ++read_calls; assert(opened); assert(a[2] <= movie.size());
                if (fail_read) { out = static_cast<std::uint64_t>(-1); return true; }
                auto n = std::min<std::uint64_t>(a[3], movie.size()-a[2]);
                assert(access.write(a[1], movie.data()+a[2], n)); out = n;
            } else if (fn == 8) { assert(opened); out = movie.size(); }
            else if (fn == 9) {
                ++event_count;
                if (a[1] == 2) {

                    assert(Call("hdTyRzCXQeQ", player) == 2);
                    if (reenter_close) assert(Call("NkJwDzKmIlw", player) == 0);
                }
                if (a[1] == 0x20) assert(Span(a[3],4));
            } else assert(false);
            return true;
        };
    }
    std::uint8_t* Span(std::uint64_t a, std::size_t n) {
        auto it = memory.upper_bound(a);
        if (it == memory.begin()) return nullptr;
        --it;
        const auto off = a-it->first;
        if (off > it->second.size() || n > it->second.size()-off) return nullptr;
        return it->second.data()+off;
    }
    std::uint64_t Allocate(std::size_t n) {
        auto a = next; next += (n + 255) / 256 * 256 + 256; memory[a].resize(n); return a;
    }
    template<class T> std::uint64_t Put(const T& value) {
        const auto a = Allocate(sizeof(value)); assert(access.write(a,&value,sizeof(value))); return a;
    }
    std::uint64_t Call(const char* nid, std::uint64_t a0=0, std::uint64_t a1=0, std::uint64_t a2=0) {
        std::array<std::uint64_t,6> a{a0,a1,a2}; std::uint64_t result{};
        assert(Dispatch(nid,a,result,access)); return result;
    }
    void Init() {
        InitData init{}; init.memory = {0,1,2,3,4}; init.file = {0,5,6,7,8}; init.event = {0,9}; init.framebuffers=3;
        player=Call("aS66RI0gGgo",Put(init)); assert(player != 0);
    }
    std::uint64_t Add() { const char path[]="/app0/test.mp4"; return Call("KMcEa+rHsIo",player,Put(path)); }
};
int main(int argc, char** argv) {
    assert(argc == 2);
    {
        Guest g(argv[1]); g.Init(); assert(g.Add()==0);
        assert(g.Call("hdTyRzCXQeQ",g.player)==2);
        auto info=g.Allocate(sizeof(StreamInfoEx));
        assert(g.Call("ctTAcF5DiKQ",g.player,0,info)==0);
        StreamInfoEx s{}; assert(g.access.read(info,&s,sizeof(s)));
        assert(s.type==1 && s.details.video.base.width==64 && s.details.video.base.height==48);
        assert(g.Call("ET4Gr-Uu07s",g.player)==0);
        g.expect_active=true;
        auto out=g.Allocate(sizeof(FrameInfoEx)); unsigned videos=0,audios=0;
        const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(8);
        while(g.Call("UbQoYawOsfY",g.player)) {
            assert(std::chrono::steady_clock::now()<deadline);
            assert(g.Call("JdksQu8pNdQ",g.player,0xdeadbeef)==0);
            if(g.Call("JdksQu8pNdQ",g.player,out)) {
                FrameInfoEx f{}; assert(g.access.read(out,&f,sizeof(f))); assert(f.data);
                assert(g.Span(f.data,f.details.video.pitch*f.details.video.base.height*3/2)); ++videos;
            }
            if(g.Call("Wnp1OVcrZgk",g.player,out)) {
                FrameInfo f{}; assert(g.access.read(out,&f,sizeof(f))); assert(f.details.audio.bytes>0);
                assert(g.Span(f.data,f.details.audio.bytes)); ++audios;
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
        assert(videos==20 && audios>20);
        g.expect_active=false;
        assert(g.Call("ET4Gr-Uu07s",g.player)==0);
        assert(g.Call("9y5v+fGN4Wk",g.player)==0);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==0);
        assert(g.Call("XC9wM+xULz8",g.player,500)==0);
        assert(g.Call("wwM99gjFf1Y",g.player)==500);


        assert(g.Call("JdksQu8pNdQ",g.player,0xdeadbeef)==0);
        assert(g.Call("Wnp1OVcrZgk",g.player,out)==0);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==1);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==0);
        assert(g.Call("wwM99gjFf1Y",g.player)==500);
        assert(g.Call("XC9wM+xULz8",g.player,0)==0);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==1);
        FrameInfoEx preview{}; assert(g.access.read(out,&preview,sizeof(preview)));
        assert(preview.timestamp==0 && preview.data);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==0);
        assert(g.Call("w5moABNwnRY",g.player)==0);
        assert(g.Call("ZC17w3vB5Lo",g.player)==0);
        assert(g.Call("JdksQu8pNdQ",g.player,out)==0);
        assert(g.Call("NkJwDzKmIlw",g.player)==0);
        assert(g.Call("NkJwDzKmIlw",g.player)!=0);
        assert(!g.opened && g.allocs==g.frees);
        std::printf("PASS decoded video=%u audio=%u reads=%u alloc/free=%u\n",videos,audios,g.read_calls,g.allocs);
    }
    {
        Guest g(argv[1]); g.Init(); g.reenter_close=true; assert(g.Add()==0);
        assert(!g.opened && g.allocs==g.frees && g.Call("UbQoYawOsfY",g.player)==0);
        std::puts("PASS READY callback closes own handle safely");
    }
    {
        Guest g(argv[1]); g.Init(); g.fail_read=true; assert(g.Add()!=0);
        assert(g.Call("UbQoYawOsfY",g.player)==0); assert(g.Call("ET4Gr-Uu07s",g.player)!=0);
        assert(g.Call("NkJwDzKmIlw",g.player)==0); assert(!g.opened && g.allocs==g.frees);
        std::puts("PASS IO failure is not successful playback/EOF");
    }
    Reset();
}
