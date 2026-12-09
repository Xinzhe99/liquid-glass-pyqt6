#version 330 core

#ifdef INSTANCED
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
flat in int vIdx;
// Mutable globals populated from uLenses[vIdx] at main() entry (helpers read them).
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
vec4 uBackRect;
vec4 uFrontRect;
vec4 uProcParams;
vec4 uProcRect;
vec4 uProcTrackCol;
vec4 uProcAccentCol;
vec4 uDigitRect;
vec4 uDigitColor;
vec4 uDigitIdx0;
vec4 uDigitIdx1;
float uFrontAtlasMode;
vec4 uFrontAtlasUv;
vec4 uFrontTint;
float uCornerStyle;
#else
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
vec4 uBackRect;
vec4 uFrontRect;
vec4 uProcParams;
vec4 uProcRect;
vec4 uProcTrackCol;
vec4 uProcAccentCol;
vec4 uDigitRect;
vec4 uDigitColor;
vec4 uDigitIdx0;
vec4 uDigitIdx1;
float uCornerStyle;
};
#endif
uniform sampler2D uBack;
uniform sampler2D uFront;
uniform sampler2D uPage;
uniform sampler2D uMonoAtlas;
uniform sampler2D uColorAtlas;
uniform sampler2D uDigitAtlas;
uniform sampler2D uOpticsLut;

in vec2 vUv;
out vec4 outColor;

float sdfDist(vec2 qq) {
  return length(max(qq, 0.0)) + min(max(qq.x, qq.y), 0.0) - uRadius;
}

// Continuous-curvature superellipse (Apple-style squircle, exponent n ~= 4.0)
float sdfSquircle(vec2 local, vec2 halfSz, float radius) {
  float r = min(radius, min(halfSz.x, halfSz.y));
  vec2 inner = max(halfSz - vec2(r), vec2(0.0));
  vec2 q = max(abs(local) - inner, vec2(0.0));
  if (r <= 0.001) {
    vec2 d = abs(local) - halfSz;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
  }
  // Lp-norm with p = 4 (smooth G2 curvature transition into flat edges)
  vec2 qn = q / r;
  vec2 q2 = qn * qn;
  float lp = pow(q2.x * q2.x + q2.y * q2.y, 0.25);
  vec2 d = abs(local) - halfSz;
  float inside = min(max(d.x, d.y), 0.0);
  return (q.x > 0.0 || q.y > 0.0) ? (lp - 1.0) * r : inside;
}

// Sample a tight-bounds layer texture: rect is (x, y, w, h) in canvas device px.
// Outside the rect the layer is transparent (its painter never drew there).
vec4 sampleLayer(sampler2D tex, vec2 c, vec4 rect, float lodV, vec2 uSizeV) {
  vec2 fuv = (c * uSizeV - rect.xy) / rect.zw;
  if (fuv.x < 0.0 || fuv.x > 1.0 || fuv.y < 0.0 || fuv.y > 1.0) {
    return vec4(0.0);
  }
  return textureLod(tex, fuv, lodV);
}

// The backdrop at canvas-normalised coords (top-left origin): the shared page texture
// (or a captured framebuffer slice for overlay lenses), with the control's own back
// layer composited over it. uBack alone never contains page pixels.
vec4 samplePage(vec2 c, float lodV) {
  vec2 puv = vec2(mix(uPageRect.x, uPageRect.z, c.x), mix(uPageRect.y, uPageRect.w, c.y));
  puv = clamp(puv, vec2(0.0005), vec2(0.9995));
  return textureLod(uPage, puv, lodV);
}

vec4 evalProceduralLayer(vec2 px);

vec4 sampleBackdrop(vec2 c, float lodV) {
  vec4 pg = samplePage(c, lodV);
  vec4 bk = (uHasBack > 0.5) ? sampleLayer(uBack, c, uBackRect, lodV, uSize) : vec4(0.0);
  if (uProcParams.x > 0.5) {
    vec4 proc = evalProceduralLayer(c * uSize);
    bk = vec4(bk.rgb + proc.rgb * (1.0 - bk.a), bk.a + proc.a * (1.0 - bk.a));
  }
  return vec4(bk.rgb + pg.rgb * (1.0 - bk.a), bk.a + pg.a * (1.0 - bk.a));
}

float sdRoundBoxPx(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + vec2(r);
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Procedural track/fill layer (kind in uProcParams.x): sliders and progress bars
// are kind 1, range sliders 2, switches 3, check/radio dots 4, scrollbar thumbs
// and tab pills 5. Premultiplied output; zero when kind == 0.
vec4 evalProceduralLayer(vec2 px) {
  int kind = int(uProcParams.x + 0.5);
  if (kind <= 0 || uProcRect.z <= 0.5 || uProcRect.w <= 0.5) {
    return vec4(0.0);
  }
  vec2 halfSz = uProcRect.zw * 0.5;
  vec2 center = uProcRect.xy + halfSz;
  vec2 lp = px - center;
  float r = min(uProcParams.w, min(halfSz.x, halfSz.y));

  float dTrack = sdRoundBoxPx(lp, halfSz, r);
  float aTrack = smoothstep(0.75, -0.75, dTrack);
  vec4 outC = uProcTrackCol * aTrack;

  float v0 = clamp(uProcParams.y, 0.0, 1.0);
  float v1 = clamp(uProcParams.z, 0.0, 1.0);
  float aFill = 0.0;
  if (kind == 1) {
    float fillW = max(uProcRect.z * v0, 0.0);
    if (fillW > 0.5) {
      vec2 fh = vec2(fillW * 0.5, halfSz.y);
      vec2 fc = vec2(uProcRect.x + fh.x, center.y);
      float df = sdRoundBoxPx(px - fc, fh, min(r, fh.x));
      aFill = smoothstep(0.75, -0.75, df) * aTrack;
    }
  } else if (kind == 2) {
    float x0 = uProcRect.x + uProcRect.z * min(v0, v1);
    float x1 = uProcRect.x + uProcRect.z * max(v0, v1);
    float fw = max(x1 - x0, 0.0);
    if (fw > 0.5) {
      vec2 fh = vec2(fw * 0.5, halfSz.y);
      vec2 fc = vec2((x0 + x1) * 0.5, center.y);
      aFill = smoothstep(0.75, -0.75, sdRoundBoxPx(px - fc, fh, min(r, fh.x))) * aTrack;
    }
  } else if (kind == 3) {
    outC = mix(uProcTrackCol, uProcAccentCol, v0) * aTrack;
  } else if (kind == 4) {
    float dotR = min(halfSz.x, halfSz.y) * 0.55 * v0;
    if (dotR > 0.5) {
      float dd = length(lp) - dotR;
      aFill = smoothstep(0.75, -0.75, dd);
    }
  } else if (kind == 5 || kind == 6) {
    float x0 = uProcRect.x + uProcRect.z * v0;
    float fw = max(uProcRect.z * v1, 2.0);
    vec2 fh = vec2(fw * 0.5, halfSz.y);
    vec2 fc = vec2(x0 + fh.x, center.y);
    aFill = smoothstep(0.75, -0.75, sdRoundBoxPx(px - fc, fh, min(r, fh.x)));
  }

  if (aFill > 0.001) {
    vec4 fc = uProcAccentCol * aFill;
    outC = fc + outC * (1.0 - fc.a);
  }
  return outC;
}

// Digit sprites: equally-spaced glyphs from the atlas, premultiplied output.
vec4 evalDigitOverlay(vec2 px) {
  if (uDigitRect.z <= 0.5 || uDigitRect.w <= 0.5) {
    return vec4(0.0);
  }
  vec2 rel = (px - uDigitRect.xy) / uDigitRect.zw;
  if (rel.x < 0.0 || rel.x > 1.0 || rel.y < 0.0 || rel.y > 1.0) {
    return vec4(0.0);
  }
  int count = 0;
  float idxArr[8];
  idxArr[0] = uDigitIdx0.x; idxArr[1] = uDigitIdx0.y; idxArr[2] = uDigitIdx0.z; idxArr[3] = uDigitIdx0.w;
  idxArr[4] = uDigitIdx1.x; idxArr[5] = uDigitIdx1.y; idxArr[6] = uDigitIdx1.z; idxArr[7] = uDigitIdx1.w;
  for (int i = 0; i < 8; ++i) {
    if (idxArr[i] >= -0.5) count++;
    else break;
  }
  if (count == 0) return vec4(0.0);
  float slotF = rel.x * float(count);
  int slot = clamp(int(floor(slotF)), 0, count - 1);
  float localU = fract(slotF);
  float glyph = idxArr[slot];
  // Inset into the glyph cell (atlas glyphs are centered with padding).
  vec2 cellUv = vec2(0.18 + localU * 0.64, 0.08 + rel.y * 0.84);
  vec2 atlasUv = vec2((glyph + cellUv.x) / 16.0, cellUv.y);
  float cov = textureLod(uDigitAtlas, atlasUv, 0.0).r;
  float a = cov * uDigitColor.a;
  return vec4(uDigitColor.rgb * a, a);
}

vec4 sampleFront(vec2 px) {
#ifdef INSTANCED
  if (uFrontAtlasMode < 0.5) {
    return vec4(0.0);
  }
  vec2 fuv = (px - uFrontRect.xy) / uFrontRect.zw;
  if (fuv.x < 0.0 || fuv.x > 1.0 || fuv.y < 0.0 || fuv.y > 1.0) {
    return vec4(0.0);
  }
  vec2 auv = uFrontAtlasUv.xy + fuv * uFrontAtlasUv.zw;
  if (uFrontAtlasMode < 1.5) {
    float cov = textureLod(uMonoAtlas, auv, 0.0).r;
    return vec4(uFrontTint.rgb * cov, cov);
  }
  return textureLod(uColorAtlas, auv, 0.0);
#else
  return sampleLayer(uFront, px / uSize, uFrontRect, 0.0, uSize);
#endif
}

float shadowAlpha(vec2 local, float dist, vec2 px) {
  // Cheap bound: beyond the far shadow's reach both smoothsteps saturate to 0.
  if (dist > uShSoft * 1.5 + uShOff * 1.6) {
    return 0.0;
  }
  float shNear = (1.0 - smoothstep(-6.0, uShSoft, sdfDist((abs(local - vec2(0.0, uShOff)) - uHalf) + vec2(uRadius)))) * uShOp;
  float shFar = (1.0 - smoothstep(-10.0, uShSoft * 1.5, sdfDist((abs(local - vec2(0.0, uShOff * 1.6)) - uHalf) + vec2(uRadius)))) * uShOp;
  float yFade = smoothstep(-0.1, 0.9, local.y / uHalf.y) * 0.92 + 0.08;
  float body = clamp((shNear + shFar) * yFade * smoothstep(-4.0, 14.0, dist), 0.0, 0.85);
  float edgeFade = smoothstep(0.0, 14.0, min(min(px.x, px.y), min(uSize.x - px.x, uSize.y - px.y)));
  float keep = pow(clamp(1.0 - body * edgeFade * uLensOn, 0.0, 1.0), 0.45454545454545453);
  return 1.0 - keep;
}

void main() {
#ifdef INSTANCED
  LensData L = uLenses[vIdx];
  uSize = L.p1.xy; uUnit = L.p1.z; uDevicePx = L.p1.w;
  uCenter = L.p2.xy; uStretch = L.p2.zw;
  uHalf = L.p3.xy; uRadius = L.p3.z; uBevel = L.p3.w;
  uRefract = L.p4.x; uShift = vec2(L.p4.y, 0.0); uMag = L.p4.z; uDisp = L.p4.w;
  uBlurC = L.p5.x; uBlurE = L.p5.y; uBlurShift = L.p5.z; uTopRefl = L.p5.w;
  uSurface = L.p6.xyz; uFrost = L.p6.w;
  uFrostCenter = L.p7.xyz; uInner = L.p7.w;
  uFrostEdge = L.p8.xyz; uRim = L.p8.w;
  uLightDir = L.p9.xy; uLightMix = L.p9.z; uCaustic = L.p9.w;
  uLight = L.p10;
  uLensOn = L.p11.x; uFgHide = L.p11.y; uShSoft = L.p11.z; uShOff = L.p11.w;
  uShOp = L.p12.x; uHasBack = L.p12.y; uHasFront = L.p12.z; uFrontAtlasMode = L.p12.w;
  uPageRect = L.p13;
  uFrontRect = L.p14;
  uFrontAtlasUv = L.p15;
  uFrontTint = L.p16;
  uCornerStyle = L.p18.x;
  uBackRect = L.p17;
  uProcParams = L.p19; uProcRect = L.p20; uProcTrackCol = L.p21; uProcAccentCol = L.p22;
  uDigitRect = L.p23; uDigitColor = L.p24; uDigitIdx0 = L.p25; uDigitIdx1 = L.p26;
#endif
  vec2 px = vec2(vUv.x, 1.0 - vUv.y) * uSize;
  vec2 p = px / uUnit;
  vec2 cuv = px / uSize;

  vec2 local = (p - uCenter) / uStretch;
  vec2 q = (abs(local) - uHalf) + vec2(uRadius);
  float dist = (uCornerStyle > 0.5) ? sdfSquircle(local, uHalf, uRadius) : sdfDist(q);

  float aa = max(fwidth(dist), 0.0001);
  float mask = smoothstep(aa, -aa, dist) * uLensOn;

  // Glass drop shadow as a premultiplied black: blended over the framebuffer it dims
  // what is underneath by exactly the old `keep` factor, without replacing it.
  float shadowA = (mask < 0.999 && uShOp > 0.001) ? shadowAlpha(local, dist, px) : 0.0;

  // Fully transparent pixel (outside lens and shadow, nothing of our own here):
  // discard instead of paying for blending and framebuffer write bandwidth.
  if (mask <= 0.001 && shadowA <= 0.001 && uHasBack < 0.5 && uHasFront < 0.5 && uProcParams.x < 0.5 && uDigitRect.z <= 0.5) {
    discard;
  }

  // Foreground (premultiplied, transparent where empty), optionally hidden in clear glass.
  vec4 fgTexel = (uHasFront > 0.5) ? sampleFront(px) : vec4(0.0);
  vec4 fg = fgTexel * (1.0 - mask * (1.0 - uFrost) * uFgHide);

  // The control's own back content at this pixel (transparent where it drew nothing).
  // This is the ONLY backdrop-derived term outside the lens: page pixels are never
  // re-emitted, so the quad is transparent elsewhere and cannot occlude siblings.
  vec4 backBase = (uHasBack > 0.5) ? sampleLayer(uBack, cuv, uBackRect, 0.0, uSize) : vec4(0.0);
  if (uProcParams.x > 0.5) {
    vec4 proc = evalProceduralLayer(px);
    backBase = vec4(backBase.rgb + proc.rgb * (1.0 - backBase.a), backBase.a + proc.a * (1.0 - backBase.a));
  }

  vec3 glass = vec3(0.0);
  if (mask > 0.001) {
    // Analytic SDF gradient (rounded-box closed form) -- no extra SDF evaluations.
    vec2 gOut = max(q, vec2(0.0));
    vec2 gradRaw = (gOut.x > 0.0 || gOut.y > 0.0) ? gOut : (q.x > q.y ? vec2(1.0, 0.0) : vec2(0.0, 1.0));
    vec2 sgn = vec2(local.x < 0.0 ? -1.0 : 1.0, local.y < 0.0 ? -1.0 : 1.0);
    vec2 sdfDir = normalize(gradRaw * sgn + vec2(0.00001));

    // Bevel height field and its analytic derivative along sdfDir for the normal:
    // h(t), t = clamp(-d/uBevel), dh/dd = dh/dt * (-1/uBevel), and t^p is reused
    // (t^(p-1) = t^p / t) -- one sqrt, two pow total instead of six.
    float tH = clamp(-dist / uBevel, 0.0, 1.0);
    vec4 lutH = textureLod(uOpticsLut, vec2(tH, 0.5), 0.0);
    float h = lutH.r;
    float dhDt = lutH.g;
    float dhDd = clamp(-dhDt / uBevel, -0.5, 0.5);
    vec3 normal = normalize(vec3(-dhDd * sdfDir * 42.0, 1.0));
    float depth = clamp(1.0 - h, 0.0, 1.0);
    float edge = smoothstep(uBevel * 0.35, 0.0, -dist);

    vec4 lutE = textureLod(uOpticsLut, vec2(edge, 0.5), 0.0);
    vec2 refr = -(sdfDir * uRefract * lutE.b);
    vec2 origin = uCenter + uShift;
    vec2 magnified = local / ((uMag * h) + 1.0);
    float lod = max(mix(uBlurC, uBlurE, lutE.a) + uBlurShift, 0.0);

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
      if (uHasBack > 0.5 || uProcParams.x > 0.5) {
        // One back sample at the green (unshifted) coords composited over all three
        // channels: dispersion offsets are a fraction of the refraction itself, so
        // shifting the back layer per channel is invisible but costs two samples.
        vec4 bk = (uHasBack > 0.5) ? sampleLayer(uBack, baseCuv + refrPx, uBackRect, lod, uSize) : vec4(0.0);
        if (uProcParams.x > 0.5) {
          vec4 proc = evalProceduralLayer((baseCuv + refrPx) * uSize);
          bk = vec4(bk.rgb + proc.rgb * (1.0 - bk.a), bk.a + proc.a * (1.0 - bk.a));
        }
        glass = bk.rgb + glass * (1.0 - bk.a);
        glass += vec3(1.0 - (bk.a + texelG.w * (1.0 - bk.a))) * uSurface;
      } else {
        glass += vec3(1.0 - texelR.w, 1.0 - texelG.w, 1.0 - texelB.w) * uSurface;
      }
    }

    float nx = local.x / uHalf.x;
    // Top reflection (vec3 factor) stays separate: it applies before the frost mix.
    vec3 topF = clamp(vec3(1.0) - vec3(1.0, 1.0, 0.72) * (smoothstep(0.75, -0.05, local.y / uHalf.y) * (nx * -0.12 + 1.0) * uTopRefl * 0.6 + 0.02), vec3(0.0), vec3(1.0));
    glass *= pow(topF, vec3(0.45454545454545453));
    float depthPow = textureLod(uOpticsLut, vec2(depth, 0.5), 0.0).b;
    glass = mix(glass, mix(uFrostCenter, uFrostEdge, depthPow), uFrost);

    // Inner shading: the three scalar gamma factors multiply into one pow
    // (product of x^gamma terms == (product)^gamma for non-negative factors).
    float up = clamp(-sdfDir.y, 0.0, 1.0);
    float left = clamp(-sdfDir.x, 0.0, 1.0);
    float right = clamp(sdfDir.x, 0.0, 1.0);
    float down = clamp(sdfDir.y, 0.0, 1.0);
    float in1 = clamp(1.0 - smoothstep(uBevel * -0.19, uBevel * -0.024, dist) * (up + left * 0.6 + right * 0.3 + down * 0.15) * uInner * 2.2, 0.0, 1.0);
    float in2 = clamp(1.0 - smoothstep(uBevel * -0.73, uBevel * -0.13, dist) * left * uInner * 2.0, 0.0, 1.0);
    float ez = (dist + uBevel * 0.45) / (uBevel * 0.26);
    float in3 = clamp(1.0 - exp(-ez * ez) * (right * 0.9 + up * 0.5 + left * 0.4 + down * 0.3) * uInner * 1.5, 0.0, 1.0);
    glass *= pow(in1 * in2 * in3, 0.45454545454545453);

    float lightCos = dot(sdfDir, uLightDir);
    float facing = clamp(lightCos, 0.0, 1.0);
    vec3 rimCol = mix(vec3(1.0, 1.0, 1.0), mix(vec3(0.82, 0.9, 1.08), vec3(1.2, 0.95, 0.78), smoothstep(0.1, -0.5, nx)), down * 0.6);
    float away = clamp(-lightCos, 0.0, 1.0);
    float lean = uLightMix * 0.4;
    rimCol = mix(rimCol, vec3(0.12, 0.6, 1.2), mix(left, away, lean) * 0.85);
    float rimW = max(uDevicePx * 1.1, 1.0);
    float nz = clamp(1.0 - normal.z, 0.0, 1.0);
    float nz2 = nz * nz;
    float ly = local.y / 30.0;
    glass += rimCol * ((smoothstep(rimW * 1.6, 0.0, abs(dist + rimW * 1.8)) * mix(right * right * exp(-ly * ly) * 0.9 + down * down * 0.2 + left * left * 0.55, facing * facing * 0.9 + away * away * 0.55, lean) * uRim) + (nz2 * nz2 * nz2) * mix(right, facing, lean) * 0.02);
    glass += vec3(1.0, 0.92, 0.86) * (smoothstep(0.72, 0.98, depth) * down * uCaustic);

    glass = mix(glass, vec3(1.0), uLight.w * max(1.0 - length((p - uCenter) - uLight.xy) / max(uLight.z, 0.001), 0.0));
  }

  // Outside the lens: only the control's own layers and its shadow. Inside: the glass.
  vec4 outside = vec4(backBase.rgb, backBase.a + (1.0 - backBase.a) * shadowA);
  vec4 behind = mix(outside, vec4(clamp(glass, vec3(0.0), vec3(1.0)), 1.0), mask);
  vec4 col = fg + behind * (1.0 - fg.a);
  // Digit sprites ride on top of the foreground (hidden like fg inside clear glass).
  vec4 dig = evalDigitOverlay(px) * (1.0 - mask * (1.0 - uFrost) * uFgHide);
  col = dig + col * (1.0 - dig.a);
  outColor = max(col, vec4(0.0));
}
