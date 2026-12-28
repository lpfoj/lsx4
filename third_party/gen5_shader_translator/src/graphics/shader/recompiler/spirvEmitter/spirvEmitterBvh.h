// SPDX-License-Identifier: GPL-2.0-or-later
// BVH math derived from the upstream GPL-2.0 shader translator (see LICENSE-GPL-2.0.txt).
// The old LSX4 descriptor backend uses bounded leased SSBOs, never physical BDA.
#ifndef LSX4_GEN5_BOUNDED_BVH_EMITTER_H
#define LSX4_GEN5_BOUNDED_BVH_EMITTER_H
namespace Libs::Graphics::ShaderRecompiler::Spirv::Emitter {
namespace BoundedBvh {
using Vec3 = std::array<uint32_t, 3>;
inline uint32_t Unary(EmitterState& s, uint32_t op, uint32_t type, uint32_t x) {
    auto id = s.builder.AllocateId(); s.builder.AddFunction({op, type, id, x}); return id;
}
inline uint32_t Binary(EmitterState& s, uint32_t op, uint32_t type, uint32_t x, uint32_t y) {
    auto id = s.builder.AllocateId(); s.builder.AddFunction({op, type, id, x, y}); return id;
}
inline uint32_t Select(EmitterState& s, uint32_t type, uint32_t condition, uint32_t a, uint32_t b) {
    auto id = s.builder.AllocateId(); s.builder.AddFunction({OpSelect, type, id, condition, a, b}); return id;
}
inline uint32_t Glsl(EmitterState& s, uint32_t op, uint32_t type, uint32_t x) {
    auto id = s.builder.AllocateId(); s.builder.AddFunction({OpExtInst, type, id, s.glsl_std450, op, x}); return id;
}
inline uint32_t Glsl(EmitterState& s, uint32_t op, uint32_t type, uint32_t x, uint32_t y) {
    auto id = s.builder.AllocateId(); s.builder.AddFunction({OpExtInst, type, id, s.glsl_std450, op, x, y}); return id;
}
inline uint32_t NodeWord(EmitterState& s, const IR::Instruction& inst, uint32_t first, uint32_t word) {
    const auto index = Binary(s, OpIAdd, s.uint_type, first, word);
    const auto bound = EmitStorageBufferElementInBounds(s, inst.memory, index, inst.pc);
    return EmitValueOrZeroIfCondition(s, bound, [&] {
        const auto pointer = EmitMemoryElementPointer(s, inst.memory, index, inst.pc);
        const auto value = s.builder.AllocateId();
        s.builder.AddFunction({OpLoad, s.uint_type, value, pointer}); return value;
    });
}
inline std::array<uint32_t, 4> Triangle(EmitterState& s, const IR::Instruction& inst,
                                       uint32_t first, uint32_t kind, bool bary,
                                       Vec3 origin, Vec3 direction) {
    const auto f=s.float_type, u=s.uint_type, b=s.bool_type;
    const auto zero=ConstantF32Value(s,0.0f);
    const auto op=[&](uint32_t code,uint32_t x,uint32_t y) {
        auto value=Binary(s,code,f,x,y);
        s.builder.AddAnnotation({OpDecorate,value,42u}); // NoContraction: watertight edges.
        return value;
    };
    const auto cmp=[&](uint32_t code,uint32_t x,uint32_t y){return Binary(s,code,b,x,y);};
    const auto either=[&](uint32_t x,uint32_t y){return Binary(s,OpLogicalOr,b,x,y);};
    const auto both=[&](uint32_t x,uint32_t y){return Binary(s,OpLogicalAnd,b,x,y);};
    const auto abs=[&](uint32_t x){return Glsl(s,4u,f,x);}; // FAbs
    const auto is_kind=[&](uint32_t n){return cmp(OpIEqual,kind,ConstantU32(s,n));};
    const std::array vertices{
        Glsl(s,38u,u,kind,ConstantU32(s,2)), // UMin
        Select(s,u,is_kind(0),ConstantU32(s,1),Select(s,u,is_kind(3),ConstantU32(s,4),ConstantU32(s,3))),
        Select(s,u,is_kind(2),ConstantU32(s,4),Select(s,u,is_kind(3),ConstantU32(s,0),ConstantU32(s,2)))};
    std::array<Vec3,3> positions;
    for(uint32_t i=0;i<3;++i) {
        auto base=Binary(s,OpIMul,u,vertices[i],ConstantU32(s,3));
        for(uint32_t axis=0;axis<3;++axis)
            positions[i][axis]=Unary(s,OpBitcast,f,NodeWord(s,inst,first,Binary(s,OpIAdd,u,base,ConstantU32(s,axis))));
    }
    const auto flag=NodeWord(s,inst,first,ConstantU32(s,15));
    const auto y_largest=cmp(OpFOrdLessThan,abs(direction[0]),abs(direction[1]));
    const auto z_largest=cmp(OpFOrdLessThan,Select(s,f,y_largest,abs(direction[1]),abs(direction[0])),abs(direction[2]));
    const auto rotate=[&](Vec3 v) {
        Vec3 result;
        for(uint32_t i=0;i<3;++i) result[i]=Select(s,f,z_largest,v[i],Select(s,f,y_largest,v[(i+2)%3],v[(i+1)%3]));
        return result;
    };
    origin=rotate(origin); direction=rotate(direction);
    std::array<Vec3,3> projected;
    for(uint32_t i=0;i<3;++i) {
        const auto position=rotate(positions[i]); Vec3 relative;
        for(uint32_t a=0;a<3;++a) relative[a]=op(OpFSub,position[a],origin[a]);
        projected[i]={op(OpFSub,op(OpFMul,relative[0],direction[2]),op(OpFMul,direction[0],relative[2])),
                      op(OpFSub,op(OpFMul,relative[1],direction[2]),op(OpFMul,direction[1],relative[2])),relative[2]};
    }
    Vec3 edge,weighted;
    for(uint32_t i=0;i<3;++i) {
        const auto& a=projected[(i+1)%3]; const auto& c=projected[(i+2)%3];
        edge[i]=op(OpFSub,op(OpFMul,c[0],a[1]),op(OpFMul,c[1],a[0]));
        weighted[i]=op(OpFMul,edge[i],direction[2]);
    }
    const auto numerator=op(OpFAdd,op(OpFAdd,op(OpFMul,edge[0],projected[0][2]),op(OpFMul,edge[1],projected[1][2])),op(OpFMul,edge[2],projected[2][2]));
    const auto denominator=op(OpFAdd,op(OpFAdd,weighted[0],weighted[1]),weighted[2]);
    auto negative=cmp(OpINotEqual,ConstantU32(s,0),ConstantU32(s,0)), positive=negative;
    for(auto value:edge) {
        negative=either(negative,cmp(OpFOrdLessThan,value,zero));
        positive=either(positive,cmp(OpFOrdGreaterThan,value,zero));
    }
    const auto winding=cmp(OpFOrdGreaterThan,denominator,zero);
    auto missed=either(both(negative,positive),cmp(OpFOrdEqual,denominator,zero));
    missed=either(missed,Unary(s,OpIsNan,b,numerator));
    missed=either(missed,cmp(OpFOrdLessThan,Select(s,f,winding,numerator,Unary(s,OpFNegate,f,numerator)),zero));
    for(uint32_t i=0;i<3;++i) {
        auto a=projected[(i+1)%3][1], c=projected[(i+2)%3][1];
        auto az=cmp(OpFOrdEqual,a,zero), horizontal=both(az,cmp(OpFOrdEqual,c,zero));
        auto below=either(cmp(OpFOrdLessThan,a,zero),both(az,cmp(OpFOrdGreaterThan,c,zero)));
        auto right=Binary(s,OpLogicalNotEqual,b,below,winding);
        auto excluded=Select(s,b,horizontal,cmp(OpFOrdGreaterThan,projected[i][1],zero),right);
        missed=either(missed,both(cmp(OpFOrdEqual,edge[i],zero),excluded));
    }
    const auto remap=Binary(s,OpShiftRightLogical,u,flag,Binary(s,OpIMul,u,kind,ConstantU32(s,8)));
    const auto coordinate=[&](uint32_t shift) {
        auto index=Binary(s,OpBitwiseAnd,u,Binary(s,OpShiftRightLogical,u,remap,ConstantU32(s,shift)),ConstantU32(s,3));
        return Unary(s,OpBitcast,u,Select(s,f,cmp(OpIEqual,index,ConstantU32(s,1)),weighted[1],
            Select(s,f,cmp(OpIEqual,index,ConstantU32(s,2)),weighted[2],weighted[0])));
    };
    return {Unary(s,OpBitcast,u,Select(s,f,missed,ConstantF32(s,0x7f800000),numerator)),
            Unary(s,OpBitcast,u,Select(s,f,missed,ConstantF32Value(s,1.0f),denominator)),
            bary?coordinate(0):Binary(s,OpIAdd,u,flag,kind),
            bary?coordinate(2):Select(s,u,missed,ConstantU32(s,0),ConstantU32(s,1))};
}
inline std::array<uint32_t,4> Boxes(EmitterState& s,const IR::Instruction& inst,
                                   uint32_t first,uint32_t half,uint32_t grow,bool sort,
                                   uint32_t extent,const Vec3& origin,const Vec3& inverse) {
    const auto f=s.float_type,u=s.uint_type,b=s.bool_type; const auto zero=ConstantF32Value(s,0.0f);
    std::array<uint32_t,4> depths,indices;
    for(uint32_t child=0;child<4;++child) {
        std::array<uint32_t,6> box;
        for(uint32_t pair=0;pair<3;++pair) {
            const auto packed=Glsl(s,GlslUnpackHalf2x16,s.vec2_float_type,NodeWord(s,inst,first,ConstantU32(s,4+child*3+pair)));
            for(uint32_t lane=0;lane<2;++lane) {
                auto a=s.builder.AllocateId();s.builder.AddFunction({OpCompositeExtract,f,a,packed,lane});
                const auto c=pair*2+lane;
                auto full=Unary(s,OpBitcast,f,NodeWord(s,inst,first,ConstantU32(s,4+child*6+c)));
                box[c]=Select(s,f,half,a,full);
            }
        }
        Vec3 near,far;
        for(uint32_t a=0;a<3;++a) {
            auto lo=Binary(s,OpFMul,f,Binary(s,OpFSub,f,box[a],origin[a]),inverse[a]);
            auto hi=Binary(s,OpFMul,f,Binary(s,OpFSub,f,box[a+3],origin[a]),inverse[a]);
            auto forward=Binary(s,OpFOrdGreaterThanEqual,b,inverse[a],zero);
            near[a]=Select(s,f,forward,lo,hi);far[a]=Select(s,f,forward,hi,lo);
        }
        const auto entry=Glsl(s,40u,f,Glsl(s,40u,f,near[0],near[1]),near[2]); // FMax
        const auto exit=Glsl(s,37u,f,Glsl(s,37u,f,far[0],far[1]),far[2]); // FMin
        const auto bits=Unary(s,OpBitcast,u,Select(s,f,Binary(s,OpFOrdEqual,b,exit,zero),zero,exit));
        const auto grown_bits=Glsl(s,38u,u,Binary(s,OpIAdd,u,bits,grow),ConstantU32(s,0x7f800000));
        const auto grown=Unary(s,OpBitcast,f,grown_bits);
        auto hit=Binary(s,OpLogicalAnd,b,Binary(s,OpFOrdGreaterThanEqual,b,exit,zero),Binary(s,OpFOrdLessThan,b,entry,extent));
        hit=Binary(s,OpLogicalAnd,b,hit,Binary(s,OpFOrdLessThanEqual,b,entry,grown));
        depths[child]=Unary(s,OpBitcast,u,Select(s,f,hit,Select(s,f,Binary(s,OpFOrdGreaterThan,b,entry,zero),entry,zero),ConstantF32(s,0x7f800000)));
        indices[child]=Select(s,u,hit,NodeWord(s,inst,first,ConstantU32(s,child)),ConstantU32(s,UINT32_MAX));
    }
    if(sort) {
        constexpr std::array<std::pair<uint32_t,uint32_t>,5> network{{{0,1},{2,3},{0,2},{1,3},{1,2}}};
        for(auto [a,c]:network) {
            auto swap=Binary(s,OpUGreaterThan,b,depths[a],depths[c]);
            auto depth=depths[a],index=indices[a];
            depths[a]=Select(s,u,swap,depths[c],depth);depths[c]=Select(s,u,swap,depth,depths[c]);
            indices[a]=Select(s,u,swap,indices[c],index);indices[c]=Select(s,u,swap,index,indices[c]);
        }
    }
    return indices;
}
} // namespace BoundedBvh

void EmitBvhIntersectRay(EmitterState& s,const IR::Instruction& inst) {
    using namespace BoundedBvh;
    const auto& resource=s.program.info.buffers[inst.memory.resource];
    const auto& words=resource.bvh_descriptor;
    const auto u=s.uint_type,b=s.bool_type;
    // Capture every source before output stores: vdata may alias the ray inputs.
    std::array<uint32_t,11> ray;
    for(uint32_t i=0;i<ray.size();++i) ray[i]=EmitImageAddressValueLoad(s,inst,inst.src[0],i);
    const auto extent=Unary(s,OpBitcast,s.float_type,ray[1]); Vec3 origin,direction,inverse;
    for(uint32_t i=0;i<3;++i) {
        origin[i]=Unary(s,OpBitcast,s.float_type,ray[2+i]);
        direction[i]=Unary(s,OpBitcast,s.float_type,ray[5+i]);
        inverse[i]=Unary(s,OpBitcast,s.float_type,ray[8+i]);
    }
    const auto kind=Binary(s,OpBitwiseAnd,u,ray[0],ConstantU32(s,7));
    const auto index=Binary(s,OpShiftRightLogical,u,ray[0],ConstantU32(s,3));
    const auto triangle=Binary(s,OpULessThan,b,kind,ConstantU32(s,4));
    const auto half=Binary(s,OpIEqual,b,kind,ConstantU32(s,4));
    const auto full=Binary(s,OpIEqual,b,kind,ConstantU32(s,5));
    const auto last=Binary(s,OpIAdd,u,index,Select(s,u,full,ConstantU32(s,1),ConstantU32(s,0)));
    auto valid=Binary(s,OpULessThanEqual,b,kind,ConstantU32(s,5));
    const auto require=[&](uint32_t condition){valid=Binary(s,OpLogicalAnd,b,valid,condition);};
    require(Binary(s,OpULessThanEqual,b,last,ConstantU32(s,words[2])));
    require(Unary(s,OpLogicalNot,b,Unary(s,OpIsNan,b,extent)));
    for(uint32_t i=0;i<3;++i) {
        for(auto value:{origin[i],direction[i],inverse[i]}) require(Unary(s,OpLogicalNot,b,Unary(s,OpIsNan,b,value)));
        require(Unary(s,OpLogicalNot,b,Unary(s,OpIsInf,b,origin[i])));
    }
    const auto store=[&](const std::array<uint32_t,4>& value) {
        for(uint32_t i=0;i<4;++i) EmitStoreU32(s,OffsetRegisterOperand(inst.dst,i),value[i]);
    };
    EmitGuardedByExec(s,[&] {
        const std::array<uint32_t,4> tri_invalid{ConstantU32(s,0x7f800000),ConstantU32(s,0x3f800000),ConstantU32(s,UINT32_MAX),ConstantU32(s,0)};
        std::array<uint32_t,4> invalid;
        for(uint32_t i=0;i<4;++i) invalid[i]=Select(s,u,triangle,tri_invalid[i],ConstantU32(s,UINT32_MAX));
        store(invalid);
        EmitIfCondition(s,valid,[&] {
            const auto first=Binary(s,OpShiftLeftLogical,u,index,ConstantU32(s,4));
            EmitIfCondition(s,triangle,[&] {store(Triangle(s,inst,first,kind,(words[3]&0x01000000)!=0,origin,direction));});
            EmitIfCondition(s,Unary(s,OpLogicalNot,b,triangle),[&] {
                store(Boxes(s,inst,first,half,ConstantU32(s,(words[1]>>23)&0xff),(words[1]&0x80000000)!=0,extent,origin,inverse));
            });
        });
    });
}
} // namespace Libs::Graphics::ShaderRecompiler::Spirv::Emitter
#endif
