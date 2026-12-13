/* The real Microduck in the page: Pollen's robot model (duck3d/, from make_duck3d.py), posed joint by joint.
 *
 *   const duck = await Duck3D.create(canvas)        // rejects if WebGL or the model is missing
 *   duck.pose('STAND' | 'SIT')
 *   duck.set({neck, head_pitch, head_yaw, head_roll, body_pitch, body_z, mouth})   // a keyframe's fields
 *   duck.at(keyframes, t)                           // the keyframes' pose at time t (s), as robotd blends them
 *
 * Head values are the same head command a carol's keyframes hold (radians, head_pitch > 0 is beak down), added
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
  const FS = `precision mediump float;varying vec3 vn;varying vec3 vw;uniform vec4 col;uniform vec3 eye;uniform float floor_;
void main(){
 if(floor_>0.){float r=length(vw.xy);float a=smoothstep(.16,.0,r)*.45;gl_FragColor=vec4(0.,0.,0.,a);return;}
 vec3 N=normalize(vn);vec3 E=normalize(eye-vw);if(dot(N,E)<0.)N=-N;
 vec3 L1=normalize(vec3(.6,.5,.9)),L2=normalize(vec3(-.7,-.4,.3));
 float d=max(dot(N,L1),0.)*.75+max(dot(N,L2),0.)*.25;
 float sp=pow(max(dot(reflect(-L1,N),E),0.),32.)*.25;float rim=pow(1.-max(dot(N,E),0.),3.)*.18;
 gl_FragColor=vec4(col.rgb*(.32+d)+sp+rim,1.);}`;

  async function create(canvas, opts = {}) {
    const base = opts.base || here + 'duck3d/';
    const gl = canvas.getContext('webgl', { antialias: true, alpha: true, premultipliedAlpha: false });
    if (!gl) throw new Error('no WebGL');
    const [model, bin] = await Promise.all([
      fetch(base + 'model.json').then(r => { if (!r.ok) throw new Error('no model'); return r.json() }),
      fetch(base + 'model.bin').then(r => { if (!r.ok) throw new Error('no model'); return r.arrayBuffer() })]);

    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o);
      if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o };
    const prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(prog); gl.useProgram(prog);
    const U = n => gl.getUniformLocation(prog, n), aP = gl.getAttribLocation(prog, 'p'), aN = gl.getAttribLocation(prog, 'n');

    /* each mesh: flat-shaded triangles (position + face normal) */
    const bufs = {};
    for (const [id, m] of Object.entries(model.meshes)) {
      const v = new Float32Array(bin, m.v[0], m.v[1] * 3), f = new Uint32Array(bin, m.f[0], m.f[1] * 3);
      const out = new Float32Array(f.length * 6);
      for (let i = 0; i < f.length; i += 3) {
        const a = f[i]*3, b = f[i+1]*3, c = f[i+2]*3;
        const ux = v[b]-v[a], uy = v[b+1]-v[a+1], uz = v[b+2]-v[a+2], wx = v[c]-v[a], wy = v[c+1]-v[a+1], wz = v[c+2]-v[a+2];
        let nx = uy*wz-uz*wy, ny = uz*wx-ux*wz, nz = ux*wy-uy*wx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
        for (let k = 0; k < 3; k++) { const s = f[i+k]*3, o = (i+k)*6;
          out[o] = v[s]; out[o+1] = v[s+1]; out[o+2] = v[s+2]; out[o+3] = nx; out[o+4] = ny; out[o+5] = nz }
      }
      const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, out, gl.STATIC_DRAW);
      bufs[id] = { b, n: f.length };
    }
    const fl = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, fl);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-.3,-.3,0,0,0,1, .3,-.3,0,0,0,1, .3,.3,0,0,0,1, -.3,-.3,0,0,0,1, .3,.3,0,0,0,1, -.3,.3,0,0,0,1]), gl.STATIC_DRAW);

    const jointsOf = model.bodies.map(() => []);
    for (const j of model.joints) jointsOf[j.body].push(j);
    let posture = 'STAND', cmd = {}, yaw = opts.yaw ?? 0.65, pitch = opts.pitch ?? 0.2, queued = false;

    function bodyMatrices() {
      const P = model.poses[posture], q = {};
      for (const [k, v] of Object.entries(P.joints)) q[k] = v;
      q.neck_pitch += cmd.neck || 0; q.head_pitch += cmd.head_pitch || 0;
      q.head_yaw += cmd.head_yaw || 0; q.head_roll += cmd.head_roll || 0;
      q.mouth = MOUTH_CLOSED + Math.min(1, Math.max(0, cmd.mouth ?? 0.1)) * (MOUTH_OPEN - MOUTH_CLOSED);
      const W = [];
      model.bodies.forEach((b, i) => {
        if (i === 0) { W.push(I()); return }
        let m = i === 1 ? mul(T(0, 0, P.root[2] + (cmd.body_z || 0)), axisAngle([0, 1, 0], cmd.body_pitch || 0))
                        : mul(W[b.parent], mul(T(...b.pos), Q(b.quat)));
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
      const tgt = [0.01, 0, posture === 'SIT' ? 0.1 : 0.14], d = (opts.dist || 0.62) * Math.max(1, 0.9 * canvas.clientHeight / canvas.clientWidth);
      const eye = [tgt[0] + d*Math.cos(pitch)*Math.cos(yaw), tgt[1] + d*Math.cos(pitch)*Math.sin(yaw), tgt[2] + d*Math.sin(pitch)];
      gl.uniformMatrix4fv(U('P'), false, persp(0.6, w / h, 0.02, 5));
      gl.uniformMatrix4fv(U('V'), false, lookAt(eye, tgt, [0, 0, 1]));
      gl.uniform3fv(U('eye'), eye);
      const at = b => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(aP); gl.enableVertexAttribArray(aN);
        gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 24, 0); gl.vertexAttribPointer(aN, 3, gl.FLOAT, false, 24, 12) };
      /* the shadow on the floor */
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.uniform1f(U('floor_'), 1); gl.uniformMatrix4fv(U('M'), false, I()); at(fl); gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.disable(gl.BLEND); gl.depthMask(true); gl.uniform1f(U('floor_'), 0);
      const W = bodyMatrices();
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

    const FIELDS = ['neck', 'head_pitch', 'head_yaw', 'head_roll', 'body_pitch', 'body_z', 'mouth'];
    const api = {
      pose(p) { posture = p === 'SIT' || p === 'sit' ? 'SIT' : 'STAND'; redraw(); return api },
      set(c) { cmd = { ...c }; redraw(); return api },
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
  window.Duck3D = { create };
})();
