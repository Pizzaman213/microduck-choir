/* The real Microduck in the page: Pollen's robot model (duck3d/, from make_duck3d.py), posed joint by joint.
 *
 *   const duck = await Duck3D.create(canvas)        // rejects if WebGL or the model is missing
 *   duck.pose('STAND' | 'SIT')
 *   duck.set({neck, head_pitch, head_yaw, head_roll, body_pitch, body_z, mouth})   // a keyframe's fields
 *   duck.at(keyframes, t)                           // the keyframes' pose at time t (s), as robotd blends them
 *
 * duck.sim(take, fps, t) instead replays what Pollen's simulator recorded for a carol (robotd, the official
 * policies, MuJoCo): the whole body. Without one, head values are the same head command a carol's keyframes hold (radians, head_pitch > 0 is beak down), added
 * to the pose's joints; the mouth is 0..1, mapped as duck-control does (-5° closed, 30° open). It is kinematic:
 * the joints go where the command says, with no physics and no walking policy. Drag to turn the duck.
 */
(function () {
  const MOUTH_CLOSED = -5 * Math.PI / 180, MOUTH_OPEN = 30 * Math.PI / 180;
  const here = document.currentScript ? new URL('.', document.currentScript.src).href : './';

  /* 4x4 matrices, column-major */
  const I = () => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  function mul(a, b) { const o = new Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
      let s = 0; for (let k = 0; k < 4; k++) s += a[k*4+r] * b[c*4+k]; o[c*4+r] = s }
    return o }
  const T = (x, y, z) => [1,0,0,0, 0,1,0,0, 0,0,1,0, x,y,z,1];
  function Q([w, x, y, z]) { return [
    1-2*(y*y+z*z), 2*(x*y+w*z), 2*(x*z-w*y), 0,
    2*(x*y-w*z), 1-2*(x*x+z*z), 2*(y*z+w*x), 0,
    2*(x*z+w*y), 2*(y*z-w*x), 1-2*(x*x+y*y), 0, 0,0,0,1] }
  const axisAngle = ([x, y, z], a) => { const s = Math.sin(a/2); return Q([Math.cos(a/2), x*s, y*s, z*s]) };
  function persp(fov, asp, n, f) { const t = 1/Math.tan(fov/2);
    return [t/asp,0,0,0, 0,t,0,0, 0,0,(f+n)/(n-f),-1, 0,0,2*f*n/(n-f),0] }
  function lookAt(e, c, u) {
    const sub = (a,b) => [a[0]-b[0],a[1]-b[1],a[2]-b[2]], nrm = a => { const l = Math.hypot(...a); return a.map(v => v/l) };
    const cr = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]], dt = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
    const z = nrm(sub(e, c)), x = nrm(cr(u, z)), y = cr(z, x);
    return [x[0],y[0],z[0],0, x[1],y[1],z[1],0, x[2],y[2],z[2],0, -dt(x,e),-dt(y,e),-dt(z,e),1] }

  const VS = `attribute vec3 p;attribute vec3 n;uniform mat4 P,V,M;varying vec3 vn;varying vec3 vw;
void main(){vec4 w=M*vec4(p,1.);vw=w.xyz;vn=mat3(M)*n;gl_Position=P*V*w;}`;
  /* the floor: Isaac Sim's plain grey ground, a faint 10 cm grid, the duck's soft shadow, fading out far away */
  const FS = (deriv) => `${deriv ? '#extension GL_OES_standard_derivatives : enable\n' : ''}precision highp float;
varying vec3 vn;varying vec3 vw;uniform vec4 col;uniform vec3 eye;uniform float floor_;uniform vec2 foot;
void main(){
 if(floor_>0.){
  vec2 g=vw.xy/.1;float line=0.;
  ${deriv ? 'vec2 w=fwidth(g);vec2 gr=abs(fract(g-.5)-.5)/max(w,1e-4);line=(1.-min(min(gr.x,gr.y),1.))*(1.-smoothstep(.04,.2,max(w.x,w.y)));' : ''}
  float sh=smoothstep(.15,.0,length(vw.xy-foot))*.38+smoothstep(.06,.0,length(vw.xy-foot))*.15;
  vec3 c=vec3(.6,.605,.61)*(1.-line*.09)*(1.-sh);
  float d=length(vw.xy-eye.xy);float a=1.-smoothstep(.9,2.6,d);
  gl_FragColor=vec4(c,a);return;}
 vec3 N=normalize(vn);vec3 E=normalize(eye-vw);if(dot(N,E)<0.)N=-N;
 vec3 L1=normalize(vec3(.5,.45,.95)),L2=normalize(vec3(-.7,-.5,.35));
 float d=max(dot(N,L1),0.)*.7+max(dot(N,L2),0.)*.22+max(N.z,0.)*.08;
 vec3 H=normalize(L1+E);float sp=pow(max(dot(N,H),0.),48.)*.22;float rim=pow(1.-max(dot(N,E),0.),3.)*.12;
 vec3 c=col.rgb*(.34+d)+sp+rim;gl_FragColor=vec4(pow(c,vec3(.96)),1.);}`;

  async function create(canvas, opts = {}) {
    const base = opts.base || here + 'duck3d/';
    const gl = canvas.getContext('webgl', { antialias: true, alpha: true, premultipliedAlpha: false });
    if (!gl) throw new Error('no WebGL');
    const [model, bin] = await Promise.all([
      fetch(base + 'model.json').then(r => { if (!r.ok) throw new Error('no model'); return r.json() }),
      fetch(base + 'model.bin').then(r => { if (!r.ok) throw new Error('no model'); return r.arrayBuffer() })]);

    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o);
      if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o };
    const prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); const deriv = !!gl.getExtension('OES_standard_derivatives');
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS(deriv)));
    gl.linkProgram(prog); gl.useProgram(prog);
    const U = n => gl.getUniformLocation(prog, n), aP = gl.getAttribLocation(prog, 'p'), aN = gl.getAttribLocation(prog, 'n');

    /* each mesh at full detail: int16 positions in the mesh's box, uint16 triangles. Shaded smooth across each
       surface and sharp at the CAD edges: a corner takes the normals of the triangles at its vertex that turn
       less than 35° from its own. */
    const COS = Math.cos(35 * Math.PI / 180), bufs = {};
    for (const [id, m] of Object.entries(model.meshes)) {
      const q = new Int16Array(bin, m.v[0], m.v[1] * 3), f = new Uint16Array(bin, m.f[0], m.f[1] * 3), nv = m.v[1], nf = m.f[1];
      const v = new Float32Array(nv * 3);
      for (let i = 0; i < nv * 3; i++) v[i] = m.lo[i % 3] + (q[i] + 32768) / 65535 * m.size[i % 3];
      const fn = new Float32Array(nf * 3), un = new Float32Array(nf * 3);
      for (let t = 0; t < nf; t++) {
        const a = f[t*3]*3, b = f[t*3+1]*3, c = f[t*3+2]*3;
        const ux = v[b]-v[a], uy = v[b+1]-v[a+1], uz = v[b+2]-v[a+2], wx = v[c]-v[a], wy = v[c+1]-v[a+1], wz = v[c+2]-v[a+2];
        const nx = uy*wz-uz*wy, ny = uz*wx-ux*wz, nz = ux*wy-uy*wx, l = Math.hypot(nx, ny, nz) || 1;
        fn[t*3] = nx; fn[t*3+1] = ny; fn[t*3+2] = nz; un[t*3] = nx/l; un[t*3+1] = ny/l; un[t*3+2] = nz/l;
      }
      const cnt = new Uint32Array(nv + 1);
      for (let i = 0; i < f.length; i++) cnt[f[i] + 1]++;
      for (let i = 0; i < nv; i++) cnt[i + 1] += cnt[i];
      const fill = cnt.slice(0, nv), adj = new Uint32Array(f.length);
      for (let i = 0; i < f.length; i++) adj[fill[f[i]]++] = (i / 3) | 0;
      const out = new Float32Array(f.length * 6);
      for (let i = 0; i < f.length; i++) {
        const t = (i / 3) | 0, vi = f[i], o = i * 6;
        let nx = 0, ny = 0, nz = 0;
        for (let k = cnt[vi]; k < cnt[vi + 1]; k++) { const u = adj[k];
          if (un[u*3]*un[t*3] + un[u*3+1]*un[t*3+1] + un[u*3+2]*un[t*3+2] >= COS) { nx += fn[u*3]; ny += fn[u*3+1]; nz += fn[u*3+2] } }
        const l = Math.hypot(nx, ny, nz) || 1;
        out[o] = v[vi*3]; out[o+1] = v[vi*3+1]; out[o+2] = v[vi*3+2]; out[o+3] = nx/l; out[o+4] = ny/l; out[o+5] = nz/l;
      }
      const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, out, gl.STATIC_DRAW);
      bufs[id] = { b, n: f.length };
    }
    const F = 4, fl = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, fl);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-F,-F,0,0,0,1, F,-F,0,0,0,1, F,F,0,0,0,1, -F,-F,0,0,0,1, F,F,0,0,0,1, -F,F,0,0,0,1]), gl.STATIC_DRAW);

    const jointsOf = model.bodies.map(() => []);
    for (const j of model.joints) jointsOf[j.body].push(j);
    let posture = 'STAND', yaw = opts.yaw ?? 0.65, pitch = opts.pitch ?? 0.2, queued = false;
    let simq = null, look = null;

    /* Smoothing as on the robot: robotd low-passes each head command at 50 Hz (alpha 0.5, the value the
       policies were trained with), then the servos follow it with a lag (here a second low-pass, alpha 0.3 a
       tick, about 50 ms). Sitting down and standing up blend over about a second and a half. */
    const FIELDS = ['neck', 'head_pitch', 'head_yaw', 'head_roll', 'body_pitch', 'body_z', 'mouth'];
    const want = { mouth: 0.1 }, lp = { mouth: 0.1 }, cur = { mouth: 0.1 };
    let sitW = 0, sitWant = 0, last = 0, ticking = false;
    function step(now) {
      const n = Math.min(50, Math.max(1, Math.round((now - last) / 20))); last = now;
      let moving = false;
      for (let k = 0; k < n; k++) {
        for (const f of FIELDS) {
          const w = want[f] || 0;
          lp[f] = (lp[f] || 0) + 0.5 * (w - (lp[f] || 0));
          cur[f] = (cur[f] || 0) + 0.3 * (lp[f] - (cur[f] || 0));
          if (Math.abs(cur[f] - w) > 1e-4) moving = true;
        }
        sitW += Math.max(-0.0133, Math.min(0.0133, sitWant - sitW));
        if (sitW !== sitWant) moving = true;
      }
      draw();
      if (moving && !simq) requestAnimationFrame(step); else ticking = false;
    }
    const kick = () => { if (simq) return redraw(); if (!ticking) { ticking = true; last = performance.now() - 20; requestAnimationFrame(step) } };

    function bodyMatrices() {
      const S = model.poses.STAND, Si = model.poses.SIT, q = {}, u = sitW * sitW * (3 - 2 * sitW);
      let root;
      if (simq) {
        model.joints.forEach(j => { q[j.name] = simq[j.qpos] });
        root = mul(T(simq[0], simq[1], simq[2]), Q([simq[3], simq[4], simq[5], simq[6]]));
      } else {
        for (const k of Object.keys(S.joints)) q[k] = S.joints[k] + (Si.joints[k] - S.joints[k]) * u;
        q.neck_pitch += cur.neck || 0; q.head_pitch += cur.head_pitch || 0;
        q.head_yaw += cur.head_yaw || 0; q.head_roll += cur.head_roll || 0;
        q.mouth = MOUTH_CLOSED + Math.min(1, Math.max(0, cur.mouth ?? 0.1)) * (MOUTH_OPEN - MOUTH_CLOSED);
        root = mul(T(0, 0, S.root[2] + (Si.root[2] - S.root[2]) * u + (cur.body_z || 0)), axisAngle([0, 1, 0], cur.body_pitch || 0));
      }
      const W = [];
      model.bodies.forEach((b, i) => {
        if (i === 0) { W.push(I()); return }
        let m = i === 1 ? root : mul(W[b.parent], mul(T(...b.pos), Q(b.quat)));
        for (const j of jointsOf[i]) m = mul(m, mul(T(...j.pos), mul(axisAngle(j.axis, q[j.name] || 0), T(-j.pos[0], -j.pos[1], -j.pos[2]))));
        W.push(m);
      });
      return W;
    }

    function draw() {
      queued = false;
      const dpr = Math.min(2, window.devicePixelRatio || 1), w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
      if (!w || !h) return;
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h }
      gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      const W = bodyMatrices(), h0 = simq ? Math.min(0.14, Math.max(0.1, W[1][14] + 0.02)) : 0.14 - 0.04 * sitW * sitW * (3 - 2 * sitW);
      const goal = [W[1][12] + 0.01, W[1][13], h0];
      look = !look || !simq ? goal : look.map((v, i) => v + (goal[i] - v) * 0.06);
      const tgt = look, d = (opts.dist || 0.62) * Math.max(1, 0.9 * canvas.clientHeight / canvas.clientWidth);
      const eye = [tgt[0] + d*Math.cos(pitch)*Math.cos(yaw), tgt[1] + d*Math.cos(pitch)*Math.sin(yaw), tgt[2] + d*Math.sin(pitch)];
      gl.uniformMatrix4fv(U('P'), false, persp(0.6, w / h, 0.02, 5));
      gl.uniformMatrix4fv(U('V'), false, lookAt(eye, tgt, [0, 0, 1]));
      gl.uniform3fv(U('eye'), eye);
      const at = b => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(aP); gl.enableVertexAttribArray(aN);
        gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 24, 0); gl.vertexAttribPointer(aN, 3, gl.FLOAT, false, 24, 12) };
      /* the floor, under the duck's feet */
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1f(U('floor_'), 1); gl.uniform2f(U('foot'), W[1][12] + 0.005, W[1][13]);
      gl.uniformMatrix4fv(U('M'), false, I()); at(fl); gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.disable(gl.BLEND); gl.uniform1f(U('floor_'), 0);
      for (const g of model.geoms) {
        const b = bufs[g.mesh]; if (!b) continue;
        gl.uniformMatrix4fv(U('M'), false, mul(W[g.body], mul(T(...g.pos), Q(g.quat))));
        gl.uniform4fv(U('col'), g.rgba); at(b.b); gl.drawArrays(gl.TRIANGLES, 0, b.n);
      }
    }
    const redraw = () => { if (!queued) { queued = true; requestAnimationFrame(draw) } };

    /* drag to turn */
    let drag = null;
    canvas.style.touchAction = 'none'; canvas.style.cursor = 'grab';
    canvas.addEventListener('pointerdown', e => { drag = [e.clientX, e.clientY, yaw, pitch]; canvas.setPointerCapture(e.pointerId); canvas.style.cursor = 'grabbing' });
    canvas.addEventListener('pointermove', e => { if (!drag) return;
      yaw = drag[2] - (e.clientX - drag[0]) * 0.01; pitch = Math.max(-0.2, Math.min(1.2, drag[3] + (e.clientY - drag[1]) * 0.01)); redraw() });
    const up = () => { drag = null; canvas.style.cursor = 'grab' };
    canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
    new ResizeObserver(redraw).observe(canvas);

    const api = {
      pose(p) { posture = p === 'SIT' || p === 'sit' ? 'SIT' : 'STAND'; sitWant = posture === 'SIT' ? 1 : 0; kick(); return api },
      set(c) { for (const f of FIELDS) want[f] = c[f] ?? (f === 'mouth' ? 0.1 : 0); kick(); return api },
      /* jump straight to a pose, without the smoothing (a new carol, a seek) */
      snap() { for (const f of FIELDS) { lp[f] = cur[f] = want[f] || 0 } sitW = sitWant; draw(); return api },
      /* replay a simulator recording (Duck3D.loadSim): the whole body, every joint, at time t (s) */
      sim(take, fps, t) {
        if (!take) { simq = null; look = null; kick(); return api }
        const n = take.length / 22, x = Math.max(0, Math.min(n - 1, t * fps)), i = Math.floor(x), j = Math.min(n - 1, i + 1), a = x - i;
        const q = new Float64Array(22);
        for (let c = 0; c < 22; c++) { const s = c >= 3 && c < 7 ? 32767 : 1e4; q[c] = (take[i*22+c] * (1 - a) + take[j*22+c] * a) / s }
        const l = Math.hypot(q[3], q[4], q[5], q[6]) || 1; for (let c = 3; c < 7; c++) q[c] /= l;
        simq = q; redraw(); return api;
      },
      at(kf, t) {
        if (!kf || !kf.length) return api.set({});
        let i = 0; while (i < kf.length - 1 && kf[i + 1].t <= t) i++;
        const a = kf[i], b = kf[Math.min(i + 1, kf.length - 1)], u = b.t > a.t ? Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t))) : 0, c = {};
        for (const f of FIELDS) c[f] = (a[f] || 0) + ((b[f] || 0) - (a[f] || 0)) * u;
        return api.set(c);
      },
      draw,
    };
    draw();
    return api;
  }
  /* a carol's simulator recording, carols/<id>/<id>.sim (tools/sim/motion.py), or null if it has none */
  async function loadSim(url) {
    const r = await fetch(url).catch(() => null);
    if (!r || !r.ok) return null;
    const b = await r.arrayBuffer(), dv = new DataView(b);
    if (b.byteLength < 16 || String.fromCharCode(...new Uint8Array(b, 0, 4)) !== 'DSIM') return null;
    const fps = dv.getUint16(6, true), ns = dv.getUint32(8, true), nt = dv.getUint32(12, true);
    return { fps, sit: new Int16Array(b, 16, ns * 22), stand: new Int16Array(b, 16 + ns * 44, nt * 22) };
  }
  window.Duck3D = { create, loadSim };
})();
