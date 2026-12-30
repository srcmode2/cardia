/* Resona standalone engine — same method as the Python backend:
   log-mel + physics fingerprint, robust baseline distance (centre+kNN),
   CLAP fusion, agent triage/route. State in localStorage. No demo data. */
(function(){
"use strict";
const SR=16000,N_FFT=1024,HOP=512,N_MELS=64;
const GROUPS={spectral_shape:[0,64,1.0],spectral_dynamics:[64,128,0.7],modulation:[128,192,0.7],physics:[192,206,1.0]};
function fft(re,im){const n=re.length;
  for(let i=1,j=0;i<n;i++){let bit=n>>1;for(;j&bit;bit>>=1)j^=bit;j^=bit;
    if(i<j){[re[i],re[j]]=[re[j],re[i]];[im[i],im[j]]=[im[j],im[i]];}}
  for(let len=2;len<=n;len<<=1){const ang=-2*Math.PI/len;
    for(let i=0;i<n;i+=len)for(let k=0;k<len/2;k++){
      const wr=Math.cos(ang*k),wi=Math.sin(ang*k),ur=re[i+k],ui=im[i+k];
      const vr=re[i+k+len/2]*wr-im[i+k+len/2]*wi,vi=re[i+k+len/2]*wi+im[i+k+len/2]*wr;
      re[i+k]=ur+vr;im[i+k]=ui+vi;re[i+k+len/2]=ur-vr;im[i+k+len/2]=ui-vi;}}}
let _fb=null;
function melFB(){ if(_fb)return _fb;
  const hz2mel=f=>2595*Math.log10(1+f/700), mel2hz=m=>700*(Math.pow(10,m/2595)-1);
  const pts=[]; for(let i=0;i<N_MELS+2;i++) pts.push(mel2hz(hz2mel(50)+(hz2mel(8000)-hz2mel(50))*i/(N_MELS+1)));
  const bins=pts.map(f=>Math.floor((N_FFT+1)*f/SR));
  _fb=[];
  for(let i=0;i<N_MELS;i++){const row=new Float64Array(N_FFT/2+1),lo=bins[i],ce=bins[i+1],hi=bins[i+2];
    for(let j=lo;j<ce;j++) if(ce>lo)row[j]=(j-lo)/(ce-lo);
    for(let j=ce;j<hi;j++) if(hi>ce)row[j]=(hi-j)/(hi-ce);
    _fb.push(row);}
  return _fb;}
function logMel(x){
  const mean=x.reduce((a,b)=>a+b,0)/x.length;
  let rms=0; const y=new Float64Array(x.length);
  for(let i=0;i<x.length;i++){y[i]=x[i]-mean;rms+=y[i]*y[i];}
  rms=Math.sqrt(rms/x.length)+1e-12;
  for(let i=0;i<y.length;i++)y[i]=y[i]/rms*0.1;
  const frames=Math.max(1,1+Math.floor((y.length-N_FFT)/HOP));
  const fb=melFB(), out=Array.from({length:N_MELS},()=>new Float64Array(frames));
  const win=new Float64Array(N_FFT);
  for(let i=0;i<N_FFT;i++)win[i]=0.5-0.5*Math.cos(2*Math.PI*i/(N_FFT-1));
  for(let fr=0;fr<frames;fr++){
    const re=new Float64Array(N_FFT),im=new Float64Array(N_FFT);
    for(let i=0;i<N_FFT;i++)re[i]=(y[fr*HOP+i]||0)*win[i];
    fft(re,im);
    const power=new Float64Array(N_FFT/2+1);
    for(let b=0;b<power.length;b++)power[b]=re[b]*re[b]+im[b]*im[b];
    for(let m=0;m<N_MELS;m++){let s=0;const row=fb[m];
      for(let b=0;b<power.length;b++)if(row[b])s+=row[b]*power[b];
      out[m][fr]=Math.log(s+1e-10);}}
  return out;}
function physics(x){
  const mean=x.reduce((a,b)=>a+b,0)/x.length;
  const y=Float64Array.from(x,v=>v-mean);
  let rms=0,peak=0; for(const v of y){rms+=v*v;peak=Math.max(peak,Math.abs(v));}
  rms=Math.sqrt(rms/y.length)||1e-12;
  const N=1<<Math.ceil(Math.log2(y.length));
  const re=new Float64Array(N),im=new Float64Array(N);
  for(let i=0;i<y.length;i++)re[i]=y[i]*(0.5-0.5*Math.cos(2*Math.PI*i/(y.length-1)));
  fft(re,im);
  const bins=N/2+1,power=new Float64Array(bins),spec=new Float64Array(bins);
  let total=0,centNum=0,domI=1;
  for(let b=0;b<bins;b++){power[b]=re[b]*re[b]+im[b]*im[b];spec[b]=Math.sqrt(power[b]);total+=power[b];
    centNum+=b*SR/N*power[b]; if(b>0&&spec[b]>spec[domI])domI=b;}
  const bandDefs=[[20,120],[120,400],[400,1200],[1200,3000],[3000,6000],[6000,SR/2]];
  const bands=bandDefs.map(([lo,hi])=>{let s=0;
    for(let b=0;b<bins;b++){const f=b*SR/N;if(f>=lo&&f<hi)s+=power[b];}return s/(total||1e-18);});
  // high-pass residual via FFT mask
  const hre=new Float64Array(N),him=new Float64Array(N);
  const rawRe=new Float64Array(N),rawIm=new Float64Array(N); rawRe.set(y); fft(rawRe,rawIm);
  for(let b=0;b<N;b++){const f=b<=N/2?b*SR/N:(b-N)*SR/N;
    if(Math.abs(f)>=400){hre[b]=rawRe[b];him[b]=rawIm[b];}}
  // inverse FFT via conjugate trick
  for(let i=0;i<N;i++)him[i]=-him[i]; fft(hre,him);
  const hp=new Float64Array(y.length);
  let hpRms=0,hpPeak=0;
  for(let i=0;i<y.length;i++){hp[i]=hre[i]/N;hpRms+=hp[i]*hp[i];hpPeak=Math.max(hpPeak,Math.abs(hp[i]));}
  hpRms=Math.sqrt(hpRms/y.length)||1e-12;
  let kurt=0,hfKurt=0;
  for(let i=0;i<y.length;i++){kurt+=Math.pow(y[i]/rms,4);hfKurt+=Math.pow(hp[i]/hpRms,4);}
  kurt=kurt/y.length-3; hfKurt=hfKurt/y.length-3;
  let logSum=0,pSum=0,hfPow=0,tonalI=0;
  for(let b=0;b<bins;b++){logSum+=Math.log(power[b]+1e-18);pSum+=power[b];
    const f=b*SR/N; if(f>=400){hfPow+=power[b]; if(spec[b]>spec[tonalI])tonalI=b;}}
  const flatness=Math.exp(logSum/bins)/((pSum/bins)+1e-18);
  const tonalFreq=tonalI*SR/N;
  const neigh=[]; for(let b=0;b<bins;b++){const f=b*SR/N;
    if(f>tonalFreq*0.6&&f<tonalFreq*1.7)neigh.push(spec[b]);}
  neigh.sort((a,b)=>a-b);
  const med=neigh[Math.floor(neigh.length/2)]||1e-12;
  const r=(v,d)=>Math.round(v*Math.pow(10,d))/Math.pow(10,d);
  return {rms_dbfs:r(20*Math.log10(rms+1e-12),1),crest_factor:r(peak/rms,2),kurtosis:r(kurt,2),
    hf_kurtosis:r(hfKurt,2),hf_crest_factor:r(hpPeak/hpRms,2),hf_energy_ratio:r(hfPow/(total||1e-18),4),
    spectral_flatness:r(Math.min(flatness,1),4),spectral_centroid_hz:Math.round(centNum/(total||1e-18)),
    dominant_freq_hz:r(domI*SR/N,1),tonal_peak_hz:Math.round(tonalFreq),
    tonal_prominence:r(spec[tonalI]/med,1),band_energy:bands.map(b=>r(b,4)),
    band_labels:["20–120","120–400","400–1.2k","1.2–3k","3–6k","6k+"],duration_s:r(y.length/SR,2)};}
function featureVector(x){
  const lm=logMel(x),shape=[],dyn=[],delta=[];
  for(let m=0;m<N_MELS;m++){const row=lm[m];
    const mu=row.reduce((a,b)=>a+b,0)/row.length;
    const sd=Math.sqrt(row.reduce((a,b)=>a+(b-mu)*(b-mu),0)/row.length);
    let d=0; for(let i=1;i<row.length;i++)d+=Math.abs(row[i]-row[i-1]);
    shape.push(mu);dyn.push(sd);delta.push(row.length>1?d/(row.length-1):0);}
  const p=physics(x);
  const phys=[p.crest_factor,p.kurtosis,p.hf_kurtosis,p.hf_crest_factor,p.hf_energy_ratio,
    p.spectral_flatness,Math.log10(p.spectral_centroid_hz+1),Math.log10(p.tonal_prominence+1),...p.band_energy];
  return {vec:[...shape,...dyn,...delta,...phys],physics:p};}
const median=a=>{const s=[...a].sort((x,y)=>x-y);return s.length%2?s[(s.length-1)/2]:(s[s.length/2-1]+s[s.length/2])/2;};
class Baseline{
  constructor(vecs){this.vectors=vecs;this.n=vecs.length;this.median=[];this.scale=[];
    for(let d=0;d<vecs[0].length;d++){const col=vecs.map(v=>v[d]);const med=median(col);
      const mad=median(col.map(v=>Math.abs(v-med)))*1.4826;
      this.median.push(med);this.scale.push(Math.max(mad,0.08*(Math.abs(med)+0.5),1e-3));}}
  z(vec){return vec.map((v,d)=>Math.max(-12,Math.min(12,(v-this.median[d])/this.scale[d])));}
  distance(vec){const z=this.z(vec);const per={};let tot=0,wsum=0;
    for(const[name,[a,b,w]]of Object.entries(GROUPS)){
      let s=0;for(let d=a;d<b;d++)s+=z[d]*z[d];
      const dist=Math.sqrt(s/(b-a));per[name]=Math.round(dist*1000)/1000;tot+=w*dist*dist;wsum+=w;}
    return [Math.sqrt(tot/wsum),per];}
  knn(vec,k=5){const z=this.z(vec);
    const ds=this.vectors.map(v=>{const zz=this.z(v);
      return Math.sqrt(zz.reduce((a,b,d)=>a+(b-z[d])*(b-z[d]),0)/zz.length);});
    ds.sort((a,b)=>a-b);return ds.slice(0,k).reduce((a,b)=>a+b,0)/Math.min(k,ds.length);}}
function fusedScore(vec,base){
  const [cur,per]=base.distance(vec),knn=base.knn(vec);
  if(base.n<3)return{dist:cur,per,cur,knn,loo:[]};
  if(!base._loo){const lc=[],lk=[];
    for(let i=0;i<base.n;i++){const sub=new Baseline(base.vectors.filter((_,j)=>j!==i));
      lc.push(sub.distance(base.vectors[i])[0]);lk.push(sub.knn(base.vectors[i]));}
    base._loo=[lc,lk];}
  const [lc,lk]=base._loo,medC=median(lc),medK=median(lk);
  return{dist:0.5*cur/medC+0.5*knn/medK,per,cur,knn,
    loo:lc.map((a,i)=>0.5*a/medC+0.5*lk[i]/medK)};}
function scoreBaseline(vec,base){
  const f=fusedScore(vec,base);
  let pct=null,med=null,p95=null,ratio=null;
  if(f.loo.length){pct=f.loo.filter(d=>d<=f.dist).length/f.loo.length*100;
    med=median(f.loo);const s=[...f.loo].sort((a,b)=>a-b);
    p95=s[Math.min(s.length-1,Math.floor(0.95*s.length))];ratio=f.dist/med;}
  const status=ratio===null?"uncalibrated":ratio<=1.3?"consistent_with_baseline":
    ratio<=1.75?"deviating":"anomalous"; // DCASE-measured ratio thresholds, mirrors features.py
  const z=base.z(vec),bandZ=z.slice(0,64);
  const top=[...bandZ.keys()].sort((a,b)=>Math.abs(bandZ[b])-Math.abs(bandZ[a])).slice(0,5);
  const hz2mel=v=>2595*Math.log10(1+v/700),mel2hz=m=>700*(Math.pow(10,m/2595)-1);
  const centres=Array.from({length:64},(_,i)=>Math.round(mel2hz(hz2mel(50)+(hz2mel(8000)-hz2mel(50))*(i+1)/65)));
  const r3=v=>v===null?null:Math.round(v*1000)/1000;
  return{distance:r3(f.dist),centre_distance:r3(f.cur),knn_distance:r3(f.knn),
    per_group_distance:f.per,baseline_clips:base.n,baseline_loo_median:r3(med),
    baseline_loo_p95:r3(p95),percentile_vs_baseline:pct===null?null:Math.round(pct*10)/10,
    distance_ratio_vs_typical:ratio===null?null:Math.round(ratio*100)/100,status,
    most_deviant_bands:top.map(i=>({band:i,centre_hz:centres[i],z:Math.round(bandZ[i]*100)/100}))};}

function baselineQuality(base){
  if(base.n<3)return{score:0,grade:"insufficient",baseline_clips:base.n,
    guidance:["Enroll at least 3 known-good clips; 10+ recommended, 40 best."]};
  const loo=fusedScore(base.vectors[0],base).loo,med=median(loo);
  const s=[...loo].sort((a,b)=>a-b),p95=s[Math.min(s.length-1,Math.floor(0.95*s.length))];
  const dispersion=p95/med,outlierFrac=loo.filter(d=>d/med>2).length/loo.length;
  const score=Math.round(Math.min(base.n,40)/40*40+
    Math.max(0,Math.min(1,(2.5-dispersion)/1.2))*40+(1-Math.min(outlierFrac*3,1))*20);
  const guidance=[];
  if(base.n<10)guidance.push(`Only ${base.n} baseline clips; enroll 10+ (40 best) in known-good state.`);
  if(dispersion>2)guidance.push(`Baseline clips vary widely (p95/median ${dispersion.toFixed(2)}); check mic placement, load state and background noise, then add consistent clips.`);
  if(outlierFrac>0)guidance.push("Some baseline clips look like outliers (LOO ratio >2); re-record or remove them.");
  if(!guidance.length)guidance.push("Baseline looks consistent. Re-enroll after maintenance or sensor moves.");
  return{score,grade:score>=70?"good":score>=45?"fair":"poor",baseline_clips:base.n,
    dispersion_p95_over_median:Math.round(dispersion*100)/100,
    outlier_clip_fraction:Math.round(outlierFrac*1000)/1000,guidance};}
function wrongMachineGuard(emb,baseEmbs){
  if(!emb||!baseEmbs||baseEmbs.length<3)return{available:false,possible_wrong_machine:null,
    note:"CLAP embedding/baseline unavailable; physics alone cannot verify machine identity."};
  const norm=v=>{const n=Math.sqrt(v.reduce((a,b)=>a+b*b,0))||1;return v.map(x=>x/n);};
  const B=baseEmbs.map(norm),e=norm(emb);
  const selfMax=B.map((b,i)=>Math.max(...B.filter((_,j)=>j!==i)
    .map(o=>b.reduce((a,v,k)=>a+v*o[k],0)))).sort((a,b)=>a-b);
  const threshold=selfMax[Math.floor(0.1*selfMax.length)]-0.05;
  const maxCos=Math.max(...B.map(b=>e.reduce((a,v,i)=>a+v*b[i],0)));
  return{available:true,max_cosine_to_baseline:Math.round(maxCos*1000)/1000,
    identity_threshold:Math.round(threshold*1000)/1000,
    possible_wrong_machine:maxCos<threshold,
    note:"Warning only (~52% wrong-machine catch, ~10% same-machine flag on DCASE baseline-10)."};}
function embeddingDistance(emb,baseEmbs){
  if(!emb||!baseEmbs.length)return null;
  const norm=v=>{const n=Math.sqrt(v.reduce((a,b)=>a+b*b,0))||1;return v.map(x=>x/n);};
  const e=norm(emb),B=baseEmbs.map(norm);
  const sims=B.map(b=>e.reduce((a,v,i)=>a+v*b[i],0));
  const knn3=[...sims].map(s=>1-s).sort((a,b)=>a-b).slice(0,3).reduce((a,b)=>a+b,0)/Math.min(3,sims.length);
  let loo=[];
  if(B.length>=3)loo=B.map((b,i)=>{const ds=B.filter((_,j)=>j!==i)
    .map(o=>1-b.reduce((a,v,k)=>a+v*o[k],0)).sort((x,y)=>x-y);
    return ds.slice(0,3).reduce((a,x)=>a+x,0)/Math.min(3,ds.length);});
  const r4=v=>Math.round(v*10000)/10000;
  return{cosine_distance_to_nearest_baseline:r4(1-Math.max(...sims)),knn3_distance:r4(knn3),
    baseline_embeddings:B.length,
    baseline_loo_median:loo.length?r4(median(loo)):null,
    baseline_loo_p95:loo.length?r4([...loo].sort((a,b)=>a-b)[Math.min(loo.length-1,Math.floor(0.95*loo.length))]):null};}
/* agent */
const CRIT={critical:3,high:2,medium:1,low:0.5};
function triage(asset,scan,history,siblings,outcomes){
  const steps=[],status=scan.status,dist=scan.distance,ratio=scan.distance_ratio_vs_typical;
  const nb=scan.baseline_clips||0;
  steps.push({check:"baseline quality",
    finding:nb<3?`Only ${nb} baseline clip(s) enrolled — calibration is weak.`:
      nb<8?`${nb} baseline clips — usable, more would tighten calibration.`:
      `${nb} baseline clips — calibration is solid.`,
    action:nb<3?"Enroll at least 3 known-good recordings before trusting verdicts.":
      nb<8?"Add baseline clips across normal loads when convenient.":null});
  const prior=history.filter(h=>h.distance!==null&&h.distance!==undefined).map(h=>h.distance);
  let velocity=null;
  if(dist!==null&&dist!==undefined&&prior.length>=2){velocity=dist-prior[prior.length-1];
    steps.push({check:"trend velocity",
      finding:`Distance moved ${velocity>=0?"+":""}${velocity.toFixed(2)} since last scan (${prior[prior.length-1].toFixed(2)} → ${dist.toFixed(2)}) over ${prior.length} prior scans.`,
      action:velocity>0.3?"A rising trend matters more than one high reading.":null});}
  else if(dist!==null&&dist!==undefined)steps.push({check:"trend velocity",
    finding:"First scored scan for this asset — no trend yet.",
    action:"Re-scan on the next route to start the trend."});
  const emb=scan.embedding||{};
  if(emb.cosine_distance_to_nearest_baseline!==undefined&&emb.baseline_loo_p95){
    const cr=emb.cosine_distance_to_nearest_baseline/emb.baseline_loo_p95;
    const agree=(cr>1)===(status==="deviating"||status==="anomalous");
    steps.push({check:"engine agreement",
      finding:`CLAP embedding distance is ${cr.toFixed(2)}× its baseline p95; physics verdict is ${status}. Engines ${agree?"agree":"DISAGREE"}.`,
      action:agree?null:"Disagreement lowers confidence — re-record from the enrolled position before acting."});}
  const sick=siblings.filter(s=>s.status==="deviating"||s.status==="anomalous");
  if(sick.length)steps.push({check:"common cause",
    finding:`${sick.length} other asset(s) also deviating: ${sick.slice(0,4).map(s=>s.name).join(", ")}.`,
    action:"Check shared causes first: power quality, ambient noise change, process change, recording position drift."});
  if(outcomes.length){const conf=outcomes.filter(o=>o==="confirmed_fault").length,
      fa=outcomes.filter(o=>o==="false_alarm").length;
    steps.push({check:"outcome history",
      finding:`Technicians confirmed ${conf} fault(s), ${fa} false alarm(s) on this asset.`,
      action:fa>=2?"Repeated false alarms suggest re-enrolling the baseline.":null});}
  const crit=CRIT[String(asset.criticality||"medium").toLowerCase()]||1;
  let urgencyScore=ratio?ratio*crit:0;
  if(velocity&&velocity>0)urgencyScore*=1+Math.min(velocity,1);
  let urgency,rescan,action;
  if(status==="anomalous"||urgencyScore>=4){urgency="urgent";rescan="Inspect now; re-scan after intervention";
    action="Raise a work order today. Inspect coupling, bearings, lubrication, mounting and load; record findings as the outcome.";}
  else if(status==="deviating"||urgencyScore>=2){urgency="plan";rescan="Re-scan within 7 days";
    action="Schedule inspection at the next planned stop. Re-scan sooner if operators report new noise, heat or vibration.";}
  else if(status==="consistent_with_baseline"){urgency="routine";rescan="Next scheduled route";
    action="No action. Keep the route cadence; the trend is the early warning.";}
  else{urgency="unknown";rescan="Enroll baseline first";
    action="No verdict is possible yet. Enroll known-good baseline recordings.";}
  let workOrder=null;
  if(urgency==="urgent"||urgency==="plan"){
    const bands=(scan.most_deviant_bands||[]).slice(0,3).map(b=>`~${b.centre_hz} Hz`).join(", ");
    workOrder=`${asset.name} (${asset.kind||"machine"}, ${asset.site||"site n/a"}): acoustic deviation ${dist} (${ratio}× typical normal), status ${status}. Most deviant bands: ${bands||"n/a"}. ${action} Record outcome in Resona after inspection.`;}
  return{urgency,urgency_score:Math.round(urgencyScore*100)/100,recommended_action:action,
    rescan,work_order:workOrder,steps};}
function routePlan(assets){
  const now=Date.now()/1000,stops=assets.map(a=>{
    const reasons=[];let score=0;
    const crit=CRIT[String(a.criticality||"medium").toLowerCase()]||1;
    if(a.baseline_clips<3){score+=2*crit;reasons.push(`baseline incomplete (${a.baseline_clips}/3 clips) — enroll known-good recordings`);}
    if(a.last_status==="anomalous"){score+=5*crit;reasons.push("last scan anomalous vs baseline");}
    else if(a.last_status==="deviating"){score+=3*crit;reasons.push("last scan deviating from baseline");}
    if(a.last_ts){const days=(now-a.last_ts)/86400;
      if(days>14){score+=Math.min(days/14,2);reasons.push(`not scanned for ${days.toFixed(0)} days`);}}
    else{score+=1.5;reasons.push("never scanned");}
    if(!reasons.length){reasons.push("routine route scan");score+=0.2*crit;}
    return{asset_id:a.id,name:a.name,site:a.site,priority:Math.round(score*100)/100,reasons};});
  stops.sort((a,b)=>b.priority-a.priority);
  return{generated_at:now,stops,note:"Ranked by measured deviation, baseline completeness, scan recency and criticality."};}
/* store + API shim */
const KEY="resona-v1";
function loadDB(){try{return JSON.parse(localStorage.getItem(KEY))||{assets:[],baselines:[],scans:[],outcomes:[],seq:1};}
  catch(e){return{assets:[],baselines:[],scans:[],outcomes:[],seq:1};}}
function saveDB(db){localStorage.setItem(KEY,JSON.stringify(db));}
const VALIDATION={available:true,
  dataset:"DCASE 2020 Task 2 dev (MIMII fan/pump), Zenodo 3678171, CC BY-NC-SA 4.0, evaluation only",
  protocol:"Unsupervised: baseline from train normal clips of same machine id; AUC on test normal vs anomaly",
  engine:"Resona fused verdict: 50% log-mel/physics centre+kNN distance + 50% CLAP embedding kNN distance (k=3), each normalised by baseline leave-one-out median. No training on this data.",
  results:[
    {machine:"fan",machine_id:"00",auc:0.5911,physics_auc:0.5878,clap_auc:0.5578,baseline_clips:40,test_normal:30,test_anomaly:30,median_distance_normal:0.979,median_distance_anomaly:1.267},
    {machine:"fan",machine_id:"02",auc:0.5689,physics_auc:0.64,clap_auc:0.5,baseline_clips:40,test_normal:30,test_anomaly:30,median_distance_normal:0.955,median_distance_anomaly:1.009},
    {machine:"pump",machine_id:"00",auc:0.9233,physics_auc:0.9122,clap_auc:0.8333,baseline_clips:40,test_normal:30,test_anomaly:30,median_distance_normal:1.174,median_distance_anomaly:2.434},
    {machine:"pump",machine_id:"02",auc:0.8344,physics_auc:0.52,clap_auc:0.9111,baseline_clips:40,test_normal:30,test_anomaly:30,median_distance_normal:0.951,median_distance_anomaly:1.555}],
  mean_auc:0.7294};
function fleet(db){return db.assets.map(a=>{
  const scans=db.scans.filter(s=>s.asset_id===a.id);
  const last=scans[scans.length-1];
  return{...a,baseline_clips:db.baselines.filter(b=>b.asset_id===a.id).length,
    scans:scans.length,last_status:last?last.status:null,
    last_distance:last?last.distance:null,last_ts:last?last.ts:null,
    trend:scans.slice(-20).map(s=>s.distance)};});}
function decodePCM(data){
  if(data.sample_rate!==16000)throw new Error("expected 16 kHz mono PCM");
  const bin=atob(data.pcm_b64||"");const bytes=new Uint8Array(bin.length);
  for(let i=0;i<bin.length;i++)bytes[i]=bin.charCodeAt(i);
  const i16=new Int16Array(bytes.buffer);
  const x=Float64Array.from(i16,v=>v/32768);
  if(x.length<32000)throw new Error("recording too short — need at least 2 seconds of steady machine sound");
  const slice=x.slice(0,16000*15);
  const rms=Math.sqrt(slice.reduce((a,b)=>a+b*b,0)/slice.length);
  if(rms<1e-4)throw new Error("signal is silent — move closer to the machine");
  let h=0;for(let i=0;i<bytes.length;i+=97)h=(h*31+bytes[i])>>>0;
  return{x:slice,fingerprint:h.toString(16).padStart(8,"0")};}
async function api(path,opts){
  const db=loadDB();
  const body=opts&&opts.body?JSON.parse(opts.body):{};
  const ok=obj=>({ok:true,status:200,json:async()=>obj,text:async()=>JSON.stringify(obj)});
  const err=(msg,code)=>({ok:false,status:code||400,json:async()=>({error:msg}),text:async()=>msg});
  try{
    if(path==="/api/health")return ok({ok:true,service:"resona-standalone",ts:Date.now()/1000});
    if(path==="/api/fleet")return ok({assets:fleet(db)});
    if(path==="/api/validation")return ok(VALIDATION);
    if(path==="/api/agent/route")return ok(routePlan(fleet(db)));
    if(path==="/api/history"){
      const scans=[...db.scans].reverse().slice(0,60).map(s=>({...s,
        asset_name:(db.assets.find(a=>a.id===s.asset_id)||{}).name||"?"}));
      return ok({scans});}
    if(path==="/api/export.csv"){
      const rows=[["ts_iso","asset","source","status","distance","fingerprint"],
        ...db.scans.map(s=>[new Date(s.ts*1000).toISOString(),
          (db.assets.find(a=>a.id===s.asset_id)||{}).name||"",s.source,s.status,s.distance??"",s.fingerprint])];
      const csv=rows.map(r=>r.join(",")).join("\n");
      const blob=new Blob([csv],{type:"text/csv"});
      const a=document.createElement("a");a.href=URL.createObjectURL(blob);
      a.download="resona-scans.csv";a.click();
      return ok({});}
    if(path==="/api/assets"){
      const name=String(body.name||"").trim().slice(0,80);
      if(!name)return err("asset name required");
      const asset={id:db.seq++,name,kind:String(body.kind||"").slice(0,60),
        site:String(body.site||"").slice(0,60),criticality:String(body.criticality||"medium").toLowerCase(),
        created:Date.now()/1000};
      db.assets.push(asset);saveDB(db);
      return ok({id:asset.id,assets:fleet(db)});}
    if(path==="/api/outcome"){
      if(!["confirmed_fault","false_alarm","benign_change"].includes(body.outcome))
        return err("outcome must be confirmed_fault, false_alarm or benign_change");
      if(!db.assets.find(a=>a.id===body.asset_id))return err("unknown asset");
      db.outcomes.push({asset_id:body.asset_id,scan_id:body.scan_id,ts:Date.now()/1000,outcome:body.outcome});
      saveDB(db);
      const outs=db.outcomes.filter(o=>o.asset_id===body.asset_id).map(o=>o.outcome);
      const counts={};outs.forEach(o=>counts[o]=(counts[o]||0)+1);
      return ok({recorded:body.outcome,asset_outcomes:counts,
        note:"Outcome stored. Future triage on this asset will cite it."});}
    if(path==="/api/baseline"||path==="/api/scan"){
      const asset=db.assets.find(a=>a.id===body.asset_id);
      if(!asset)return err("create/select a real asset first");
      const{x,fingerprint}=decodePCM(body);
      const{vec,physics:phys}=featureVector(x);
      const emb=Array.isArray(body.embedding)&&body.embedding.length>=64?body.embedding:null;
      const baseClips=db.baselines.filter(b=>b.asset_id===asset.id);
      if(path==="/api/baseline"){
        db.baselines.push({asset_id:asset.id,ts:Date.now()/1000,source:body.source||"upload",
          fingerprint,vector:vec,embedding:emb});
        saveDB(db);
        const base=new Baseline(db.baselines.filter(b=>b.asset_id===asset.id).map(b=>b.vector));
        const loo=base.n>=3?fusedScore(base.vectors[0],base).loo:[];
        return ok({enrolled:true,asset:asset.name,baseline_clips:base.n,fingerprint,physics:phys,
          calibration:{loo_median:loo.length?Math.round(median(loo)*1000)/1000:null,
            loo_p95:loo.length?Math.round([...loo].sort((a,b)=>a-b)[Math.min(loo.length-1,Math.floor(0.95*loo.length))]*1000)/1000:null,
            note:loo.length>=2?"Baseline calibrated.":"Enroll at least 3 baseline clips to calibrate normal variation."}});}
      const baseEmbs=baseClips.filter(b=>b.embedding).map(b=>b.embedding);
      const result={asset:asset.name,fingerprint,physics:phys,
        clap_descriptors:body.clap_descriptors||null,
        embedding:embeddingDistance(emb,baseEmbs),baseline_clips:baseClips.length};
      let dist=null;
      if(!baseClips.length){result.status="no_baseline";
        result.message="No baseline enrolled for this asset, so abnormality cannot be judged. Enroll recordings of this machine in known-good state first.";}
      else{const base=new Baseline(baseClips.map(b=>b.vector));
        Object.assign(result,scoreBaseline(vec,base));result.baseline_quality=baselineQuality(base);result.wrong_machine_guard=wrongMachineGuard(emb,baseEmbs);dist=result.distance;
        const embd=result.embedding||{};
        if(embd.knn3_distance!==undefined&&embd.baseline_loo_median){
          const physDist=result.distance;
          const clapNorm=embd.knn3_distance/embd.baseline_loo_median;
          const fused=0.5*physDist+0.5*clapNorm;
          result.physics_distance=physDist;
          result.clap_normalised_distance=Math.round(clapNorm*1000)/1000;
          result.distance=Math.round(fused*1000)/1000;
          const med=result.baseline_loo_median||1;
          result.distance_ratio_vs_typical=Math.round(fused/Math.max(med,0.85)*100)/100;
          const p95=result.baseline_loo_p95||1.4;
          result.status=result.distance_ratio_vs_typical<=1.3?"consistent_with_baseline":
            result.distance_ratio_vs_typical<=1.75?"deviating":"anomalous";
          result.verdict_method="fused physics + CLAP (50/50)";
          dist=result.distance;}
        else result.verdict_method="physics only (CLAP embedding unavailable or uncalibrated)";}
      const hist=db.scans.filter(s=>s.asset_id===asset.id);
      const sibs=db.assets.filter(a=>a.id!==asset.id).map(a=>{
        const ls=db.scans.filter(s=>s.asset_id===a.id);const last=ls[ls.length-1];
        return{name:a.name,status:last?last.status:null,distance:last?last.distance:null};});
      const outs=db.outcomes.filter(o=>o.asset_id===asset.id).map(o=>o.outcome);
      result.agent=triage(asset,result,hist,sibs,outs);
      const scan={id:db.seq++,asset_id:asset.id,ts:Date.now()/1000,source:body.source||"upload",
        fingerprint,status:result.status,distance:dist};
      db.scans.push(scan);saveDB(db);
      result.scan_id=scan.id;
      return ok(result);}
    return err("not found",404);
  }catch(e){return err(e.message||String(e),400);}}
const realFetch=window.fetch.bind(window);
window.fetch=(url,opts)=>{
  const u=String(url);
  if(u.startsWith("/api/"))return api(u,opts);
  return realFetch(url,opts);};
window.__resonaEngine={featureVector,Baseline,scoreBaseline,VALIDATION};
})();
