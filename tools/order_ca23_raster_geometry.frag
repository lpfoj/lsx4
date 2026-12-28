#version 450
layout(location=0) in vec3 bary;
layout(location=1) flat in vec4 a0[3];
layout(location=4) flat in vec4 a1[3];
layout(location=7) flat in vec4 a2[3];
layout(location=0) out vec4 color;
void main() {
    uvec4 v=uvec4(floatBitsToUint(bary),0u);
    for(int i=0;i<3;++i)v^=floatBitsToUint(a0[i])^floatBitsToUint(a1[i])^floatBitsToUint(a2[i]);
    uint h=v.x^v.y^v.z^v.w;
    color=vec4(vec3(h&255u,(h>>8)&255u,(h>>16)&255u)/255.0,1.0);
}
