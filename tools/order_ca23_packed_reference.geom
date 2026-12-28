#version 450
layout(triangles) in;
layout(triangle_strip,max_vertices=3) out;
layout(location=2) in vec4 a2[];
layout(location=0) flat out uvec4 packed;
void main() {
    uvec4 h=uvec4(0);
    for(int i=0;i<3;++i) h^=floatBitsToUint(a2[i]);
    for(int i=0;i<3;++i){ gl_Position=gl_in[i].gl_Position; packed=h; EmitVertex(); }
    EndPrimitive();
}
