#version 450
layout(location=0) out vec4 a0;
layout(location=1) out vec4 a1;
layout(location=2) out vec4 a2;
void main() {
    vec2 p[3]=vec2[](vec2(-0.5,-0.5),vec2(0.5,-0.5),vec2(0,0.5));
    gl_Position=vec4(p[gl_VertexIndex%3],0.5,1);
    a0=uintBitsToFloat(uvec4(0x3f81ab01u,0x3f823402u,0x3f834503u,0x3f845604u));
    a1=uintBitsToFloat(uvec4(0x3f856705u,0x3f867806u,0x3f878907u,0x3f889a08u));
    a2=uintBitsToFloat(uvec4(0x3f89ab09u,0x3f8abc0au,0x3f8bcd0bu,0x3f8cde0cu));
}
