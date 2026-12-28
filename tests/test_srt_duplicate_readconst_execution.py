"""Execute production SRT recipe construction with GVN-distinct uses at one offset."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class SrtDuplicateReadConst(unittest.TestCase):
    def test_all_aliases_receive_flags_and_nested_subtrees_survive(self):
        source = (ROOT / 'funnel-arm/src/shader_recompiler/ir/passes/flatten_extended_userdata_pass.cpp').read_text()
        info = source.split('struct PassInfo {', 1)[1].split('\n};', 1)[0]
        recipe = source.split('static void BuildSrtRecipeSubtree(', 1)[1].split('\nstatic void GenerateSrtProgram(', 1)[0]
        registration = re.search(r'                user_list\[inst.Arg\(1\).U32\(\)\].*;', source).group().strip()
        program = r'''
#include <cassert>
#include <cstdint>
#include <map>
#include <unordered_map>
#include <vector>
using u32=std::uint32_t; using s32=std::int32_t;
// The harness substitutes only containers and IR storage, not the walker logic.
namespace boost::container {
template<class K,class V> using flat_map=std::map<K,V>;
template<class K,class V,int N> using small_flat_map=std::map<K,V>;
template<class V,int N> using small_vector=std::vector<V>;
}
namespace Shader {
namespace IR {
using ScalarReg=u32;
struct Inst {
 u32 vn=0,offset=0,flags=0;
 struct ArgValue {u32 value;u32 U32()const{return value;}};
 ArgValue Arg(int)const{return {offset};}
 template<class T> void SetFlags(T value){flags=value;}
};
}
namespace Optimization {struct SrtGvnTable {u32 GetValueNumber(IR::Inst* i){return i->vn;}};}
struct PortableSrtCopy {u32 node,src_off_dw,dst_off_dw;};
struct PortableSrtNode {s32 parent;u32 ptr_off_dw;};
struct PersistentSrtInfo {
 std::vector<PortableSrtNode> portable_nodes;
 std::vector<PortableSrtCopy> portable_copies;
 u32 flattened_bufsize_dw=0;
 void PreparePortableLayout(){}
};
struct Info {PersistentSrtInfo srt_info;};
}
using namespace Shader;
constexpr u32 NUM_USER_DATA_REGS=16;
#define ASSERT(x) assert(x)
struct PassInfo {
''' + info + '\n};\nstatic void BuildSrtRecipeSubtree(' + recipe + r'''
void add(PassInfo& p,IR::Inst* root,IR::Inst& inst){
 auto& user_list=p.pointer_uses[root];
 __REGISTER__
}
int main(){
 // Same effective address, different GVN identities, including nested pointers.
 IR::Inst root{1},a{2,4},b{3,4},p{4,8},q{5,8},x{6,3},y{7,5};
 for(bool reverse:{false,true}){
  for(auto* i:{&a,&b,&p,&q,&x,&y})i->flags=0;
  PassInfo pass;Info info;pass.srt_roots[0]=&root;
  if(reverse){add(pass,&root,b);add(pass,&root,a);add(pass,&root,q);add(pass,&root,p);}
  else {add(pass,&root,a);add(pass,&root,b);add(pass,&root,p);add(pass,&root,q);}
  add(pass,&p,x);add(pass,&q,y);
  BuildSrtRecipe(info,pass);
  assert(a.flags==16 && b.flags==16);
  assert(p.flags==17 && q.flags==17);
  assert(x.flags>=18 && y.flags>=18 && x.flags!=y.flags);
  assert(info.srt_info.portable_nodes.size()==3);
  assert(info.srt_info.portable_copies.size()==4);
  assert(info.srt_info.flattened_bufsize_dw==20);
  // One physical root copy per offset, all nested values copied exactly once.
  u32 root_copies=0;for(auto c:info.srt_info.portable_copies)if(c.node==0)++root_copies;
  assert(root_copies==2);
 }
 // Unaliased shaders retain the exact original layout.
 PassInfo single;Info info;single.srt_roots[2]=&root;
 add(single,&root,a);add(single,&root,p);add(single,&p,x);
 BuildSrtRecipe(info,single);
 assert(a.flags==16 && p.flags==17 && x.flags==18);
 assert(info.srt_info.flattened_bufsize_dw==19);
 assert(info.srt_info.portable_copies.size()==3);
}
'''.replace('__REGISTER__', registration)
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-srt-aliases-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(program)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
