
#pragma once
#include <cstring>
#include <cstdio>
#include <cstdlib>
extern "C" int executor_lsx4_runtime_set_managed_optimization(int,int);
extern "C" int executor_lsx4_runtime_set_render_scale_percent(int);
namespace AndroidManagedLaunch {
struct Call { int option,enabled; };
struct Profile { const char* title; const Call* calls; unsigned count; int scale; };
inline constexpr Call calls0[]={{5,0},{4,0},{10,0},{9,0},{8,0},{7,0},{11,0},{6,0},{12,0},{3,0},{2,0},{1,0},{13,0},{14,0},{15,0},{17,0},{16,0},{18,0},{19,0},{21,0},{20,0},{1,1},{7,1},{8,1},{9,1},{10,1},{11,1},{15,1},{16,1},{18,1},{17,1},{19,1},{20,1},{21,1}};
inline constexpr Call calls1[]={{5,0},{4,0},{10,0},{9,0},{8,0},{7,0},{11,0},{6,0},{12,0},{3,0},{2,0},{1,0},{13,0},{14,0},{15,0},{17,0},{16,0},{18,0},{19,0},{1,1},{7,1},{8,1},{9,1},{10,1},{11,1},{15,1},{16,1},{18,1},{17,1},{19,1}};
inline constexpr Profile profiles[]={{"global",calls0,34,60},{"PPSA00000",calls1,30,60}};
inline const Profile& Find(const char* title) { for(const auto& p:profiles) if(!std::strcmp(p.title,title)) return p; if(!std::strncmp(title,"PPSA",4)) return Find("PPSA00000"); return profiles[0]; }
inline const char* Mode() { const char* m=std::getenv("LSX4_APPLE_MANAGED_LAUNCH"); return m?m:"options"; }
inline bool ApplyBeforeCpu(const char* title) {
const char* mode=Mode(); if(std::strcmp(mode,"off")==0) return true;
if(std::strcmp(mode,"options") && std::strcmp(mode,"full")) return false;
const auto& p=Find(title); for(unsigned i=0;i<p.count;++i) if(executor_lsx4_runtime_set_managed_optimization(p.calls[i].option,p.calls[i].enabled)<0) return false;
std::fprintf(stderr,"[APPLE_ANDROID_MANAGED_LAUNCH] mode=%s profile=%s calls=%u source=3e9d18bb139ba02c94b1801219142ba069df76e854a4f679e374ce47b031771c\n",mode,p.title,p.count); return true; }
inline bool ApplyScaleBeforeGame(const char* title) {
if(std::strcmp(Mode(),"full")) return true; const auto& p=Find(title);
const int result=executor_lsx4_runtime_set_render_scale_percent(p.scale);
std::fprintf(stderr,"[APPLE_ANDROID_SCENE_SCALE] requested=%d result=%d\n",p.scale,result);return result>=0; }
}
