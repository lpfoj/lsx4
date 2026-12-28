#version 450
layout(location=0) flat in vec4 a0;
layout(location=1) flat in vec4 a1;
layout(location=2) flat in vec4 a2;
layout(location=0) out vec4 color;
void main() {
    uvec4 v=floatBitsToUint(a0)^floatBitsToUint(a1)^floatBitsToUint(a2);
    uint h=v.x^v.y^v.z^v.w;
    color=vec4(vec3(h&255u,(h>>8)&255u,(h>>16)&255u)/255.0,1.0);
}
