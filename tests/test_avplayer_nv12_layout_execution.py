"""Execute the decoder's NV12 copier against padded GPU storage and write leases."""
import os,subprocess,tempfile,unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command
ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('LSX4_NV12_SOURCE',ROOT/'funnel-arm/src/core/libraries/avplayer/avplayer_source.cpp'))
def extract(s,signature):
 a=s.index(signature);p=s.index('{',a);q=p+1;depth=1
 while depth:depth+=(s[q]=='{')-(s[q]=='}');q+=1
 return s[a:q]
PRE=r'''
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>
using u8=std::uint8_t;using u32=std::uint32_t;using s32=std::int32_t;using u64=std::uint64_t;using VAddr=std::uintptr_t;
#define ASSERT(x) do{if(!(x))throw std::runtime_error(#x);}while(0)
namespace Common {template<class T,class U>constexpr T AlignUp(T x,U a){return(x+T(a)-1)&~(T(a)-1);}}
struct AVFrame{int width,height;u8*data[2];int linesize[2];};
std::vector<int>events;VAddr lease_address;u32 lease_size;
namespace VideoCore {
struct PageManager{
 static void PrepareBulkGuestWrite(VAddr a,u32 n){events.push_back(1);lease_address=a;lease_size=n;}
 static void EnterBulkGuestWrite(VAddr a,u32 n){ASSERT(a==lease_address&&n==lease_size);events.push_back(2);}
 static void LeaveBulkGuestWrite(VAddr a,u32 n){ASSERT(a==lease_address&&n==lease_size);events.push_back(4);}
};
int*ResolveBulkGuestWriteThreadState(){return nullptr;}
void BeginBulkGuestWrite(int*,VAddr a,u32 n){ASSERT(a==lease_address&&n==lease_size);events.push_back(3);}
void EndBulkGuestWrite(int*){events.push_back(5);}
}
template<class F>struct Exit{F f;~Exit(){f();}};
struct ExitMaker{template<class F>Exit<F>operator+(F f){return{f};}};
#define SCOPE_EXIT auto scope_exit=ExitMaker{}+[&]()
#define __ANDROID__ 1
void require(bool ok,const char*s){if(!ok)throw std::runtime_error(s);}
'''
MAIN=r'''
int main(){try{
 unsigned cases=0;
 for(auto wh:std::vector<std::pair<int,int>>{{1440,810},{1920,1080},{1280,720},{720,480},{63,17},{65,33},{1,1},{3840,2160}}){
  auto[w,h]=wh;u32 pitch=(w+63)&~63,rows=(h+15)&~15,bytes=pitch*rows*3/2,cw=(w+1)&~1,ch=(h+1)/2;
  for(int padding:{0,19}){
   std::vector<u8>y((w+padding)*h),uv((cw+padding)*ch);
   for(int row=0;row<h;++row)for(int x=0;x<w;++x)y[row*(w+padding)+x]=u8(1+(row*17+x)%253);
   for(unsigned row=0;row<ch;++row)for(unsigned x=0;x<cw;++x)uv[row*(cw+padding)+x]=u8(1+(row*13+x*3)%253);
   AVFrame f{w,h,{y.data(),uv.data()},{w+padding,int(cw)+padding}};
   std::vector<u8>dst(bytes+64,0xa7);events.clear();COPY_CALL;
   for(int row=0;row<h;++row)require(std::memcmp(dst.data()+row*pitch,y.data()+row*(w+padding),w)==0,"luma stride mismatch");
   for(unsigned row=0;row<ch;++row)require(std::memcmp(dst.data()+pitch*rows+row*pitch,uv.data()+row*(cw+padding),cw)==0,"chroma base/stride mismatch");
   require(std::all_of(dst.begin()+bytes,dst.end(),[](u8 x){return x==0xa7;}),"writes past framebuffer capacity");
   require(lease_size==bytes&&lease_address==reinterpret_cast<VAddr>(dst.data()),"lease must cover padded bytes");
   require(events==std::vector<int>{1,2,3,4,5},"bulk write lease order");
   ++cases;
  }
 }
 EXTRA_CHECKS
 std::cout<<"PASS "<<cases<<" NV12 layouts, independent source strides and exact write leases\n";
 return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class AvPlayerNv12LayoutExecution(unittest.TestCase):
 def test_real_nv12_copy(self):
  s=SOURCE.read_text();new='static Nv12Layout GetNv12Layout(' in s
  helper=extract(s,'struct Nv12Layout')+';\n'+extract(s,'static Nv12Layout GetNv12Layout(')if new else ''
  body=extract(s,'static void CopyNV12Data(')
  extra='''std::vector<u8> a(4096,0x77),p(4096);AVFrame f{64,32,{p.data(),p.data()},{64,64}};bool rejected=false;events.clear();try{CopyNV12Data(a.data(),f,1);}catch(...){rejected=true;}require(rejected&&events.empty()&&a[0]==0x77,"undersized buffer must reject before write lease");
  for(auto wh:std::vector<std::pair<int,int>>{{0,1},{1,0},{-1,2},{2147483647,2147483647}}){rejected=false;try{GetNv12Layout(wh.first,wh.second);}catch(...){rejected=true;}require(rejected,"invalid or overflow layout accepted");}''' if new else ''
  main=MAIN.replace('COPY_CALL','CopyNV12Data(dst.data(),f,bytes)'if new else 'CopyNV12Data(dst.data(),f,true)').replace('EXTRA_CHECKS',extra)
  cc,env,msvc=compiler_command()
  with tempfile.TemporaryDirectory(prefix='av-nv12-')as tmp:
   d=Path(tmp);src=d/'test.cpp';exe=d/('test.exe'if os.name=='nt'else'test');src.write_text(PRE+helper+body+main)
   args=cc+[str(src),'/Fe:'+str(exe)]if msvc else cc+[str(src),'-o',str(exe)]
   r=subprocess.run(args,cwd=d,env=env,capture_output=True,text=True,timeout=120);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   r=subprocess.run([str(exe)],cwd=d,capture_output=True,text=True,timeout=30);self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertIn('PASS 16 NV12 layouts',r.stdout)
if __name__=='__main__':unittest.main()
