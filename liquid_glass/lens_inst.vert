#version 330 core

// Instanced batch vertex shader (Phase 2 M3): procedural corners from
// gl_VertexID, per-instance quad from the LensBatch UBO (27 vec4 = 432 bytes
// per LensData, 32 instances = 13824 bytes, under the GL 3.3 floor of 16384).
struct LensData {
  vec4 p0;  vec4 p1;  vec4 p2;  vec4 p3;  vec4 p4;  vec4 p5;
  vec4 p6;  vec4 p7;  vec4 p8;  vec4 p9;  vec4 p10; vec4 p11;
  vec4 p12; vec4 p13; vec4 p14; vec4 p15; vec4 p16; vec4 p17;
  vec4 p18; vec4 p19; vec4 p20; vec4 p21; vec4 p22; vec4 p23;
  vec4 p24; vec4 p25; vec4 p26;
};

layout(std140) uniform LensBatch {
  LensData uLenses[32];
};

flat out int vIdx;
out vec2 vUv;

const vec2 kCorners[6] = vec2[6](
  vec2(0.0, 0.0), vec2(1.0, 0.0), vec2(1.0, 1.0),
  vec2(0.0, 0.0), vec2(1.0, 1.0), vec2(0.0, 1.0)
);

void main() {
  int id = gl_InstanceID;
  vIdx = id;
  vec2 c = kCorners[gl_VertexID];
  vUv = c;
  vec4 q = uLenses[id].p0; // (x0, y0, x1, y1) in NDC [-1..1]
  vec2 ndc = mix(q.xy, q.zw, c);
  gl_Position = vec4(ndc, 0.0, 1.0);
}
