#version 330 core

layout(std140) uniform Lens {
vec2 uSize;
float uUnit;
vec2 uCenter;
vec2 uStretch;
vec2 uHalf;
float uRadius;
float uBevel;
float uRefract;
vec2 uShift;
float uMag;
float uDisp;
float uBlurC;
float uBlurE;
float uBlurShift;
vec3 uSurface;
float uTopRefl;
vec3 uFrostCenter;
vec3 uFrostEdge;
float uFrost;
float uInner;
vec2 uLightDir;
float uLightMix;
float uDevicePx;
float uRim;
float uCaustic;
vec4 uLight;
float uLensOn;
float uFgHide;
float uShSoft;
float uShOff;
float uShOp;
vec4 uPageRect;
float uHasBack;
float uHasFront;
};
uniform sampler2D uBack;
uniform sampler2D uFront;
uniform sampler2D uPage;

in vec2 vUv;
out vec4 outColor;

vec2 px;
vec2 p;
vec2 local;
vec2 q;
float dist;
float h;
vec3 normal;
float depth;
float edge;
vec2 sdfDir;
vec2 refr;
vec2 origin;
vec2 magnified;
float lod;
vec3 glass;
float nx;
float up;
float left;
float right;
float down;
float lightCos;
float facing;
vec3 rimCol;
float away;
float lean;
float rimW;
float aa;
float mask;
vec4 fg;
vec4 backBase;
float shadowA;
vec2 cuv;

float sdfDist(vec2 qq) {
  return length(max(qq, 0.0)) + min(max(qq.x, qq.y), 0.0) - uRadius;
}

float heightAt(float d) {
  float t = clamp(-d / uBevel, 0.0, 1.0);
  return sqrt(max(1.0 - pow(1.0 - pow(t, 0.7142857142857143), 2.0), 0.0));
}

// The backdrop at canvas-normalised coords (top-left origin): the shared page texture
// (or a captured framebuffer slice for overlay lenses), with the control's own back
// layer composited over it. uBack alone never contains page pixels.
vec4 samplePage(vec2 c, float lodV) {
  vec2 puv = vec2(mix(uPageRect.x, uPageRect.z, c.x), mix(uPageRect.y, uPageRect.w, c.y));
  puv = clamp(puv, vec2(0.0005), vec2(0.9995));
  return textureLod(uPage, puv, lodV);
}

vec4 sampleBackdrop(vec2 c, float lodV) {
  vec4 pg = samplePage(c, lodV);
  if (uHasBack < 0.5) {
    return pg;
  }
  vec4 bk = textureLod(uBack, clamp(c, vec2(0.0), vec2(1.0)), lodV);
  return vec4(bk.rgb + pg.rgb * (1.0 - bk.a), bk.a + pg.a * (1.0 - bk.a));
}

float shadowAlpha() {
  float shNear = (1.0 - smoothstep(-6.0, uShSoft, sdfDist((abs(local - vec2(0.0, uShOff)) - uHalf) + vec2(uRadius)))) * uShOp;
  float shFar = (1.0 - smoothstep(-10.0, uShSoft * 1.5, sdfDist((abs(local - vec2(0.0, uShOff * 1.6)) - uHalf) + vec2(uRadius)))) * uShOp;
  float yFade = smoothstep(-0.1, 0.9, local.y / uHalf.y) * 0.92 + 0.08;
  float body = clamp((shNear + shFar) * yFade * smoothstep(-4.0, 14.0, dist), 0.0, 0.85);
  float edgeFade = smoothstep(0.0, 14.0, min(min(px.x, px.y), min(uSize.x - px.x, uSize.y - px.y)));
  float keep = pow(clamp(1.0 - body * edgeFade * uLensOn, 0.0, 1.0), 0.45454545454545453);
  return 1.0 - keep;
}

void main() {
  px = vec2(vUv.x, 1.0 - vUv.y) * uSize;
  p = px / uUnit;
  cuv = px / uSize;

  local = (p - uCenter) / uStretch;
  q = (abs(local) - uHalf) + vec2(uRadius);
  dist = sdfDist(q);

  aa = max(fwidth(dist), 0.0001);
  mask = smoothstep(aa, -aa, dist) * uLensOn;

  // Foreground (premultiplied, transparent where empty), optionally hidden in clear glass.
  vec4 fgTexel = (uHasFront > 0.5) ? texture(uFront, cuv) : vec4(0.0);
  fg = fgTexel * (1.0 - mask * (1.0 - uFrost) * uFgHide);

  // The control's own back content at this pixel (transparent where it drew nothing).
  // This is the ONLY backdrop-derived term outside the lens: page pixels are never
  // re-emitted, so the quad is transparent elsewhere and cannot occlude siblings.
  backBase = (uHasBack > 0.5) ? texture(uBack, cuv) : vec4(0.0);

  // Glass drop shadow as a premultiplied black: blended over the framebuffer it dims
  // what is underneath by exactly the old `keep` factor, without replacing it.
  shadowA = (mask < 0.999 && uShOp > 0.001) ? shadowAlpha() : 0.0;

  glass = vec3(0.0);
  if (mask > 0.001) {
    // Bevel height field: dist is reused for h (its query was previously duplicated), and the
    // two offset SDFs serve both the normal and sdfDir (3 evaluations, not 6).
    h = heightAt(dist);
    float dx = sdfDist((abs(local + vec2(1.25, 0.0)) - uHalf) + vec2(uRadius));
    float dy = sdfDist((abs(local + vec2(0.0, 1.25)) - uHalf) + vec2(uRadius));
    normal = normalize(vec3(-((vec2(heightAt(dx) - h, heightAt(dy) - h) / 1.25) * 42.0), 1.0));
    depth = clamp(1.0 - h, 0.0, 1.0);
    edge = smoothstep(uBevel * 0.35, 0.0, -dist);
    sdfDir = normalize(vec2(dx - dist, dy - dist));

    refr = -(sdfDir * uRefract * pow(edge, 1.6));
    origin = uCenter + uShift;
    magnified = local / ((uMag * h) + 1.0);
    lod = max(mix(uBlurC, uBlurE, pow(edge, 1.3)) + uBlurShift, 0.0);

    vec2 baseCuv = ((origin + magnified) * uUnit) / uSize;
    if (uDisp <= 0.001) {
      vec4 texel = sampleBackdrop(baseCuv + (refr * uUnit) / uSize, lod);
      glass = texel.xyz + vec3(1.0 - texel.w) * uSurface;
    } else {
      float disp = uDisp * 0.35;
      vec2 refrPx = (refr * uUnit) / uSize;
      vec4 texelR = samplePage(baseCuv + refrPx * (disp + 1.0), lod);
      vec4 texelG = samplePage(baseCuv + refrPx, lod);
      vec4 texelB = samplePage(baseCuv + refrPx * (1.0 - disp), lod);
      glass = vec3(texelR.x, texelG.y, texelB.z);
      if (uHasBack > 0.5) {
        // One back sample at the green (unshifted) coords composited over all three
        // channels: dispersion offsets are a fraction of the refraction itself, so
        // shifting the back layer per channel is invisible but costs two samples.
        vec4 bk = textureLod(uBack, clamp(baseCuv + refrPx, vec2(0.0), vec2(1.0)), lod);
        glass = bk.rgb + glass * (1.0 - bk.a);
        glass += vec3(1.0 - (bk.a + texelG.w * (1.0 - bk.a))) * uSurface;
      } else {
        glass += vec3(1.0 - texelR.w, 1.0 - texelG.w, 1.0 - texelB.w) * uSurface;
      }
    }

    nx = local.x / uHalf.x;
    glass *= pow(clamp(vec3(1.0) - vec3(1.0, 1.0, 0.72) * (smoothstep(0.75, -0.05, local.y / uHalf.y) * (nx * -0.12 + 1.0) * uTopRefl * 0.6 + 0.02), vec3(0.0), vec3(1.0)), vec3(0.45454545454545453));
    glass = mix(glass, mix(uFrostCenter, uFrostEdge, pow(depth, 1.6)), uFrost);

    up = clamp(-sdfDir.y, 0.0, 1.0);
    left = clamp(-sdfDir.x, 0.0, 1.0);
    right = clamp(sdfDir.x, 0.0, 1.0);
    down = clamp(sdfDir.y, 0.0, 1.0);
    glass *= vec3(pow(clamp(1.0 - smoothstep(uBevel * -0.19, uBevel * -0.024, dist) * (up + left * 0.6 + right * 0.3 + down * 0.15) * uInner * 2.2, 0.0, 1.0), 0.45454545454545453));
    glass *= vec3(pow(clamp(1.0 - smoothstep(uBevel * -0.73, uBevel * -0.13, dist) * left * uInner * 2.0, 0.0, 1.0), 0.45454545454545453));
    glass *= vec3(pow(clamp(1.0 - exp(-pow((dist + uBevel * 0.45) / (uBevel * 0.26), 2.0)) * (right * 0.9 + up * 0.5 + left * 0.4 + down * 0.3) * uInner * 1.5, 0.0, 1.0), 0.45454545454545453));

    lightCos = dot(sdfDir, uLightDir);
    facing = clamp(lightCos, 0.0, 1.0);
    rimCol = mix(vec3(1.0, 1.0, 1.0), mix(vec3(0.82, 0.9, 1.08), vec3(1.2, 0.95, 0.78), smoothstep(0.1, -0.5, nx)), down * 0.6);
    away = clamp(-lightCos, 0.0, 1.0);
    lean = uLightMix * 0.4;
    rimCol = mix(rimCol, vec3(0.12, 0.6, 1.2), mix(left, away, lean) * 0.85);
    rimW = max(uDevicePx * 1.1, 1.0);
    glass += rimCol * ((smoothstep(rimW * 1.6, 0.0, abs(dist + rimW * 1.8)) * mix(pow(right, 2.0) * exp(-pow(local.y / 30.0, 2.0)) * 0.9 + pow(down, 2.0) * 0.2 + pow(left, 2.0) * 0.55, pow(facing, 2.0) * 0.9 + pow(away, 2.0) * 0.55, lean) * uRim) + pow(clamp(1.0 - normal.z, 0.0, 1.0), 6.0) * mix(right, facing, lean) * 0.02);
    glass += vec3(1.0, 0.92, 0.86) * (smoothstep(0.72, 0.98, depth) * down * uCaustic);

    glass = mix(glass, vec3(1.0), uLight.w * max(1.0 - length((p - uCenter) - uLight.xy) / max(uLight.z, 0.001), 0.0));
  }

  // Outside the lens: only the control's own layers and its shadow. Inside: the glass.
  vec4 outside = vec4(backBase.rgb, backBase.a + (1.0 - backBase.a) * shadowA);
  vec4 behind = mix(outside, vec4(clamp(glass, vec3(0.0), vec3(1.0)), 1.0), mask);
  vec4 col = fg + behind * (1.0 - fg.a);
  outColor = max(col, vec4(0.0));
}
