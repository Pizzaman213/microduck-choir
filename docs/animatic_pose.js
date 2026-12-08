function pose(i,t,B0){let B=B0;
 const bar=Math.floor(B/4)+1,bb=B-(bar-1)*4,sec=secAt(bar),p={roll:0,yaw:0,lift:0,nod:0,bob:0,beak:0,flake:0,doing:[]};
 const late=(i===2&&bar===35);if(late)B=B-1;            // Bolt comes in one beat late in chorus 2
 const st=ST[sec.st[i]];p.doing.push(late?"one beat late!":st.t);
 const ph=B%1,hit=Math.max(0,Math.cos(Math.PI*ph));
 if(st.nod)p.nod+=st.nod*hit;
 if(st.bob){const f=B%2;p.bob+=st.bob*Math.max(0,Math.cos(Math.PI*f))}
 if(st.dance){p.yaw+=20*Math.sin(Math.PI*B/2);p.roll+=17*Math.sin(Math.PI*B+1);p.lift+=10*Math.sin(Math.PI*B/2)}
 if(sec.sway){p.roll+=sec.sway*Math.sin(Math.PI*B/4);p.yaw+=sec.sway*.6*Math.sin(Math.PI*B/8);p.doing.push(`sway ${sec.sway}°`)}
 for(const e of EV){if(e[0]!==i)continue;const s=(e[1]-1)*4+(e[2]-1),L=e[3],x=B-s;if(x<0||x>L+1)continue;const on=x<=L,k=on?ease(x/Math.min(.6,L)):1-ease((x-L)/1),q=e[5];
  switch(e[4]){
  case"lift":p.lift+=q*k;break;
  case"turn":p.yaw+=q*k;if(on)p.doing.push(`turn ${q>0?"right":"left"}`);break;
  case"tilt":p.roll+=q*k;if(on)p.doing.push("head tilt");break;
  case"quack":if(on){p.beak=Math.max(p.beak,1-x/L);p.doing.push("QUACK")}break;
  case"wobble":if(on){p.roll+=q*Math.sin(Math.PI*x/2);p.doing.push("the Wobble")}break;
  case"freeze":if(on){p.roll*=.05;p.yaw*=.05;p.doing.push("freeze")}break;
  case"flake":if(on)p.flake=1;else p.flake=Math.max(0,1-(x-L)*2);break;
  case"shake":if(on){p.roll+=q*Math.sin(2*Math.PI*1.5*(x*D.beat));p.doing.push("the Shake")}break;
  case"nod":if(on){p.nod+=9*Math.max(0,Math.cos(Math.PI*(x%1)));p.doing.push("nod every beat")}break;
  case"nod13":if(on){const f=x%2;p.nod+=9*Math.max(0,Math.cos(Math.PI*f));p.doing.push("nod on 1 and 3")}break;
  case"bob24":if(on){const f=(x+1)%2;p.bob+=10*Math.max(0,Math.cos(Math.PI*f));p.doing.push("bob on 2 and 4")}break;
  case"bob13":if(on){const f=x%2;p.bob+=10*Math.max(0,Math.cos(Math.PI*f));p.doing.push("bob on 1 and 3")}break;
  case"kick":if(on){const f=x%2;p.bob+=12*Math.max(0,Math.cos(Math.PI*f));p.nod+=8*Math.max(0,Math.cos(Math.PI*f));p.doing.push("kick: bob and nod on 1 and 3")}break;
  case"snare":if(on){const f=(x+1)%2;p.nod+=8*Math.max(0,Math.cos(Math.PI*f));p.roll+=10*Math.max(0,Math.cos(Math.PI*f));p.doing.push("snare: nod and head flick on 2 and 4")}break;
  case"hats":if(on){p.yaw+=8*Math.sin(Math.PI*x);p.nod+=3*Math.max(0,Math.cos(Math.PI*((x*2)%1)));p.doing.push("hats: head ticks on the 8ths")}break;
  case"freestyle":if(on){p.yaw+=20*Math.sin(Math.PI*x/2);p.roll+=17*Math.sin(Math.PI*x+1);p.lift+=10*Math.sin(Math.PI*x/2);p.bob+=10*Math.max(0,Math.cos(Math.PI*(x%1)));p.doing.push("the Freestyle")}break;}}
 p.roll=Math.max(-17,Math.min(17,p.roll));return p}
// ---------- intro walk-on: real walking, and Bolt's real fall ----------
// ---------- intro walk-on: real walking, and Bolt's real fall ----------
const ENTER=1950,V=300;            // px per second, about 0.26 m/s
const ENTER=1950,V=300;            // px per second, about 0.26 m/s
const WALK=[{t0:.2},{t0:.9},{t0:1.5}];
const WALK=[{t0:.2},{t0:.9},{t0:1.5}];
const TRIP=2.76,LAND=3.3,STILL=4.1,RAMP=4.7,UP=6.4,GO=6.7,HURRY=420;
const TRIP=2.76,LAND=3.3,STILL=4.1,RAMP=4.7,UP=6.4,GO=6.7,HURRY=420;
function walkOn(i,t){
function walkOn(i,t){
 const goal=X[i];let r={x:goal,walk:0,fall:0,legs:0,label:""};
 const goal=X[i];let r={x:goal,walk:0,fall:0,legs:0,label:""};
 if(t>11)return r;
 if(t>11)return r;
 if(i<2||t<TRIP){const x=ENTER-V*Math.max(0,t-WALK[i].t0);if(x>goal){r.x=x;r.walk=t>WALK[i].t0?1:0;r.label=t>WALK[i].t0?"walking on (walk policy)":"waiting off stage"}else if(i===2&&t<TRIP){r.x=x;r.walk=1;r.label="walking on (walk policy)"}return r}
 if(i<2||t<TRIP){const x=ENTER-V*Math.max(0,t-WALK[i].t0);if(x>goal){r.x=x;r.walk=t>WALK[i].t0?1:0;r.label=t>WALK[i].t0?"walking on (walk policy)":"waiting off stage"}else if(i===2&&t<TRIP){r.x=x;r.walk=1;r.label="walking on (walk policy)"}return r}
 const xt=ENTER-V*(TRIP-WALK[2].t0);
 const xt=ENTER-V*(TRIP-WALK[2].t0);
 if(t<LAND){const k=(t-TRIP)/(LAND-TRIP);r.x=xt;r.fall=88*k*k;r.legs=k;r.label="trips! limp_fall: goes limp for a soft landing";return r}
 if(t<LAND){const k=(t-TRIP)/(LAND-TRIP);r.x=xt;r.fall=88*k*k;r.legs=k;r.label="trips! limp_fall: goes limp for a soft landing";return r}
 if(t<STILL){r.x=xt;r.fall=88+3*Math.sin((t-LAND)*18)*Math.exp(-(t-LAND)*6);r.legs=1;r.label="lying still until the gyro goes quiet";return r}
 if(t<STILL){r.x=xt;r.fall=88+3*Math.sin((t-LAND)*18)*Math.exp(-(t-LAND)*6);r.legs=1;r.label="lying still until the gyro goes quiet";return r}
 if(t<RAMP){r.x=xt;r.fall=88;r.legs=1-ease((t-STILL)/(RAMP-STILL));r.label="pose ramp: legs back to the standing pose (0.6 s)";return r}
 if(t<RAMP){r.x=xt;r.fall=88;r.legs=1-ease((t-STILL)/(RAMP-STILL));r.label="pose ramp: legs back to the standing pose (0.6 s)";return r}
 if(t<UP){const k=(t-RAMP)/(UP-RAMP);r.x=xt;r.fall=88*(1-ease(k))-6*Math.sin(Math.PI*k)*(k>.6?1:0);r.label="standing network gets him up";return r}
 if(t<UP){const k=(t-RAMP)/(UP-RAMP);r.x=xt;r.fall=88*(1-ease(k))-6*Math.sin(Math.PI*k)*(k>.6?1:0);r.label="standing network gets him up";return r}
 if(t<GO){r.x=xt;r.fall=2*Math.sin((t-UP)*30);r.label="steady";return r}
 if(t<GO){r.x=xt;r.fall=2*Math.sin((t-UP)*30);r.label="steady";return r}
 const x=xt-HURRY*(t-GO);if(x>goal){r.x=x;r.walk=1.4;r.label="hurrying to his mark"}else r.label="";return r}
 const x=xt-HURRY*(t-GO);if(x>goal){r.x=x;r.walk=1.4;r.label="hurrying to his mark"}else r.label="";return r}
// ---------- camera ----------
// ---------- camera ----------
const SH={wide:[900,520,.74],front:[800,500,1],close:[800,440,3.1],low:[800,560,1.12],side:[800,500,1.05],solo:[800,480,1.55]};
function cam(sec,bar,B){let s=sec.shot,name=s;
 if(s==="pull"){const k=ease((B-4)/8);const a=SH.close,b=SH.wide;return[[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k,a[2]+(b[2]-a[2])*k],k<1?"Close-up, pulling back":"Wide"]}
 if(s==="push"){const k=ease((B-42*4)/16);const a=SH.wide,b=SH.front;return[[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k,a[2]+(b[2]-a[2])*k],k<1?"Wide, pushing in":"Front"]}
 if(s==="auto"){const c=["front","close","wide","low"][Math.floor((bar-sec.a)/2)%4];return[SH[c],"Auto cut: "+c]}
 return[SH[s],{front:"Front",close:"Close-up, Quill",low:"Low angle",side:"Side",solo:"Soloist: Quill",wide:"Wide"}[s]]}
const SKY={dusk:[75,62,99],night:[19,26,44],day:[169,205,230]};
// ---------- render ----------
let last=0;
function frame(){
 if(!D)return requestAnimationFrame(frame);
 const t=(window.__T!=null?window.__T:au.currentTime),B=Math.max(0,beatPos(t)),bar=Math.floor(B/4)+1,beat=Math.floor(B%4)+1,sec=secAt(bar);
 const dt=Math.min(.05,Math.max(0,t-last));last=t;
 // sky crossfade: dusk to night over bars 16 to 17, night to day over bars 42.5 to 44
 const n1=ease((B-60)/5),n2=ease((B-166)/6);const c=SKY.dusk.map((v,k)=>v+(SKY.night[k]-v)*n1).map((v,k)=>v+(SKY.day[k]-v)*n2);
 $("sky").setAttribute("fill",`rgb(${c.map(Math.round).join(",")})`);$("moon").setAttribute("opacity",(.6+.4*n1)*(1-n2));
 const [cv,label]=cam(sec,bar,B);$("cam").setAttribute("transform",`translate(800 450) scale(${cv[2]}) translate(${-cv[0]} ${-cv[1]})`);
 $("spot").setAttribute("opacity",sec.shot==="solo"?1:0);
 for(let i=0;i<3;i++){const p=pose(i,t,B),g=$("d"+i),w=walkOn(i,t);
  const piv=-34*S;$("p"+i).setAttribute("transform",`translate(${w.x} ${GY}) rotate(${-w.fall} ${piv} 0)`);
  const st=Math.sin(t*2*Math.PI*2.4*Math.max(1,w.walk));
  g.querySelector(".legL").setAttribute("transform",w.walk?`translate(0 ${-7*Math.max(0,st)})`:`rotate(${-22*w.legs} -16 -118)`);
  g.querySelector(".legR").setAttribute("transform",w.walk?`translate(0 ${-7*Math.max(0,-st)})`:`rotate(${14*w.legs} 16 -118)`);
  if(w.walk)p.roll+=3*st;
  if(w.fall>20)p.roll=0;
  if(w.label)p.doing.unshift(w.label);
  g.querySelector(".bob").setAttribute("transform",`translate(0 ${p.bob})`);
  g.querySelector(".neck").setAttribute("transform",`rotate(${p.nod*.5} 0 -160)`);
  const yaw=p.yaw*Math.PI/180;
  g.querySelector(".head").setAttribute("transform",`translate(0 ${-p.lift*.6+p.nod*.4}) rotate(${-p.roll} 0 -224) translate(${Math.sin(yaw)*6} 0) scale(${Math.cos(yaw)*.25+.75} 1)`);
  g.querySelector(".face").setAttribute("transform",`translate(${Math.sin(yaw)*14} 0)`);
  g.querySelector(".jaw").setAttribute("transform",`translate(0 ${Math.min(1,p.beak)*9})`);
  g.querySelector(".flake").setAttribute("opacity",p.flake);
  const pl=g.querySelector(".plume");if(pl)pl.setAttribute("transform",`rotate(${p.roll*.8} 0 -316)`);
  const cy=g.querySelector(".cym");if(cy)cy.setAttribute("transform",`translate(0 ${Math.min(1,p.beak)*-3})`);
  g.style.opacity=(sec.shot==="solo"&&i!==1)?.45:1;
  $("m"+i).style.width=Math.round(Math.min(1,(Math.abs(p.roll)+Math.abs(p.yaw)+p.nod+p.bob+Math.abs(p.lift))/40)*100)+"%";$("w"+i).textContent=p.doing.join(" · ")}
 // lights flick on through bar 2 to 3
 bulbEls.forEach((b,k)=>b.setAttribute("opacity",B>=4+k*.3?1:.15));
 // snow
 const dens=[0,25,60,40,110,160][sec.snow],big=sec.snow===3;
 flakeEls.forEach((el,k)=>{const f=flakes[k];f.y+=f.v*dt*(sec.snow===5?3:1);f.x+=Math.sin(t*1.3+f.ph)*.4+(sec.snow===5?3:0);if(f.y>900){f.y=-10;f.x=Math.random()*1600}if(f.x>1600)f.x-=1600;
  const show=k<(big?40:dens);el.setAttribute("cx",f.x);el.setAttribute("cy",f.y);el.setAttribute("r",big?f.r*2.4:f.r);el.setAttribute("opacity",show?.9:0)});
 // texts
 let ly="";for(const l of LYR){if(B>=(l[0]-1)*4+(l[1]-1))ly=l[2]}$("lyric").textContent=ly;
 $("tShot").textContent=label;$("tSec").textContent=`${sec.n}, bars ${sec.a} to ${sec.b}`;$("tBar").textContent=`bar ${bar}.${beat}`;
 $("clock").textContent=`${fmt(t)} / ${fmt(D.length)}`;$("head").style.left=(Math.min(1,t/D.length)*100)+"%";
 $("fade").style.opacity=Math.max(0,Math.min(1,(t-146.2)/2.4));
 requestAnimationFrame(frame)}
const fmt=s=>`${Math.floor(s/60)}:${(s%60).toFixed(1).padStart(4,"0")}`;
function seek(t){au.currentTime=Math.max(0,t);last=au.currentTime}
$("play").addEventListener("click",()=>{if(au.paused){au.play().catch(e=>{$("err").textContent="The browser blocked audio playback: "+e.message})}else au.pause()});
au.addEventListener("play",()=>$("play").textContent="Pause");au.addEventListener("pause",()=>$("play").textContent="Play");
$("back").addEventListener("click",()=>{const B=beatPos(au.currentTime);seek(barTime(Math.max(1,Math.floor(B/4)),1))});
$("fwd").addEventListener("click",()=>{const B=beatPos(au.currentTime);seek(barTime(Math.floor(B/4)+2,1))});
document.addEventListener("keydown",e=>{if(e.target.tagName==="BUTTON"&&e.key===" ")return;if(e.key===" "){e.preventDefault();$("play").click()}});
fetch("data.json").then(r=>r.json()).then(j=>{D=j;requestAnimationFrame(frame)}).catch(e=>{$("err").textContent="Could not load the timing data: "+e.message});
}
const SH={wide:[900,520,.74],front:[800,500,1],close:[800,440,3.1],low:[800,560,1.12],side:[800,500,1.05],solo:[800,480,1.55]};
function cam(sec,bar,B){let s=sec.shot,name=s;
 if(s==="pull"){const k=ease((B-4)/8);const a=SH.close,b=SH.wide;return[[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k,a[2]+(b[2]-a[2])*k],k<1?"Close-up, pulling back":"Wide"]}
 if(s==="push"){const k=ease((B-42*4)/16);const a=SH.wide,b=SH.front;return[[a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k,a[2]+(b[2]-a[2])*k],k<1?"Wide, pushing in":"Front"]}
 if(s==="auto"){const c=["front","close","wide","low"][Math.floor((bar-sec.a)/2)%4];return[SH[c],"Auto cut: "+c]}
 return[SH[s],{front:"Front",close:"Close-up, Quill",low:"Low angle",side:"Side",solo:"Soloist: Quill",wide:"Wide"}[s]]}
const SKY={dusk:[75,62,99],night:[19,26,44],day:[169,205,230]};
