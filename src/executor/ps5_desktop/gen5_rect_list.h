// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <initializer_list>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {




inline bool LowerGen5PositionRect(std::span<const std::uint32_t> source,
                                  std::vector<std::uint32_t>& output) {
    if (source.size()<5 || source.size()>1048576 || source[0]!=0x07230203u ||
        source[3]>1048576 || source[3]==0) return false;
    using Words=std::vector<std::uint32_t>;
    std::vector<Words> instructions;
    std::uint32_t entry=0, vertex_index=0, position=0, position_type=0;
    std::uint32_t int_type=0, float_type=0, vec4=0, bool_type=0, void_type=0, function_type=0;
    std::vector<std::array<std::uint32_t,3>> pointers;
    std::vector<std::array<std::uint32_t,3>> variables;
    std::vector<std::array<std::uint32_t,2>> structs;
    std::uint32_t position_struct=0;
    bool in_function=false;
    for (std::size_t at=5;at<source.size();) {
        const auto count=source[at]>>16, op=source[at]&0xffff;
        if (!count || count>source.size()-at) return false;
        Words w(source.begin()+at,source.begin()+at+count); at+=count;
        if (op==15) {if(count<4 || w[1]!=0 || entry) return false;entry=w[2];}
        if (op==16) return false;
        if (op==71 && count==4 && w[2]==11 && w[3]==42) vertex_index=w[1];
        if (op==72 && count==5 && w[2]==0 && w[3]==11 && w[4]==0) position_struct=w[1];
        if (op==19 && count==2) void_type=w[1];
        if (op==20 && count==2) bool_type=w[1];
        if (op==21 && count==4 && w[2]==32 && w[3]==1) int_type=w[1];
        if (op==22 && count==3 && w[2]==32) float_type=w[1];
        if (op==23 && count==4 && w[2]==float_type && w[3]==4) vec4=w[1];
        if (op==30 && count==3) structs.push_back({w[1],w[2]});
        if (op==32 && count==4) pointers.push_back({w[1],w[2],w[3]});
        if (op==33 && count==3 && w[2]==void_type) function_type=w[1];
        if (op==54) in_function=true;
        if (op==59 && !in_function) {
            if(count!=4 || (w[3]!=1 && w[3]!=3)) return false;
            variables.push_back({w[1],w[2],w[3]});
        }

        if ((op>=224 && op<=242) || (op>=333 && op<=366) || op==252) return false;
        instructions.push_back(std::move(w));
    }
    for(auto v:variables) if(v[2]==3) {
        if(position) return false; position=v[1];position_type=v[0];
    }
    const auto has_pointer=[&](std::uint32_t id,std::uint32_t storage,std::uint32_t type) {
        for(auto p:pointers) if(p==std::array<std::uint32_t,3>{id,storage,type}) return true;
        return false;
    };
    bool vertex_ok=false,struct_ok=false;
    for(auto v:variables) if(v[1]==vertex_index) vertex_ok=has_pointer(v[0],1,int_type);
    for(auto s:structs) if(s[0]==position_struct && s[1]==vec4) struct_ok=true;
    if(!entry || !position || !vertex_ok || !struct_ok || !int_type || !float_type ||
       !vec4 || !bool_type || !void_type || !function_type ||
       !has_pointer(position_type,3,position_struct)) return false;
    std::uint32_t next=source[3];
    const auto id=[&](){return next++;};
    const auto private_pointer=id(), private_index=id(), output_pointer=id(), wrapper=id(), bool4=id();
    std::array<std::uint32_t,7> constants{};
    for(auto& c:constants)c=id();
    const auto one=id(), minus_one=id();
    Words declarations;
    const auto append=[](Words& words,std::uint32_t op,std::initializer_list<std::uint32_t> args) {
        words.push_back((std::uint32_t(args.size()+1)<<16)|op);
        words.insert(words.end(),args.begin(),args.end());
    };
    append(declarations,32,{private_pointer,6,int_type});
    append(declarations,32,{output_pointer,3,vec4});
    append(declarations,23,{bool4,bool_type,4});
    for(unsigned i=0;i<constants.size();++i)append(declarations,43,{int_type,constants[i],i});
    append(declarations,43,{float_type,one,0x3f800000});
    append(declarations,43,{float_type,minus_one,0xbf800000});
    append(declarations,59,{private_pointer,private_index,6});
    Words body;
    append(body,54,{void_type,wrapper,0,function_type});
    append(body,248,{id()});
    const auto result=[&](auto op,auto type,std::initializer_list<std::uint32_t> args) {
        auto out=id();body.push_back((std::uint32_t(args.size()+3)<<16)|op);
        body.push_back(type);body.push_back(out);body.insert(body.end(),args.begin(),args.end());return out;
    };
    const auto select_vector=[&](auto condition,auto yes,auto no) {
        const auto lanes=result(80,bool4,{condition,condition,condition,condition});
        return result(169,vec4,{lanes,yes,no});
    };
    const auto host_index=result(61,int_type,{vertex_index});
    const auto group=result(135,int_type,{host_index,constants[6]});
    const auto base=result(132,int_type,{group,constants[3]});
    const auto slot=result(139,int_type,{host_index,constants[6]});


    const auto tail=result(169,int_type,{result(170,bool_type,{slot,constants[4]}),constants[1],constants[3]});
    const auto remap3=result(169,int_type,{result(170,bool_type,{slot,constants[3]}),constants[2],tail});
    const auto corner=result(169,int_type,{result(177,bool_type,{slot,constants[3]}),slot,remap3});
    const auto out_pointer=result(65,output_pointer,{position,constants[0]});
    std::array<std::uint32_t,3> positions{},xs{},ys{},edge{},weights{};
    for(unsigned i=0;i<3;++i) {
        const auto index=result(128,int_type,{base,constants[i]});
        append(body,62,{private_index,index});
        result(57,void_type,{entry});
        positions[i]=result(61,vec4,{out_pointer});
        xs[i]=result(81,float_type,{positions[i],0});
        ys[i]=result(81,float_type,{positions[i],1});
    }
    for(unsigned i=0;i<3;++i) {
        const auto a=(i+1)%3,b=(i+2)%3;
        const auto xy=result(167,bool_type,{result(180,bool_type,{xs[i],xs[a]}),result(180,bool_type,{ys[i],ys[b]})});
        const auto yx=result(167,bool_type,{result(180,bool_type,{ys[i],ys[a]}),result(180,bool_type,{xs[i],xs[b]})});
        edge[i]=result(166,bool_type,{xy,yx});
        weights[i]=result(169,float_type,{edge[i],minus_one,one});
    }
    const auto edge2=result(169,int_type,{edge[2],constants[2],constants[0]});
    const auto first=result(169,int_type,{edge[1],constants[1],edge2});
    const auto ordinal=result(139,int_type,{result(128,int_type,{first,corner}),constants[3]});
    const auto selected12=select_vector(result(170,bool_type,{ordinal,constants[1]}),positions[1],positions[2]);
    const auto selected=select_vector(result(170,bool_type,{ordinal,constants[0]}),positions[0],selected12);
    std::array<std::uint32_t,3> terms{};
    for(unsigned i=0;i<3;++i)terms[i]=result(142,vec4,{positions[i],weights[i]});
    const auto fourth=result(129,vec4,{terms[0],result(129,vec4,{terms[1],terms[2]})});
    const auto value=select_vector(result(170,bool_type,{corner,constants[3]}),fourth,selected);
    append(body,62,{out_pointer,value});append(body,253,{});append(body,56,{});
    Words lowered(source.begin(),source.begin()+5);
    bool inserted=false;
    for(auto w:instructions) {
        const auto op=w[0]&0xffff;
        if(op==54 && !inserted) {lowered.insert(lowered.end(),declarations.begin(),declarations.end());inserted=true;}
        if(op==15)w[2]=wrapper;
        if(op==61 && w.size()>=4 && w[3]==vertex_index)w[3]=private_index;
        lowered.insert(lowered.end(),w.begin(),w.end());
    }
    if(!inserted)return false;
    lowered.insert(lowered.end(),body.begin(),body.end());lowered[3]=next;
    output=std::move(lowered);return true;
}
}
