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
vec4 uBackRect;
vec4 uFrontRect;
};
uniform sampler2D uBack;
uniform sampler2D uFront;
uniform sampler2D uPage;

in vec2 vUv;
out vec4 outColor;

float sdfDist(vec2 qq) {
  return length(max(qq, 0.0)) + min(max(qq.x, qq.y), 0.0) - uRadius;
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

vec4 sampleBackdrop(vec2 c, float lodV) {
  vec4 pg = samplePage(c, lodV);
  if (uHasBack < 0.5) {
    return pg;
  }
  vec4 bk = sampleLayer(uBack, c, uBackRect, lodV, uSize);
  return vec4(bk.rgb + pg.rgb * (1.0 - bk.a), bk.a + pg.a * (1.0 - bk.a));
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
  vec2 px = vec2(vUv.x, 1.0 - vUv.y) * uSize;
  vec2 p = px / uUnit;
  vec2 cuv = px / uSize;

  vec2 local = (p - uCenter) / uStretch;
  vec2 q = (abs(local) - uHalf) + vec2(uRadius);
  float dist = sdfDist(q);

  float aa = max(fwidth(dist), 0.0001);
  float mask = smoothstep(aa, -aa, dist) * uLensOn;

  // Glass drop shadow as a premultiplied black: blended over the framebuffer it dims
  // what is underneath by exactly the old `keep` factor, without replacing it.
  float shadowA = (mask < 0.999 && uShOp > 0.001) ? shadowAlpha(local, dist, px) : 0.0;

  // Fully transparent pixel (outside lens and shadow, nothing of our own here):
  // discard instead of paying for blending and framebuffer write bandwidth.
  if (mask <= 0.001 && shadowA <= 0.001 && uHasBack < 0.5 && uHasFront < 0.5) {
    discard;
  }

  // Foreground (premultiplied, transparent where empty), optionally hidden in clear glass.
  vec4 fgTexel = (uHasFront > 0.5) ? sampleLayer(uFront, cuv, uFrontRect, 0.0, uSize) : vec4(0.0);
  vec4 fg = fgTexel * (1.0 - mask * (1.0 - uFrost) * uFgHide);

  // The control's own back content at this pixel (transparent where it drew nothing).
  // This is the ONLY backdrop-derived term outside the lens: page pixels are never
  // re-emitted, so the quad is transparent elsewhere and cannot occlude siblings.
  vec4 backBase = (uHasBack > 0.5) ? sampleLayer(uBack, cuv, uBackRect, 0.0, uSize) : vec4(0.0);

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
    float tp = pow(tH, 0.7142857142857143);
    float inner = 1.0 - tp;
    float h = sqrt(max(1.0 - inner * inner, 0.0));
    float dhDt = (tH > 0.0 && tH < 1.0 && h > 0.0001) ? (0.7142857142857143 * inner * (tp / tH) / h) : 0.0;
    float dhDd = clamp(-dhDt / uBevel, -0.5, 0.5);
    vec3 normal = normalize(vec3(-dhDd * sdfDir * 42.0, 1.0));
    float depth = clamp(1.0 - h, 0.0, 1.0);
    float edge = smoothstep(uBevel * 0.35, 0.0, -dist);

    vec2 refr = -(sdfDir * uRefract * pow(edge, 1.6));
    vec2 origin = uCenter + uShift;
    vec2 magnified = local / ((uMag * h) + 1.0);
    float lod = max(mix(uBlurC, uBlurE, pow(edge, 1.3)) + uBlurShift, 0.0);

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
        vec4 bk = sampleLayer(uBack, baseCuv + refrPx, uBackRect, lod, uSize);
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
    glass = mix(glass, mix(uFrostCenter, uFrostEdge, pow(depth, 1.6)), uFrost);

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
  outColor = max(col, vec4(0.0));
}
