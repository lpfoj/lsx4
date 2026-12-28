#version 450
layout(location=1) flat in vec4 a0[3];
layout(location=4) flat in vec4 a1[3];
layout(location=7) flat in vec4 a2[3];
layout(location=10) flat in uvec4 beforeTransport;
layout(location=0) out vec4 color;
void main(){
    uvec4 afterTransport=uvec4(0);
    for(int i=0;i<3;++i)afterTransport^=floatBitsToUint(a0[i])^floatBitsToUint(a1[i])^floatBitsToUint(a2[i]);
    color=vec4(any(notEqual(afterTransport,beforeTransport))?1.0:0.0,0,0,1);
}
