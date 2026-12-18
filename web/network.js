// Only category, agent, device and timestamp enter the visualiser.
(function () {
'use strict'
const network=document.getElementById('network')
const ctx=network.getContext('2d')
ctx.lineCap='round'
const remoteColors=new Map([['Laptop','#d9a1ff'],['Desktop','#65e8f8']])
const devices=['Server',...remoteColors.keys()]
const duration=260
const symbols={
 Monitoring:'M1.5 12H6l3-9 5.5 18 3-9h5',
 Intelligence:'M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2ZM9 9h6v6H9ZM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3',
 Web:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2C6 7 6 17 12 22C18 17 18 7 12 2Z',
 Discord:'M9 5 8 3.8 4.6 5C2 8.4 1.2 14 1.4 17.4L6.6 20 8 17.7M15 5l1-1.2 3.4 1.2C22 8.4 22.8 14 22.6 17.4L17.4 20 16 17.7M6.8 5.8Q12 4 17.2 5.8M6.6 17Q12 19.3 17.4 17M9.5 12.5a1 1.4 0 1 1-2 0 1 1.4 0 1 1 2 0M16.5 12.5a1 1.4 0 1 1-2 0 1 1.4 0 1 1 2 0',
 Obsidian:'M3.5 16 6 7 14 1.8 19 8 20 18 13 22 6 21Z M14 2 11 11 13 22 M11 11 19 8 M3.5 16 11 11',
 Tools:'M13 6a6 6 0 0 1 7-4l-4 4 2 2 4-4a6 6 0 0 1-7.5 7.4L6 20a2.2 2.2 0 0 1-3-3l8.6-8.6Z',
 Tests:'M8 2h8M10 2v7L3 20q-.5 2 2 2h14q2.5 0 2-2L14 9V2M7 14h10',
 Memory:'M3 6q9-6 18 0v12q-9 6-18 0ZM3 6q9 6 18 0M3 12q9 6 18 0',
 Productivity:'M3 5h18v16H3z M7 2v5M17 2v5M3 10h18',
 MemoMind:'M2 11h8v4a4 4 0 0 1-8 0Zm12 0h8v4a4 4 0 0 1-8 0ZM10 12h4M2 11l3-6M22 11l-3-6',
 Media:'M6 3v18l15-9Z',Development:'M7 6 1 12l6 6M17 6l6 6-6 6M14 3 10 21',
 Networking:'M9 2h6v6H9zM12 8v5M5 16v-3h14v3M2 16h6v6H2zM16 16h6v6h-6z',
 Infrastructure:'M3 3h18v7H3zM3 14h18v7H3zM6 6.5h2M6 17.5h2',
 Creative:'M12 2Q12 12 22 12Q12 12 12 22Q12 12 2 12Q12 12 12 2Z',
 Environment:'M3 10l9-8 9 8v11h-6v-8H9v8H3Z'
}

function dot(x,y,r,color,alpha=1,weight=0){
 ctx.globalAlpha=alpha*opacity;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);
 if(weight){ctx.strokeStyle=color;ctx.lineWidth=weight;ctx.stroke()}else{ctx.fillStyle=color;ctx.fill()}
}
function stroke(p,c,w,a){ctx.globalAlpha=a*opacity;ctx.beginPath();p.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.lineWidth=w;ctx.strokeStyle=c;ctx.stroke()}
function glow(x,y,color,r=32,a=.5){
 let grad=ctx.createRadialGradient(x,y,0,x,y,r);grad.addColorStop(0,color);grad.addColorStop(.4,color+'55');grad.addColorStop(1,color+'00');dot(x,y,r,grad,a)
}
function word(x,y,t,size,align='center',weight=600){
 ctx.save();ctx.globalAlpha=opacity;ctx.font=weight+' '+size+'px Lato';ctx.textAlign=align;ctx.textBaseline='middle';ctx.fillStyle='white';ctx.shadowColor='#090d18';ctx.shadowBlur=12;ctx.fillText(t,x,y);ctx.restore()
}
// Each path stops at its tool icon. The first branch is shared by neighbours.
const linksByTool=[
 ['Web',273,38,0,[515,90,473,60,415,67,363,73,353,39,296,38]],
 ['Discord',87,121,0,[512,90,483,71,407,98,304,136,207,95,110,121]],
 ['Memory',399,148,0,[536,94,515,103,488,128,465,150,446,143,420,148]],
 ['Obsidian',202,230,1,[535,225,492,252,430,233,334,202,315,251,225,230]],
 ['Productivity',98,294,1,[532,225,484,262,411,268,300,276,215,316,119,294]],
 ['MemoMind',85,38,0,[537,98,497,87,426,97,224,128,252,43,106,38]],
 ['Media',367,303,1,[537,226,504,246,469,275,440,301,436,297,388,303]],
 ['Intelligence',503,34,0,[551,97,566,72,546,52,537,43,530,36,522,34]],
 ['Development',989,45,0,[796,92,840,58,890,64,928,68,937,49,968,45]],
 ['Tools',1215,101,1,[818,219,838,131,964,116,1047,106,1109,70,1192,101]],
 ['Networking',1149,25,0,[861,93,879,118,999,90,1061,76,1064,28,1128,25]],
 ['Tests',1118,216,1,[813,223,848,187,947,200,992,206,1038,223,1095,216]],
 ['Infrastructure',970,288,1,[813,223,837,247,881,268,910,282,922,284,949,288]],
 ['Creative',834,32,0,[772,95,768,70,789,48,798,39,799,37,814,32]],
 ['Environment',1240,298,1,[874,225,895,243,1021,246,1144,249,1154,299,1219,298]],
 ['Monitoring',900,177,0,[761,99,794,125,822,148,839,162,851,176,879,177]]
]
const routes=[0,1].map(agent=>linksByTool.map(([name,x,y,base,v])=>{
 // Move the start tangent with the agent, then merge into the shared tool branch.
 v=v.slice()
 v[1]+=(agent-base)*125
 v[3]+=(agent-base)*43
 const dir=Math.sign(x-660),cy=agent?225:100,pts=[[660+dir*34,cy]]
 for(let j=0;j<12;j+=6){
  const [a,b]=pts.at(-1),[c,e,g,h,k,l]=v.slice(j,j+6)
  for(let n=1;n<=70;n++){
   const t=n/70,r=1-t
   pts.push([r*r*r*a+3*r*r*t*c+3*r*t*t*g+t*t*t*k,r*r*r*b+3*r*r*t*e+3*r*t*t*h+t*t*t*l])
  }
 }
 const strands=Array.from({length:5},(_,j)=>pts.map(([u,w],n)=>
   [u,w+Math.sin(n*Math.PI/140)*(Math.sin(n*.053+.44*j+x*.004)*(j+1)*2.4+3*(j-2))]))
 return {pts,strands}
}))
const tools=new Map(linksByTool.map(([name],i)=>[name,i]))
const seen=new Map(), lights=new Map(), pulses=[]
const reduced=window.matchMedia('(prefers-reduced-motion: reduce)')
const agents=['HAL','Codex'], origins=[document.querySelector('.lens'),document.querySelector('.cx')]
const agentColors=origins.map(node=>getComputedStyle(node).getPropertyValue('--halo').trim())
const held=[null,null], brief=[0,0], fadeMs=6000
origins.forEach(node=>node.style.setProperty('--signal-fade',fadeMs+'ms'))
let visible=true, frame=0, expiry=0, opacity=1
function branch(i,agent,color,active){
  const {pts,strands}=routes[agent][i],x=linksByTool[i][1]
  const s=i%2?1:-1
  stroke(pts,color,active?1.75:1.1,active ? .8 : .23)
  for(let j=0;j<(active?5:2);j++)stroke(strands[j],color,.85,active ? .35 : .095)
  for(let j=0;j<3+(i%4!==0);j++){
   let n=40+(i*13+j*23)%86,[ax,ay]=pts[n],lx=ax+Math.sign(x-660)*(j*4+20),ly=ay+(j%2?1:-1)*s*(9+(n%17))
   ctx.beginPath();ctx.moveTo(ax,ay);ctx.quadraticCurveTo((lx+ax)*.5,ay,lx,ly)
   ctx.strokeStyle=color;ctx.globalAlpha=(active ? .36 : .18)*opacity;ctx.lineWidth=.95;ctx.stroke()
   dot(lx,ly,active?2:1.65,color,active?.77:.38)
  }

}
// The fast pulse marks a new event. Smaller dots follow the same curve for
// as long as its light lasts, without redrawing the entire map on every frame.
const flows=new Map()
function startFlow({agent,i,color,device}){
 const {pts}=routes[agent][i]
 const group=document.createElement('span')
 group.className='signal-flow'
 group.setAttribute('aria-hidden','true')
 group.style.color=color
 network.after(group)
 // Match the design canvas to 120rem × 100vh. Arc-length offsets keep
 // the speed even on the bends and independent of the TV's resolution.
 let length=0
 const frames=pts.map(([x,y],n)=>{
   if(n)length+=Math.hypot(x-pts[n-1][0],y-pts[n-1][1])
   return {transform:'translate3d('+x/16+'rem,'+y*100/1080+'vh,0)',offset:length}
 })
 for(const point of frames){
   point.offset/=length
   point.opacity=Math.min(1,point.offset*12,(1-point.offset)*15)
 }
 const count=Math.max(2,Math.round(length/135))
 const period=Math.max(2400,length/85*1000)
 const phase=(i*.31+agent*.21+devices.indexOf(device)/3)%1
 for(let n=0;n<count;n++){
   const particle=document.createElement('i')
   group.appendChild(particle)
   particle.animate(frames,{duration:period,delay:-period*(n+phase)/count,iterations:Infinity})
 }
 return group
}
function syncFlows(now){
 for(const [key,group] of flows){
   if(reduced.matches||!lights.has(key)){
     for(const motion of group.getAnimations({subtree:true}))motion.cancel()
     group.remove()
     flows.delete(key)
   }
 }
 if(reduced.matches)return
 for(const [key,lamp] of lights){
   if(!flows.has(key))flows.set(key,startFlow(lamp))
   flows.get(key).style.opacity=lampStrength(lamp,now)
 }
}
function lampStrength(lamp,now){
 return Math.max(0,Math.min(1,1-(now-lamp.until)/fadeMs))
}
function draw(now=performance.now()){
 syncFlows(now)
 ctx.clearRect(0,0,1320,332)
 const lit=new Map()
 linksByTool.forEach(([,x,y,base],i)=>branch(i,base,'#bed6ef',false))
 for(const event of lights.values()){
   opacity=lampStrength(event,now)
   branch(event.i,event.agent,event.color,true)
   if(opacity>=(lit.get(event.i)?.strength||0))lit.set(event.i,{color:event.color,strength:opacity})
   opacity=1
 }
 for(const [i,[name,x,y]] of linksByTool.entries()){
  const {color,strength=0}=lit.get(i)||{},active=strength>0,size=25+strength*6
  opacity=strength
  if(active)glow(x,y,color,47,.42)
  ctx.save();ctx.translate(x-size/2,y-size/2);ctx.scale(size/24,size/24);ctx.lineJoin='round'
  ctx.strokeStyle=active?'white':'#d7e4f3';ctx.lineWidth=1.55;ctx.globalAlpha=.62+.38*strength
  ctx.shadowColor=active?color:'#08101d';ctx.shadowBlur=6+strength*7
  ctx.stroke(new Path2D(symbols[name]));ctx.restore()
  if(active)word(x,y+30,name,18)
  opacity=1
 }
 document.getElementById('activityText').textContent=Array.from(lights.values(),e=>
   e.device+' '+(e.agent?'Codex':'HAL')+' · '+linksByTool[e.i][0]).join(', ')
}
function animate(now){
 frame=0
 clearTimeout(expiry)
 let next=Infinity
 for(const [key,lamp] of lights){
   if(lamp.until>now)next=Math.min(next,lamp.until-now)
   else if(reduced.matches||now-lamp.until>=fadeMs)lights.delete(key)
   else next=Math.min(next,50)
 }
 draw(now)
 for(let i=pulses.length-1;i>=0;i--){
   const {agent,i:index,color,start}=pulses[i],f=(now-start)/duration
   if(f>=1||reduced.matches){pulses.splice(i,1);continue}
   if(f<=0)continue
   const pts=routes[agent][index].pts
   const n=Math.ceil(f*140),begin=Math.max(0,n-26),[u,v]=pts[n]
   const grad=ctx.createLinearGradient(...pts[begin],u,v)
   grad.addColorStop(0,color+'00');grad.addColorStop(.75,color);grad.addColorStop(1,'white')
   stroke(pts.slice(begin,n+1),grad,3.4,1);glow(u,v,color,27,.8);dot(u,v,5.2,color);dot(u,v,3.3,'white')
 }
 if(pulses.length)frame=requestAnimationFrame(animate)
 else if(Number.isFinite(next))expiry=setTimeout(()=>animate(performance.now()),Math.max(1,next))
}
function clear(){
 clearTimeout(expiry);cancelAnimationFrame(frame);frame=0
 origins.forEach((node,i)=>{clearTimeout(brief[i]);node.classList.remove('running')})
 held.fill(null)
 lights.clear();pulses.length=0;draw()
}
function receive(events,running=[],maxAge=40){
 if(!visible||document.hidden||!Array.isArray(events)){clear();return}
 const now=Date.now()/1000, tick=performance.now()
 for(const [key,t] of seen)if(now-t>45)seen.delete(key)
 const batch=new Map()
 for(const e of events.slice(-48)){
   if(!e||!tools.has(e.tool)||!devices.includes(e.device)||!agents.includes(e.agent)||
      !Number.isFinite(e.at)||now-e.at>maxAge||e.at-now>5)continue
   const key=[e.agent,e.device,e.tool].join('/')
   if(e.at<=(seen.get(key)||0))continue
   seen.set(key,e.at)
   const agent=agents.indexOf(e.agent)
   const color=e.agent==='HAL'||e.device==='Server'?agentColors[agent]:remoteColors.get(e.device)
   batch.set(key,{i:tools.get(e.tool),color,device:e.device,agent})
 }
 let changed=batch.size>0
 for(const [key,e] of batch){
   lights.set(key,{...e,until:tick+1750})
   if(!reduced.matches)pulses.push({...e,start:tick+pulses.length*65})
 }
 agents.forEach((name,agent)=>{
   const active=running.includes(name)
   clearTimeout(brief[agent])
   // An entire short turn can fit between two samples. Show its observed events once.
   const flash=!active&&!held[agent]&&Array.from(batch.values()).some(e=>e.agent===agent)
   origins[agent].classList.toggle('running',active||flash)
   if(flash)brief[agent]=setTimeout(()=>origins[agent].classList.remove('running'),450)
   let key=held[agent]
   if(active){
     for(const [k,e] of batch)if(e.agent===agent)key=k
     // No recent tool during this turn. Hold the model icon without inventing a pulse.
     if(!key){
       key=name+'/Server/Intelligence'
       lights.set(key,{agent,device:'Server',color:agentColors[agent],i:tools.get('Intelligence')})
     }
     lights.get(key).until=Infinity
   }else key=null
   if(key!==held[agent]){
     const prior=lights.get(held[agent])
     if(prior&&prior.until===Infinity)prior.until=tick
     held[agent]=key
     changed=true
   }
 })
 if(changed){cancelAnimationFrame(frame);animate(tick)}
}
window.HomeNetwork={receive,visible(value){visible=value;if(!value)clear()}}
document.addEventListener('visibilitychange',()=>{if(document.hidden)clear()})
reduced.addEventListener('change',()=>{
 cancelAnimationFrame(frame)
 animate(performance.now())
})
document.fonts.ready.then(()=>draw())
draw()
})()
