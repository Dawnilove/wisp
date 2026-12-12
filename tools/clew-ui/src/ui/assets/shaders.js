// WebGL2 거리장(SDF) 인스턴싱 셰이더 렌더러 (외부 라이브러리 0개).
// 심우주 성운 · 털실 꼬임 · 잔털 림 · 구체 음영 · 발광 펄스를 단일 드로우 배치로 그린다.
"use strict";

const ClewShader = (() => {
  function createRenderer(surface) {
    const gl = surface.getContext("webgl2", { alpha: false, antialias: false, depth: false });
    if (!gl) return null;
    const program = gl.createProgram();
    function attach(type, source) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    attach(gl.VERTEX_SHADER, `#version 300 es
      layout(location=0) in vec4 ends;
      layout(location=1) in vec4 tint;
      layout(location=2) in vec2 shape;
      uniform vec2 viewport;
      out vec2 local;
      flat out vec4 light;
      flat out vec3 form;
      void main() {
        vec2 d = ends.zw - ends.xy;
        float len = length(d);
        vec2 axis = len > .001 ? d/len : vec2(1.,0.);
        vec2 side = vec2(-axis.y, axis.x);
        vec2 uv = vec2(gl_VertexID & 1, gl_VertexID >> 1);
        float pad = shape.y <= 0. ? shape.x + 3. : (shape.y == 2.5 ? shape.x * 1.45 : shape.x * 2.6 + 2.);
        local = vec2(len * uv.x, 0.) + (uv * 2. - 1.) * pad;
        vec2 p = ends.xy + axis * local.x + side * local.y;
        if (shape.y == 1.5) {
          p = uv * viewport;
          local = (p - .5*viewport)/viewport.y;
        }
        gl_Position = vec4((p / viewport * 2. - 1.) * vec2(1.,-1.), 0., 1.);
        light = tint;
        form = vec3(len,shape);
      }`);
    attach(gl.FRAGMENT_SHADER, `#version 300 es
      precision highp float;
      in vec2 local;
      flat in vec4 light;
      flat in vec3 form;
      out vec4 color;
      float hash(vec2 p) {
        vec3 v = fract(p.xyx*vec3(.1031,.1030,.0973));
        v += dot(v,v.yzx+33.33);
        return fract((v.x+v.y)*v.z);
      }
      float mist(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f*f*(3.-2.*f);
        return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
                   mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
      }
      float fbm(vec2 p) {
        float v = 0., a = .52;
        mat2 rot = mat2(.8, -.6, .6, .8);
        for (int i = 0; i < 5; i++) {
          v += a * mist(p);
          p = rot * p * 2.04 + vec2(17.1, 31.7);
          a *= .5;
        }
        return v;
      }
      void main() {
        float r = form.y;
        float d = length(local - vec2(clamp(local.x,0.,form.x),0.));
        float gain;
        if (form.z == 1.5) {
          // 심우주 배경: 2단 도메인 워핑 은하수 강(좌상↘우하 교차축) + 암흑 리프트 + 웜 슬레이트 기저
          vec2 p = local + light.xy;
          vec2 q = vec2(fbm(p * 2.4 + vec2(3.1, 7.4)), fbm(p * 2.4 + vec2(9.2, 1.8)));
          float w = fbm(p * 3.1 + 1.85 * q);
          float wFine = fbm(p * 6.4 - 1.3 * q + vec2(4.7, 2.3));
          float band = p.y - .22 * p.x + .26 * (w - .5);
          float rift = exp(-42. * band * band) * smoothstep(.42, .80, wFine);
          float milky = exp(-7.5 * band * band) * smoothstep(.22, .84, w);
          float ridge = pow(max(0., 1. - abs(w * 2. - 1.)), 3.0) * exp(-10. * band * band);
          float arc = p.y + .38 * p.x + .14 + .22 * (q.x - .5);
          float teal = exp(-11. * arc * arc) * smoothstep(.28, .82, wFine);
          float bandRed = p.y + .26 * p.x - .22 + .22 * (w - .5);
          float crimson = exp(-15. * bandRed * bandRed) * smoothstep(.42, .82, w);
          vec3 sky = mix(vec3(7., 8., 17.), vec3(14., 15., 30.), exp(-3.5 * dot(local, local)));
          sky = mix(sky, vec3(34., 23., 68.), milky * .68);
          sky = mix(sky, vec3(13., 44., 66.), teal * .58);
          sky += vec3(50., 17., 36.) * crimson * .36;
          sky += vec3(44., 36., 76.) * ridge * .45;
          sky += vec3(38., 23., 12.) * exp(-22. * band * band) * smoothstep(.54, .88, w);
          // 은하수 중심을 가로지르는 암흑 성간 먼지 띠
          sky *= (1. - rift * .56);
          // 암흑대 가장자리에 성간 먼지와 작은 별무리를 집중시킨다.
          float lane = p.y + .52*p.x - .12 + .18*(q.y-.5);
          float dust = fbm(p*22. + 3.*q);
          float cloud = exp(-34.*lane*lane) * smoothstep(.22,.85,.56*wFine+.44*dust);
          float grains = pow(hash(floor(gl_FragCoord.xy)), 32.);
          sky *= vec3(.47,.64,.82);
          sky += mix(vec3(14.,56.,105.),vec3(110.,57.,88.),q.x) * cloud * (.48+ridge);
          sky += (8.+110.*cloud) * grains * vec3(.84,.91,1.);
          sky *= 1. - .39*smoothstep(.29,.98,length(local));
          color = vec4(sky / 255., 1.);
          return;
        } else if (form.z == 2.5) {
          // 천체 사진풍 다층 성운: 2단 도메인 워핑 FBM + 전리 가스 능선 + 암흑 먼지 기둥 + 소프트 톤매핑
          vec2 uv = (local - vec2(form.x * .5, 0.)) / r;
          float rad = length(uv * vec2(.82, 1.12));
          if (rad > 1.38) discard;
          float env = 1. - smoothstep(.18, 1.36, rad);
          vec2 seed = vec2(form.x * .37, form.x * .71);
          vec2 p = uv * 2.15 + seed;
          vec2 q = vec2(fbm(p), fbm(p + vec2(5.2, 1.3)));
          float w = fbm(p + 2.35 * q);
          float w2 = fbm(p * 1.9 - 1.6 * q + vec2(8.3, 2.8));
          float ridge = pow(max(0., 1. - abs(w * 2. - 1.)), 2.8);
          float body = smoothstep(.26, .84, w) * env;
          float darkDust = smoothstep(.48, .82, w2) * (1. - smoothstep(.15, 1.08, rad));
          float reflDist = length(uv - vec2(-.34, .28));
          float reflMask = exp(-reflDist * reflDist * 6.5) * smoothstep(.28, .85, w2);
          vec3 compRgb = vec3(
            1. - light.r * .65 + .25,
            clamp(light.g * .4 + .52, 0., 1.),
            clamp(1. - light.b * .45 + .35, 0., 1.)
          );
          vec3 gas = light.rgb * (body * .60 + ridge * env * .70);
          gas += compRgb * reflMask * .54;
          gas += vec3(1., .93, .82) * pow(ridge, 2.5) * env * .22;
          float lace = fbm(uv*18.+q*4.);
          gas *= (1. - darkDust * .83) * (.52 + lace*1.12);
          gas += light.rgb * env * smoothstep(.59,.78,lace) * ridge * .66;
          // 소프트 톤매핑: 백색 과노출(White-out) 원천 차단
          gas = gas / (1. + gas * .58);
          float alpha = darkDust * env * .48 * min(1., light.a * 1.2);
          color = vec4(gas * light.a, alpha);
          return;
        } else if (form.z == 1.) {
          // 항성 코로나 · 행성 대기권 림 + 털실 잔털 필라멘트 (코어는 순수 웜 골드/크림, 행성은 프레넬 분산)
          float edge = d - r;
          float reach = clamp(.115 * r, 2.0, 10.5);
          if (abs(edge) > 3.2 * reach) discard;
          vec2 dir = local / max(d, .001);
          float ang = atan(dir.y, dir.x);
          float swirl = fbm(vec2(ang * 3.2 + r * .07, edge * .22 + 2.4));
          float tufts = mist(dir * r * 1.5 + edge * .24);
          float fuzz = mist(dir * r * 3.1 + edge * .50);
          float nap = smoothstep(.24, .84, .45 * tufts + .30 * fuzz + .25 * swirl);
          float tips = 1. - smoothstep(0., reach * (.45 + nap), abs(edge));
          float rim = .70 - .26 * dir.y - .18 * dir.x;
          gain = rim * (.22 * exp(-abs(edge) / reach) + .86 * nap * tips);
          float reflection = smoothstep(-.42, .94, dir.x - .48 * dir.y);
          float halo = exp(-abs(edge) / (reach * 1.15)) * (.20 + .38 * reflection) * (.32 + .46 * swirl);
          // 반경이 큰 항성(r > 32)은 청색 성분을 빼고 순수 웜 골드 코로나로 유지
          vec3 coolAtmo = mix(vec3(.62, .74, 1.), vec3(1., .86, .66), smoothstep(-.3, .7, -dir.x + dir.y));
          vec3 warmAtmo = vec3(1., .86, .58);
          vec3 atmoRgb = mix(coolAtmo, warmAtmo, smoothstep(28., 40., r));
          color = vec4(light.a * (light.rgb * gain + atmoRgb * halo), 0.);
          return;
        } else if (form.z >= 4.) {
          // 두 올이 교차할 때 앞쪽 올만 밝아져야 꼬임이 끊겨 보이지 않는다.
          float phase = (form.z - 4. + clamp(local.x,0.,form.x))*.58;
          float split = .46*r*sin(phase);
          vec2 dy = local.y - vec2(split,-split);
          float end = local.x-clamp(local.x,0.,form.x);
          vec2 dist = sqrt(dy*dy+end*end);
          vec2 cover = 1.-smoothstep(vec2(.58*r-.48),vec2(.58*r+.48),dist);
          vec2 ridge = exp(-4.6*dist*dist/(r*r));
          float front = .5+.5*cos(phase);
          float wool = max(cover.x,cover.y);
          float shine = mix(ridge.y,ridge.x,front);
          float nap = .075*cos(phase*4.+local.y*4.) * smoothstep(.4, 1.4, r);
          float haze = .07*exp(-d*d/(r*r+1.));
          float yarn = wool*(.26+nap+.92*shine)+haze;
          color = vec4(light.rgb*light.a*yarn,wool*min(1.,light.a*1.3));
          return;
        } else if (form.z <= 0.) {
          float along = clamp(local.x,0.,form.x) - form.z;
          float across = local.y / r;
          float twist = cos(along*1.16 + across*3.8);
          float wool = 1. - smoothstep(max(0.,r-.55),r+.55,d);
          float ply = .52 + .28*sqrt(max(0.,1.-across*across)) + .18*twist;
          float fiber = .34*exp(-18.*pow(abs(across-.32*twist),2.));
          float haze = .12*exp(-d*d/(r*r+2.));
          color = vec4(light.rgb*light.a*(wool*(ply+fiber)+haze),wool*min(1.,light.a*1.65));
          return;
        } else if (form.z == 3.25) {
          // 항성의 바깥 불꽃은 방향 벡터를 따라 휘어지므로 각도 경계에서 끊기지 않는다.
          float h = d/r - 1.;
          if (h < -.05 || h > 1.58) discard;
          vec2 ray = local / max(d,.001);
          vec2 curl = ray + vec2(-ray.y,ray.x)*h*.13;
          float plume = fbm(curl*12. + ray*h*3.);
          float wisps = mist(curl*92. + 7.*plume);
          float fire = exp(-max(h,0.)*(12.-9.*plume)) * (.18+.94*plume*wisps);
          float bloom = .28*exp(-2.6*max(h,0.));
          color = vec4(light.rgb*light.a*(fire+bloom)*(1.-smoothstep(1.,1.58,h)),0.);
          return;
        } else if (form.z == 3.5) {
          vec2 uv = abs(local)/r;
          float spikes = exp(-22.*min(uv.x,uv.y)-1.65*max(uv.x,uv.y));
          color = vec4(light.rgb * light.a * (spikes + .3*exp(-dot(uv,uv)*2.)),0.);
          return;
        } else if (form.z == 3.) {
          // 3D 천체 구체 본체: 구면 FBM 대기 난류 + 프레넬 대기권 산란 + 방향광/스페큘러
          vec2 p = local / r;
          float r2 = dot(p, p);
          float z = sqrt(max(0., 1. - r2));
          float mask = 1. - smoothstep(r - .7, r + .7, d);
          if (mask <= .001) discard;
          vec3 N = normalize(vec3(p, max(z, .001)));
          vec3 L = normalize(vec3(-.48, -.52, .70));
          float diff = max(0., dot(N, L));
          float fresnel = pow(1. - z, 2.6);
          float spec = pow(max(0., dot(reflect(-L, N), vec3(0., 0., 1.))), 14.) * .28;
          // 구면 투영 FBM 대기 구름(행성 표면 소용돌이)
          vec2 sp = p / (0.65 + 0.55 * z) * 2.6 + vec2(r * .13, r * .07);
          float swirl = fbm(sp + vec2(fbm(sp * 1.4), fbm(sp * 1.4 + 4.1)));
          vec3 baseCol = light.rgb * (.16 + .62 * diff + .34 * swirl * (.35 + .65 * diff));
          vec3 atmoRim = mix(light.rgb * 1.55 + vec3(.14, .16, .28), vec3(1., .92, .78), .35);
          vec3 finalRgb = baseCol + atmoRim * fresnel * .72 + vec3(1., .96, .88) * spec;
          color = vec4(finalRgb * light.a * mask, mask);
          return;
        } else {
          // 별빛 · 성진 스파클: 영롱한 백색 회절 코어 + 부드러운 채도 후광
          float q = d / r;
          float coreSpot = exp(-q * q * 7.5);
          float halo = exp(-q * q * 2.4) + .18 * exp(-q * q * .62);
          vec3 col = mix(light.rgb, vec3(1., .98, .94), coreSpot * .55);
          color = vec4(col * light.a * (halo + coreSpot * .42), 0.);
          return;
        }
        color = vec4(light.rgb * light.a * gain, 0.);
      }`);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const viewport = gl.getUniformLocation(program, "viewport");
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    const data = new Float32Array(16384 * 10);
    gl.bufferData(gl.ARRAY_BUFFER, data.byteLength, gl.DYNAMIC_DRAW);
    for (const [slot, width, offset] of [[0,4,0], [1,4,16], [2,2,32]]) {
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot, width, gl.FLOAT, false, 40, offset);
      gl.vertexAttribDivisor(slot, 1);
    }
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(5/255,7/255,18/255,1);
    let used = 0;
    function flush() {
      if (!used) return;
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, data, 0, used);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, used / 10);
      used = 0;
    }
    function emit(x, y, x2, y2, rgb, gain, radius, kind = 0) {
      if (used === data.length) flush();
      data[used++] = x; data[used++] = y;
      data[used++] = x2; data[used++] = y2;
      data[used++] = rgb[0]; data[used++] = rgb[1]; data[used++] = rgb[2];
      data[used++] = gain; data[used++] = radius; data[used++] = kind;
    }
    function begin(cw, ch, w, h) {
      if (surface.width !== cw || surface.height !== ch) {
        surface.width = cw;
        surface.height = ch;
      }
      gl.viewport(0, 0, cw, ch);
      gl.uniform2f(viewport, w, h);
      gl.clear(gl.COLOR_BUFFER_BIT);
    }
    return { begin, emit, flush };
  }

  return { createRenderer };
})();
