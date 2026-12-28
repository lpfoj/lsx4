"""Execute actual bounded audit: off by default, exact artifact comparisons only."""
from pathlib import Path
import unittest
from tests import test_ps5_shader_program_borrow_execution as support

ROOT = Path(__file__).resolve().parents[1]


class ShaderReuseAudit(support.ShaderProgramBorrow):
    def test_actual_audit_is_bounded_and_does_not_change_identity(self):
        source = support.SOURCE.read_text()
        audit = source[source.index('bool ShaderReuseAuditSelected('):
                       source.index('#endif\n// Reuse only the compiled program')]
        fixture = self.cache_fixture().replace('class Gen5ShaderReuseCache {', audit + '\nclass Gen5ShaderReuseCache {')
        stub = r'''
#define __ANDROID__ 1
#define ANDROID_LOG_INFO 4
#include <cstdarg>
#include <cstdio>
#include <string>
#include <vector>
std::vector<std::string> logs;
int __android_log_print(int,const char*,const char* format,...){
 char text[2048];va_list args;va_start(args,format);
 vsnprintf(text,sizeof(text),format,args);va_end(args);logs.emplace_back(text);return 0;
}
'''
        self.execute(stub + fixture + r'''
int main(){
 Gen5ComputeCompileRequest r;std::array<unsigned,4> code{1,2,3,4};r.code=code;
 r.stage=Gen5ShaderStage::Vertex;r.shader_address=0x6ba43c100;
 r.vertex_fetch.embedded=true;r.vertex_fetch.attributes.push_back({});
 std::vector<unsigned> artifact{0x7230203,1,2};
 AuditColdShader(r,artifact);assert(logs.empty()); // default OFF
 r.audit_shader_reuse=true;
 AuditColdShader(r,artifact);assert(logs[0].find("same_code=0 same_spv=0")!=std::string::npos);
 const auto old_key=Gen5ShaderReuseKey(r);++r.vertex_fetch.attributes[0].descriptor[2];
 assert(Gen5ShaderReuseKey(r)!=old_key); // audit does not relax extent identity
 AuditColdShader(r,artifact);
 bool exact=false,diff=false;
 for(const auto& line:logs){
  exact|=line.find("same_code=1 same_spv=1 same_key=0")!=std::string::npos;
  diff|=line.find("key-diff n=1")!=std::string::npos;
 }assert(exact&&diff);
 code[2]=99;AuditColdShader(r,artifact); // complete code equality, not sparse hash
 bool mutation=false;
 for(const auto& line:logs)mutation|=line.find("cold n=2")!=std::string::npos&&line.find("same_code=0")!=std::string::npos;
 assert(mutation);
 for(unsigned i=0;i<100;++i)AuditColdShader(r,artifact);
 const auto count=logs.size();AuditColdShader(r,artifact);assert(logs.size()==count);
 r.shader_address=0x123400;assert(ShaderReuseAuditSelected(r));
 for(unsigned address=1;address<=20;++address){r.shader_address=address;AuditColdShader(r,artifact);}
 const auto bounded=logs.size();
 r.shader_address=999;AuditColdShader(r,artifact);assert(logs.size()==bounded);
 r.shader_address=0x6ba43c100;r.stage=Gen5ShaderStage::Pixel;assert(!ShaderReuseAuditSelected(r));
}
''')


if __name__ == '__main__':
    unittest.main()
