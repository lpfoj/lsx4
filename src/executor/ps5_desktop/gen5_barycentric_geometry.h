// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <initializer_list>
#include <map>
#include <span>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {




struct Gen5GeometryLimits {
    std::uint32_t input_components{}, output_components{}, total_output_components{};
    std::uint32_t output_vertices{}, fragment_input_components{};
};
struct Gen5GeometryBridge {
    std::vector<std::uint32_t> pixel, geometry;
    std::uint32_t input_components{}, output_components{}, fragment_components{};
};
namespace BaryGeometryDetail {
using Words = std::vector<std::uint32_t>;
inline void Emit(Words& out, std::uint32_t op, std::initializer_list<std::uint32_t> args) {
    out.push_back((std::uint32_t(args.size()+1)<<16)|op);
    out.insert(out.end(),args.begin(),args.end());
}
struct Node {
    std::uint32_t op{}, type{}, element{}, size{}, storage{}, location=UINT32_MAX;
    std::uint32_t builtin=UINT32_MAX;
    bool flat{}, no_perspective{}, per_vertex{}, special{}, position_member{}, block{};
};
struct Module {
    std::vector<Words> instructions;
    std::map<std::uint32_t,Node> nodes;
    std::vector<std::uint32_t> variables;
    bool Parse(std::span<const std::uint32_t> code, std::uint32_t stage) {
        if(code.size()<5 || code.size()>1048576 || code[0]!=0x07230203u ||
           !code[3] || code[3]>1048576) return false;
        bool entry=false, function=false;
        for(std::size_t at=5;at<code.size();) {
            auto count=code[at]>>16, op=code[at]&0xffff;
            if(!count || count>code.size()-at)return false;
            Words w(code.begin()+at,code.begin()+at+count);at+=count;
            if(op==15) {if(count<5 || w[1]!=stage || entry)return false;entry=true;}
            if(op==54)function=true;
            if(op==71) {
                if(count<3 || w[1]>=code[3])return false;
                auto& n=nodes[w[1]];
                if(w[2]==30 || w[2]==11) {
                    if(count!=4)return false;
                    (w[2]==30?n.location:n.builtin)=w[3];
                } else if(w[2]==14)n.flat=true;
                else if(w[2]==13)n.no_perspective=true;
                else if(w[2]==5285)n.per_vertex=true;
                else if(w[2]==2)n.block=true;
                else if(w[2]==16 || w[2]==17 || w[2]==31 || w[2]==32)n.special=true;
            }
            if(op==72 && count==5 && w[3]==11) {
                if(w[1]>=code[3])return false;
                if(w[2]==0 && w[4]==0)nodes[w[1]].position_member=true;
                else nodes[w[1]].special=true;
            }
            if((op==22 && count==3) || (op==23 && count==4) ||
               (op==28 && count==4) || (op==30 && count>=2) ||
               (op==32 && count==4) || (op==43 && count==4) ||
               (op==59 && count==4 && !function)) {
                const auto id=(op==43 || op==59)?w[2]:w[1];
                if(!id || id>=code[3])return false;
                auto& n=nodes[id];n.op=op;
                if(op==22)n.size=w[2];
                if(op==23 || op==28){n.element=w[2];n.size=w[3];}
                if(op==30){n.size=count-2;n.element=count==3?w[2]:0;}
                if(op==32){n.storage=w[2];n.element=w[3];}
                if(op==43)n.size=w[3];
                if(op==59){n.type=w[1];n.storage=w[3];variables.push_back(id);}
            }

            if(op==74 || op==75)return false;
            instructions.push_back(std::move(w));
        }
        return entry;
    }
    const Node& Get(std::uint32_t id) const {
        static const Node missing{};auto it=nodes.find(id);return it==nodes.end()?missing:it->second;
    }
    bool FloatVector(std::uint32_t id,std::uint32_t count) const {
        const auto& n=Get(id);const auto& f=Get(n.element);
        return n.op==23 && n.size==count && f.op==22 && f.size==32;
    }
    std::uint32_t Pointee(const Node& var)const {
        const auto& p=Get(var.type);return p.op==32 && p.storage==var.storage?p.element:0;
    }
};
}

inline bool LowerGen5BarycentricsWithGeometry(
    std::span<const std::uint32_t> vertex, std::span<const std::uint32_t> pixel,
    std::uint32_t primitive, const Gen5GeometryLimits& limits,
    Gen5GeometryBridge& output, std::string& error) {
    using namespace BaryGeometryDetail;
    const auto fail=[&](const char* reason){error=reason;return false;};
    if(primitive!=4 && primitive!=5 && primitive!=6)return fail("barycentric-geometry-topology");
    Module vs,ps;
    if(!vs.Parse(vertex,0) || !ps.Parse(pixel,4))return fail("barycentric-geometry-module");
    std::map<std::uint32_t,std::uint32_t> exports;
    bool position=false;
    for(auto id:vs.variables) {
        const auto& v=vs.Get(id);if(v.storage!=3)continue;
        const auto type=vs.Pointee(v);const auto& t=vs.Get(type);
        if(v.location!=UINT32_MAX) {
            if(v.location>=32 || !vs.FloatVector(type,4) || v.special ||
               !exports.emplace(v.location,id).second)return fail("barycentric-geometry-vertex-interface");
        } else if(t.op==30 && t.size==1 && t.position_member && t.block && !t.special &&
                  vs.FloatVector(t.element,4) && !position)position=true;
        else return fail("barycentric-geometry-vertex-builtin");
    }
    if(!position)return fail("barycentric-geometry-position");
    struct Input {std::uint32_t id,source,location,builtin;bool array,flat,np;};
    std::vector<Input> inputs;
    std::uint32_t locations=0, manual=0;
    std::map<std::uint32_t,std::uint32_t> source_variables;
    for(auto id:ps.variables) {
        const auto& p=ps.Get(id);if(p.storage!=1)continue;
        const auto type=ps.Pointee(p);
        if(p.builtin==5286 || p.builtin==5287) {
            if(!ps.FloatVector(type,3) || p.special || p.per_vertex || p.flat)
                return fail("barycentric-geometry-barycentric-interface");
            inputs.push_back({id,0,locations++,p.builtin,false,false,p.builtin==5287});
            continue;
        }
        if(p.location==UINT32_MAX) {

            if(p.builtin==UINT32_MAX || p.builtin==7 || p.builtin==9 || p.builtin==10 || p.per_vertex)
                return fail("barycentric-geometry-fragment-builtin");
            continue;
        }



        if(p.flat)return fail("barycentric-geometry-flat-provoking-vertex");
        if(p.special || p.location>=32 || !exports.contains(p.location))
            return fail("barycentric-geometry-fragment-interface");
        const auto& t=ps.Get(type);
        if(p.per_vertex) {
            if(t.op!=28 || ps.Get(t.size).op!=43 || ps.Get(t.size).size!=3 ||
               !ps.FloatVector(t.element,4) || p.flat || p.no_perspective)
                return fail("barycentric-geometry-array-interface");
            ++manual;
        } else if(!ps.FloatVector(type,4))return fail("barycentric-geometry-parameter-type");
        inputs.push_back({id,p.location,locations,UINT32_MAX,p.per_vertex,p.flat,p.no_perspective});
        locations+=p.per_vertex?3:1;
        source_variables.emplace(p.location,0);
    }
    if(!manual)return fail("barycentric-geometry-no-manual-input");
    const auto in_components=4u+4u*std::uint32_t(source_variables.size());
    const auto fragment_components=4u*locations, out_components=fragment_components+4u;
    if(in_components>limits.input_components || out_components>limits.output_components ||
       out_components*3u>limits.total_output_components || limits.output_vertices<3 ||
       fragment_components>limits.fragment_input_components)
        return fail("barycentric-geometry-device-limits");


    Words lowered(pixel.begin(),pixel.begin()+5);
    const std::string extension="SPV_KHR_fragment_shader_barycentric";
    for(auto w:ps.instructions) {
        auto op=w[0]&0xffff;
        if(op==17 && w.size()==2 && w[1]==5284)continue;
        if(op==10 && w.size()>1 && (w.size()-1)*4>=extension.size()+1 &&
           std::memcmp(w.data()+1,extension.c_str(),extension.size()+1)==0)continue;
        if(op==71 && w.size()>=3) {
            auto it=std::find_if(inputs.begin(),inputs.end(),[&](const auto& p){return p.id==w[1];});
            if(it!=inputs.end()) {
                if(w[2]==30)w[3]=it->location;
                if(w[2]==5285){w[2]=14;}
                if(w[2]==11 && it->builtin!=UINT32_MAX) {
                    w[2]=30;w[3]=it->location;
                    if(it->np)Emit(lowered,71,{it->id,13});
                }
            }
        }
        lowered.insert(lowered.end(),w.begin(),w.end());
    }

    std::uint32_t next=1;
    const auto id=[&]{return next++;};
    const auto void_t=id(), float_t=id(), uint_t=id(), vec3=id(), vec4=id(), fn_t=id();
    const auto zero=id(), one=id(), two=id(), three=id(), float0=id(), float1=id();
    const auto array=id(), block=id(), blocks=id();
    const auto in_array_ptr=id(), in_block_ptr=id(), in_vec_ptr=id();
    const auto out_array_ptr=id(), out_block_ptr=id(), out_vec_ptr=id(), out_bary_ptr=id();
    const auto in_position=id(), out_position=id(), entry=id();
    std::array<std::uint32_t,3> weights{id(),id(),id()};
    const std::array indices{zero,one,two};
    Words annotation,types,body,interface{in_position,out_position};
    Emit(annotation,71,{block,2});Emit(annotation,72,{block,0,11,0});
    Emit(types,19,{void_t});Emit(types,22,{float_t,32});Emit(types,21,{uint_t,32,0});
    Emit(types,23,{vec3,float_t,3});Emit(types,23,{vec4,float_t,4});Emit(types,33,{fn_t,void_t});
    for(unsigned i=0;i<3;++i)Emit(types,43,{uint_t,indices[i],i});
    Emit(types,43,{uint_t,three,3});Emit(types,43,{float_t,float0,0});Emit(types,43,{float_t,float1,0x3f800000});
    for(unsigned i=0;i<3;++i)Emit(types,44,{vec3,weights[i],i==0?float1:float0,i==1?float1:float0,i==2?float1:float0});
    Emit(types,28,{array,vec4,three});Emit(types,30,{block,vec4});Emit(types,28,{blocks,block,three});
    Emit(types,32,{in_array_ptr,1,array});Emit(types,32,{in_block_ptr,1,blocks});Emit(types,32,{in_vec_ptr,1,vec4});
    Emit(types,32,{out_array_ptr,3,array});Emit(types,32,{out_block_ptr,3,block});
    Emit(types,32,{out_vec_ptr,3,vec4});Emit(types,32,{out_bary_ptr,3,vec3});
    Emit(types,59,{in_block_ptr,in_position,1});Emit(types,59,{out_block_ptr,out_position,3});
    for(auto& [location,var]:source_variables) {
        var=id();Emit(types,59,{in_array_ptr,var,1});Emit(annotation,71,{var,30,location});interface.push_back(var);
    }
    std::vector<std::uint32_t> outputs;
    for(const auto& p:inputs) {
        const auto var=id();outputs.push_back(var);interface.push_back(var);
        Emit(types,59,{p.builtin!=UINT32_MAX?out_bary_ptr:p.array?out_array_ptr:out_vec_ptr,var,3});
        Emit(annotation,71,{var,30,p.location});
        if(p.array || p.flat)Emit(annotation,71,{var,14});
        else if(p.np)Emit(annotation,71,{var,13});
    }
    Emit(body,54,{void_t,entry,0,fn_t});Emit(body,248,{id()});
    const auto load_vertex=[&](std::uint32_t var,std::uint32_t index) {
        const auto ptr=id(),value=id();Emit(body,65,{in_vec_ptr,ptr,var,index});
        Emit(body,61,{vec4,value,ptr});return value;
    };

    for(unsigned vertex_index=0;vertex_index<3;++vertex_index) {
        const auto ptr=id(),pos=id(),out=id();
        Emit(body,65,{in_vec_ptr,ptr,in_position,indices[vertex_index],zero});
        Emit(body,61,{vec4,pos,ptr});Emit(body,65,{out_vec_ptr,out,out_position,zero});Emit(body,62,{out,pos});
        for(std::size_t j=0;j<inputs.size();++j) {
            const auto& p=inputs[j];const auto var=outputs[j];
            if(p.builtin!=UINT32_MAX)Emit(body,62,{var,weights[vertex_index]});
            else if(p.array) {
                for(unsigned k=0;k<3;++k) {
                    const auto value=load_vertex(source_variables.at(p.source),indices[k]),dest=id();
                    Emit(body,65,{out_vec_ptr,dest,var,indices[k]});Emit(body,62,{dest,value});
                }
            } else Emit(body,62,{var,load_vertex(source_variables.at(p.source),indices[vertex_index])});
        }
        Emit(body,218,{});
    }
    Emit(body,219,{});Emit(body,253,{});Emit(body,56,{});
    Words geometry{0x07230203u,0x00010300u,0,next,0};
    Emit(geometry,17,{1});Emit(geometry,17,{2});Emit(geometry,14,{0,1});
    geometry.push_back((std::uint32_t(5+interface.size())<<16)|15);
    geometry.insert(geometry.end(),{3,entry,0x6e69616du,0});geometry.insert(geometry.end(),interface.begin(),interface.end());
    Emit(geometry,16,{entry,22});
    Emit(geometry,16,{entry,29});
    Emit(geometry,16,{entry,26,3});Emit(geometry,16,{entry,0,1});
    for(const auto* section:{&annotation,&types,&body})geometry.insert(geometry.end(),section->begin(),section->end());
    output={std::move(lowered),std::move(geometry),in_components,out_components,fragment_components};
    error.clear();return true;
}
}
