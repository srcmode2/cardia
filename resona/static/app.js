const $ = (s) => document.querySelector(s);
const DESCRIPTORS = [
  "steady industrial machine hum","grinding metal","rattling loose parts",
  "hissing air leak","squealing belt","crackling cavitation noise",
  "electrical buzzing","rhythmic knocking","smooth fan noise","pump running normally",
];
let current = null;           // {pcm16, pcm48, source}
let mode = "baseline";        // or "scan"
let clap = null;              // {processor, audioModel, tokenizer, textModel, textEmbeds}

function setStatus(msg, err=false){ const el=$("#status"); el.textContent=msg; el.className="status"+(err?" err":""); }
function progress(pct, text){
  const box=$("#progress");
  if(pct===null){ box.hidden=true; return; }
  box.hidden=false; $("#progressBar").style.width=pct+"%"; $("#progressText").textContent=text||"";
}
const esc = (s)=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* ---------- mode ---------- */
function setMode(m){
  mode=m;
  $("#modeBaseline").classList.toggle("active", m==="baseline");
  $("#modeScan").classList.toggle("active", m==="scan");
  $("#modeHint").textContent = m==="baseline"
    ? "Baseline mode: record this machine in known-good state. Enroll at least 3 clips, ideally 5–10 across normal loads, to calibrate normal variation."
    : "Scan mode: record the machine as it is now. Resona measures deviation from its enrolled baseline — no baseline, no verdict.";
  $("#analyzeBtn").textContent = m==="baseline" ? "Enroll this recording" : "Scan against baseline";
}
$("#modeBaseline").onclick=()=>setMode("baseline");
$("#modeScan").onclick=()=>setMode("scan");

/* ---------- audio helpers ---------- */
async function decodeTo(buffer){
  const ctx = new (window.AudioContext||window.webkitAudioContext)();
  const audio = await ctx.decodeAudioData(buffer);
  const mk = async (rate)=>{
    const off = new OfflineAudioContext(1, Math.ceil(audio.duration*rate), rate);
    const src = off.createBufferSource(); src.buffer=audio; src.connect(off.destination); src.start();
    return (await off.startRendering()).getChannelData(0);
  };
  return { pcm16: await mk(16000), pcm48: await mk(48000) };
}
function pcmToB64(f32){
  const i16=new Int16Array(f32.length);
  for(let i=0;i<f32.length;i++) i16[i]=Math.max(-32768,Math.min(32767,Math.round(f32[i]*32767)));
  const bytes=new Uint8Array(i16.buffer); let s="";
  for(let i=0;i<bytes.length;i+=8192) s+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(s);
}

/* ---------- drawing ---------- */
function drawWave(canvas, data, color="#ffb03a"){
  const c=canvas.getContext("2d"), W=canvas.width, H=canvas.height;
  c.fillStyle="#101c26"; c.fillRect(0,0,W,H);
  c.strokeStyle="#26384a"; c.beginPath(); c.moveTo(0,H/2); c.lineTo(W,H/2); c.stroke();
  c.fillStyle=color;
  const step=Math.max(1,Math.floor(data.length/W));
  for(let px=0;px<W;px++){
    let mn=1,mx=-1;
    for(let i=px*step;i<Math.min(data.length,(px+1)*step);i++){ mn=Math.min(mn,data[i]); mx=Math.max(mx,data[i]); }
    c.fillRect(px,(1-mx)*H/2,1,Math.max(1,(mx-mn)*H/2));
  }
}
function fft(re, im){
  const n=re.length;
  for(let i=1,j=0;i<n;i++){ let bit=n>>1; for(;j&bit;bit>>=1) j^=bit; j^=bit;
    if(i<j){ [re[i],re[j]]=[re[j],re[i]]; [im[i],im[j]]=[im[j],im[i]]; } }
  for(let len=2;len<=n;len<<=1){
    const ang=-2*Math.PI/len;
    for(let i=0;i<n;i+=len) for(let k=0;k<len/2;k++){
      const wr=Math.cos(ang*k), wi=Math.sin(ang*k);
      const ur=re[i+k], ui=im[i+k];
      const vr=re[i+k+len/2]*wr-im[i+k+len/2]*wi, vi=re[i+k+len/2]*wi+im[i+k+len/2]*wr;
      re[i+k]=ur+vr; im[i+k]=ui+vi; re[i+k+len/2]=ur-vr; im[i+k+len/2]=ui-vi;
    }
  }
}
function drawSpectro(canvas, data, sr=16000){
  const c=canvas.getContext("2d"), W=canvas.width, H=canvas.height;
  c.fillStyle="#101c26"; c.fillRect(0,0,W,H);
  const N=1024, hop=512, frames=Math.max(1,Math.floor((data.length-N)/hop));
  const colW=W/frames;
  for(let fr=0;fr<frames;fr++){
    const re=new Float64Array(N), im=new Float64Array(N);
    for(let i=0;i<N;i++){ const w=0.5-0.5*Math.cos(2*Math.PI*i/(N-1)); re[i]=(data[fr*hop+i]||0)*w; }
    fft(re,im);
    for(let y=0;y<H;y+=3){
      const fLo=40*Math.pow(sr/2/40,(H-y)/H), fHi=40*Math.pow(sr/2/40,(H-y+3)/H);
      const bLo=Math.max(1,Math.floor(fLo/sr*N)), bHi=Math.min(N/2,Math.ceil(fHi/sr*N));
      let m=0; for(let b=bLo;b<=bHi;b++) m=Math.max(m,Math.hypot(re[b],im[b]));
      const db=20*Math.log10(m/(N/4)+1e-9);
      const t=Math.max(0,Math.min(1,(db+70)/55));
      c.fillStyle=`rgb(${Math.round(16+t*239)},${Math.round(28+t*t*140)},${Math.round(38+(1-t)*40)})`;
      c.fillRect(fr*colW,y,Math.ceil(colW),3);
    }
  }
  c.fillStyle="#93a3ae"; c.font="11px ui-monospace,monospace";
  c.fillText("8k",6,14); c.fillText("1k",6,H*0.48); c.fillText("100Hz",6,H-8);
}
function setCurrent(pcm16, pcm48, source, label){
  current={pcm16,pcm48,source};
  drawWave($("#wave"), pcm16);
  drawSpectro($("#spectro"), pcm16);
  $("#waveMeta").textContent=`${label} · ${(pcm16.length/16000).toFixed(1)}s`;
  $("#analyzeBtn").disabled=false;
  setStatus("Recording ready.");
}

/* ---------- capture ---------- */
$("#fileInput").onchange=async(e)=>{
  const f=e.target.files[0]; if(!f) return;
  try{ setStatus("Decoding "+f.name+"…");
    const {pcm16,pcm48}=await decodeTo(await f.arrayBuffer());
    setCurrent(pcm16.slice(0,16000*15), pcm48.slice(0,48000*15), "upload", f.name);
  }catch(err){ setStatus("Could not decode that file. WAV/MP3/M4A work best.",true); }
};
let recorder=null;
$("#recordBtn").onclick=async()=>{
  if(recorder){ recorder.stop(); return; }
  try{
    const stream=await navigator.mediaDevices.getUserMedia({audio:true});
    const chunks=[]; recorder=new MediaRecorder(stream);
    recorder.ondataavailable=e=>chunks.push(e.data);
    recorder.onstop=async()=>{
      stream.getTracks().forEach(t=>t.stop()); recorder=null;
      $("#recordBtn").textContent="● Record 10 s";
      try{ const {pcm16,pcm48}=await decodeTo(await new Blob(chunks).arrayBuffer());
        setCurrent(pcm16.slice(0,16000*15), pcm48.slice(0,48000*15), "microphone", "microphone");
      }catch(e){ setStatus("Recording decode failed.",true); }
    };
    recorder.start(); $("#recordBtn").textContent="■ Stop recording";
    setStatus("Recording… hold steady near the machine.");
    setTimeout(()=>{ if(recorder) recorder.stop(); },10000);
  }catch(e){ setStatus("Microphone unavailable or permission denied. Upload a recording instead.",true); }
};

/* ---------- CLAP (browser) ---------- */
async function loadClap(){
  if(clap) return clap;
  progress(4,"Loading CLAP from Hugging Face (first time only)…");
  const T = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.1");
  const opts={ progress_callback:(p)=>{ if(p.status==="progress"&&p.total)
    progress(Math.min(90,4+p.loaded/p.total*86),
      `Downloading model… ${(p.loaded/1048576).toFixed(0)} / ${(p.total/1048576).toFixed(0)} MB`); } };
  const processor = await T.AutoProcessor.from_pretrained("Xenova/clap-htsat-unfused", opts);
  const audioModel = await T.ClapAudioModelWithProjection.from_pretrained("Xenova/clap-htsat-unfused", opts);
  const tokenizer = await T.AutoTokenizer.from_pretrained("Xenova/clap-htsat-unfused", opts);
  const textModel = await T.ClapTextModelWithProjection.from_pretrained("Xenova/clap-htsat-unfused", opts);
  const textInputs = tokenizer(DESCRIPTORS, {padding:true, truncation:true});
  const { text_embeds } = await textModel(textInputs);
  clap={processor, audioModel, textEmbeds:text_embeds};
  progress(null);
  return clap;
}
async function runClap(pcm48){
  const {processor, audioModel, textEmbeds} = await loadClap();
  progress(94,"CLAP embedding…");
  const inputs = await processor(pcm48.slice(0,48000*10));
  const { audio_embeds } = await audioModel(inputs);
  progress(null);
  const emb=Array.from(audio_embeds.data);
  // descriptor similarities (raw cosine, shown as hints only)
  const dim=audio_embeds.dims[1];
  const norm=(v)=>Math.sqrt(v.reduce((a,b)=>a+b*b,0))||1;
  const en=norm(emb);
  const descriptors=DESCRIPTORS.map((label,i)=>{
    const tv=Array.from(textEmbeds.data.slice(i*dim,(i+1)*dim));
    const cos=emb.reduce((a,b,j)=>a+b*tv[j],0)/(en*norm(tv));
    return {label, cosine:Math.round(cos*1000)/1000};
  }).sort((a,b)=>b.cosine-a.cosine).slice(0,4);
  return {embedding:emb, descriptors};
}

/* ---------- analyze ---------- */
$("#analyzeBtn").onclick=async()=>{
  if(!current) return;
  const assetId=Number($("#assetSelect").value);
  if(!assetId){ setStatus("Add and select a real asset first (fleet board below).",true); return; }
  const btn=$("#analyzeBtn"); btn.disabled=true;
  try{
    let embedding=null, descriptors=null;
    if($("#useModel").checked){
      try{ ({embedding,descriptors}=await runClap(current.pcm48)); }
      catch(e){ progress(null); setStatus("CLAP could not load here — continuing with physics engine only. ("+e.message+")"); }
    }
    setStatus(mode==="baseline" ? "Enrolling baseline clip…" : "Measuring deviation from baseline…");
    const r=await fetch(mode==="baseline" ? "/api/baseline" : "/api/scan",
      {method:"POST",headers:{"Content-Type":"application/json"},
       body:JSON.stringify({asset_id:assetId, source:current.source, sample_rate:16000,
         pcm_b64:pcmToB64(current.pcm16), embedding, clap_descriptors:descriptors})});
    const d=await r.json();
    if(!r.ok) throw new Error(d.error||"request failed");
    renderFeatures(d.physics);
    if(mode==="baseline") renderBaseline(d); else renderScan(d);
    refreshFleet();
  }catch(e){ setStatus(e.message,true); }
  btn.disabled=false;
};
function renderFeatures(f){
  if(!f) return;
  const items=[["KURTOSIS",f.kurtosis],["HF KURTOSIS",f.hf_kurtosis],["CREST",f.crest_factor],
    ["FLATNESS",f.spectral_flatness],["CENTROID",f.spectral_centroid_hz+" Hz"],["TONAL PEAK",f.tonal_peak_hz+" Hz"]];
  $("#features").innerHTML=`<div class="feat-grid">${items.map(([k,v])=>
    `<div class="feat"><span>${k}</span><strong>${v}</strong></div>`).join("")}</div>
    <div class="bands">${f.band_energy.map((v,i)=>`<div class="band-row"><span>${f.band_labels[i]} Hz</span>
      <div class="band-track"><div class="band-fill" style="width:${Math.round(v*100)}%"></div></div>
      <span>${Math.round(v*100)}%</span></div>`).join("")}</div>`;
}
const STATUS_LABEL={
  consistent_with_baseline:["CONSISTENT WITH BASELINE","healthy"],
  deviating:["DEVIATING FROM BASELINE","watch"],
  anomalous:["ANOMALOUS vs BASELINE","urgent"],
  no_baseline:["NO BASELINE — CANNOT JUDGE","unscanned"],
  uncalibrated:["UNCALIBRATED BASELINE","watch"],
};
function renderBaseline(d){
  $("#verdictEmpty").hidden=true; const b=$("#verdictBody"); b.hidden=false;
  b.innerHTML=`
    <div class="tag healthy">BASELINE CLIP ENROLLED</div>
    <h4>${esc(d.asset)} — ${d.baseline_clips} baseline clip${d.baseline_clips===1?"":"s"}</h4>
    <p class="hint">Fingerprint ${esc(d.fingerprint)} · ${esc(d.calibration.note)}</p>
    ${d.calibration.loo_median!==null?`<div class="feat-grid">
      <div class="feat"><span>TYPICAL NORMAL DISTANCE</span><strong>${d.calibration.loo_median}</strong></div>
      <div class="feat"><span>NORMAL p95</span><strong>${d.calibration.loo_p95}</strong></div>
      <div class="feat"><span>BASELINE CLIPS</span><strong>${d.baseline_clips}</strong></div></div>`:""}
    <p class="hint">${d.baseline_clips<3?"Enroll at least "+(3-d.baseline_clips)+" more known-good recording(s), then switch to Scan."
      :"Baseline calibrated. Switch to Scan machine and record it as it runs now."}</p>`;
  setStatus(`Baseline clip ${d.baseline_clips} enrolled for ${d.asset}.`);
}
function renderScan(d){
  $("#verdictEmpty").hidden=true; const b=$("#verdictBody"); b.hidden=false;
  const [label,cls]=STATUS_LABEL[d.status]||[d.status,"watch"];
  let html=`<div class="tag ${cls}">${label}</div><h4>${esc(d.asset)}</h4>`;
  if(d.status==="no_baseline"){
    html+=`<p>${esc(d.message)}</p>`;
  } else {
    html+=`<div class="feat-grid">
      <div class="feat"><span>DISTANCE</span><strong>${d.distance}</strong></div>
      <div class="feat"><span>× TYPICAL NORMAL</span><strong>${d.distance_ratio_vs_typical??"—"}</strong></div>
      <div class="feat"><span>PERCENTILE vs BASELINE</span><strong>${d.percentile_vs_baseline??"—"}</strong></div></div>
    <h5>WHERE IT MOVED (group distance)</h5>
    ${Object.entries(d.per_group_distance).map(([k,v])=>`<div class="rank-row">
      <span>${k.replaceAll("_"," ")}</span><span class="p">${v}</span>
      <div class="track"><div class="fill" style="width:${Math.min(100,v*28)}%"></div></div></div>`).join("")}
    <h5>MOST DEVIANT FREQUENCY BANDS</h5>
    <ul class="evidence">${d.most_deviant_bands.map(x=>
      `<li>~${x.centre_hz} Hz band — z ${x.z>0?"+":""}${x.z} vs baseline</li>`).join("")}</ul>
    <p class="hint">Baseline: ${d.baseline_clips} clips · typical normal distance ${d.baseline_loo_median} · normal p95 ${d.baseline_loo_p95} · fingerprint ${esc(d.fingerprint)}</p>`;
  }
  if(d.embedding){
    html+=`<h5>CLAP EMBEDDING</h5><p class="hint">Cosine distance to nearest baseline embedding:
      <strong>${d.embedding.cosine_distance_to_nearest_baseline}</strong>
      ${d.embedding.baseline_loo_p95!==null?`(baseline normal p95 ${d.embedding.baseline_loo_p95})`:"(enroll 3+ clips with CLAP on to calibrate)"}</p>`;
  }
  if(d.clap_descriptors?.length){
    html+=`<h5>CLAP ACOUSTIC DESCRIPTORS (hints, not diagnosis)</h5>
      <ul class="evidence">${d.clap_descriptors.map(x=>
        `<li>${esc(x.label)} — cosine ${x.cosine}</li>`).join("")}</ul>`;
  }
  if(d.verdict_method) html+=`<p class="hint">Verdict method: ${esc(d.verdict_method)}${d.physics_distance!==undefined?` · physics ${d.physics_distance} · CLAP normalised ${d.clap_normalised_distance}`:""}</p>`;
  if(d.agent){
    const a=d.agent;
    html+=`<div class="workorder"><div class="wo-head"><span>AGENT TRIAGE — ${esc(a.urgency.toUpperCase())}</span>
      <span>score ${a.urgency_score}</span></div>
      <p>${esc(a.recommended_action)}</p><p class="wo-window">→ ${esc(a.rescan)}</p>
      <h5>AGENT INVESTIGATION</h5>
      <ul class="evidence">${a.steps.map(st=>`<li><strong>${esc(st.check)}:</strong> ${esc(st.finding)}${st.action?` <em>${esc(st.action)}</em>`:""}</li>`).join("")}</ul>
      ${a.work_order?`<h5>WORK ORDER DRAFT</h5><p>${esc(a.work_order)}</p>
      <button class="mini" id="copyWo" type="button">Copy work order</button>`:""}
      <h5>RECORD INSPECTION OUTCOME</h5>
      <div class="btnrow">
        <button class="mini outcome" data-o="confirmed_fault" type="button">Confirmed fault</button>
        <button class="mini outcome" data-o="false_alarm" type="button">False alarm</button>
        <button class="mini outcome" data-o="benign_change" type="button">Benign change</button>
      </div><p class="hint" id="outcomeMsg"></p></div>`;
  }
  html+=`<p class="hint">Deviation is not diagnosis. If this scan is anomalous, inspect the machine and record what you find — that outcome label is what makes the next verdict smarter.</p>`;
  b.innerHTML=html;
  const cw=$("#copyWo");
  if(cw) cw.onclick=async()=>{ await navigator.clipboard.writeText(d.agent.work_order);
    cw.textContent="Copied"; setTimeout(()=>cw.textContent="Copy work order",1500); };
  document.querySelectorAll(".outcome").forEach(btn=>btn.onclick=async()=>{
    const r=await fetch("/api/outcome",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({asset_id:Number($("#assetSelect").value),scan_id:d.scan_id,outcome:btn.dataset.o})});
    const od=await r.json();
    $("#outcomeMsg").textContent=r.ok?`Recorded: ${od.recorded}. ${od.note}`:(od.error||"failed");
  });
  setStatus(`Scan saved${d.scan_id?" (#"+d.scan_id+")":""} — ${label.toLowerCase()}.`);
}

/* ---------- fleet ---------- */
function sparkline(canvas, data){
  const c=canvas.getContext("2d"), W=canvas.width=canvas.clientWidth*2||480, H=canvas.height=72;
  c.clearRect(0,0,W,H);
  const pts=data.filter(v=>v!==null);
  if(pts.length<2){ c.fillStyle="#5d6b76"; c.font="22px ui-monospace,monospace";
    c.fillText(pts.length?"one scan — trend needs a route":"no scans yet",8,42); return; }
  const max=Math.max(...pts)*1.15||1;
  c.strokeStyle="#e8500f"; c.lineWidth=4; c.beginPath();
  pts.forEach((v,i)=>{ const x=8+i*(W-16)/(pts.length-1), y=H-8-(v/max)*(H-16);
    i?c.lineTo(x,y):c.moveTo(x,y); });
  c.stroke();
}
async function refreshFleet(){
  try{
    const d=await (await fetch("/api/fleet")).json();
    const sel=$("#assetSelect"); const keep=sel.value;
    sel.innerHTML=d.assets.length
      ? d.assets.map(a=>`<option value="${a.id}">${esc(a.name)} (${a.baseline_clips} baseline)</option>`).join("")
      : `<option value="">— add an asset below first —</option>`;
    if(keep) sel.value=keep;
    $("#fleetGrid").innerHTML=d.assets.length?d.assets.map(a=>{
      const [label,cls]=STATUS_LABEL[a.last_status]||["NOT SCANNED","unscanned"];
      return `<div class="asset-card"><h4>${esc(a.name)}</h4>
      <div class="meta">${esc(a.kind||"machine")} · ${esc(a.site||"—")}</div>
      <div class="asset-health"><strong>${a.last_distance??"—"}</strong>
      <span class="tag ${cls}">${label}</span></div>
      <div class="meta">${a.baseline_clips} baseline clips · ${a.scans} scans</div>
      <canvas class="spark" data-trend='${JSON.stringify(a.trend)}'></canvas></div>`;}).join("")
      : `<p class="empty">No assets yet. Add your first real machine below, then enroll its baseline.</p>`;
    document.querySelectorAll(".spark").forEach(cv=>sparkline(cv,JSON.parse(cv.dataset.trend)));
    const h=await (await fetch("/api/history")).json();
    $("#history").innerHTML=h.scans.length?`<table><tr><th>TIME</th><th>ASSET</th><th>SOURCE</th><th>STATUS</th><th>DISTANCE</th></tr>
      ${h.scans.slice(0,12).map(i=>`<tr><td>${new Date(i.ts*1000).toLocaleString()}</td><td>${esc(i.asset_name)}</td>
      <td>${esc(i.source)}</td><td>${esc((STATUS_LABEL[i.status]||[i.status])[0])}</td><td>${i.distance??"—"}</td></tr>`).join("")}</table>`:"";
  }catch(e){}
}
$("#addAsset").onsubmit=async(e)=>{
  e.preventDefault();
  const fd=new FormData(e.target);
  const r=await fetch("/api/assets",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(Object.fromEntries(fd))});
  const d=await r.json();
  e.target.reset(); await refreshFleet();
  if(d.id) $("#assetSelect").value=String(d.id);
  setStatus("Asset added. Enroll its baseline: record it running normally, 3+ clips.");
  document.querySelector("#console").scrollIntoView({behavior:"smooth"});
};

/* ---------- route agent ---------- */
$("#routeBtn").onclick=async()=>{
  const out=$("#routeOut"); out.innerHTML="<p class='hint'>Agent planning route…</p>";
  try{
    const d=await (await fetch("/api/agent/route")).json();
    out.innerHTML=d.stops.length?`<ol class="evidence">${d.stops.map(s=>
      `<li><strong>${esc(s.name)}</strong>${s.site?` · ${esc(s.site)}`:""} — priority ${s.priority}<br>
       <span class="hint">${s.reasons.map(esc).join("; ")}</span></li>`).join("")}</ol>
       <p class="hint">${esc(d.note)}</p>`
      :"<p class='hint'>No assets yet — add machines to the fleet board first.</p>";
  }catch(e){ out.innerHTML="<p class='hint'>Route planning failed.</p>"; }
};

/* ---------- continuous monitor ---------- */
let monitor=null;
$("#monitorBtn").onclick=async()=>{
  if(monitor){ monitor.stop(); return; }
  const assetId=Number($("#assetSelect").value);
  if(!assetId){ setStatus("Select an asset with an enrolled baseline first.",true); return; }
  setMode("scan");
  try{
    const stream=await navigator.mediaDevices.getUserMedia({audio:true});
    const ctx=new (window.AudioContext||window.webkitAudioContext)();
    const src=ctx.createMediaStreamSource(stream);
    const an=ctx.createAnalyser(); an.fftSize=16384; src.connect(an);
    const ring=[]; let stopped=false;
    const grab=setInterval(()=>{
      const buf=new Float32Array(an.fftSize); an.getFloatTimeDomainData(buf);
      ring.push({buf,rate:ctx.sampleRate});
      if(ring.length>8) ring.shift();
    },500);
    const scanTick=async()=>{
      if(stopped||ring.length<6) return;
      const rate=ring[0].rate;
      const total=ring.reduce((a,r)=>a+r.buf.length,0);
      const all=new Float32Array(total); let o=0;
      for(const r of ring){ all.set(r.buf,o); o+=r.buf.length; }
      // naive resample to 16k (monitor mode; route scans use full decode)
      const ratio=rate/16000, n=Math.floor(all.length/ratio), pcm16=new Float32Array(n);
      for(let i=0;i<n;i++) pcm16[i]=all[Math.floor(i*ratio)];
      drawWave($("#wave"),pcm16.slice(-16000*4));
      try{
        const r=await fetch("/api/scan",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({asset_id:assetId,source:"continuous-monitor",sample_rate:16000,
            pcm_b64:pcmToB64(pcm16.slice(-16000*6))})});
        const d=await r.json();
        if(r.ok){ renderScan(d); renderFeatures(d.physics);
          setStatus(`Monitor: ${d.status} · distance ${d.distance} · ${new Date().toLocaleTimeString()}`);
          if(d.status==="anomalous") document.title="⚠ Resona anomaly — "+d.asset;
        }
      }catch(e){}
    };
    const tick=setInterval(scanTick,6000);
    monitor={stop(){ stopped=true; clearInterval(grab); clearInterval(tick);
      stream.getTracks().forEach(t=>t.stop()); ctx.close(); monitor=null;
      $("#monitorBtn").textContent="▶ Continuous monitor (scan mode)";
      document.title="Resona — acoustic baseline monitoring for rotating machines";
      setStatus("Continuous monitor stopped."); }};
    $("#monitorBtn").textContent="■ Stop continuous monitor";
    setStatus("Continuous monitor running — scanning every 6 seconds against baseline.");
  }catch(e){ setStatus("Microphone unavailable for monitor mode.",true); }
};

/* ---------- validation + boot ---------- */
async function loadValidation(){
  try{
    const v=await (await fetch("/api/validation")).json();
    if(!v.available){ $("#validationNote").textContent=v.note; return; }
    $("#validationNote").textContent=
      `${v.dataset}. Protocol: ${v.protocol}. Engine: ${v.engine}.`;
    $("#validationTable").innerHTML=`<table><tr><th>MACHINE</th><th>ID</th><th>BASELINE CLIPS</th>
      <th>TEST NORMAL / ANOMALY</th><th>MEDIAN DIST NORMAL</th><th>MEDIAN DIST ANOMALY</th><th>PHYSICS AUC</th><th>CLAP AUC</th><th>FUSED AUC</th></tr>
      ${v.results.map(r=>`<tr><td>${esc(r.machine)}</td><td>${esc(r.machine_id)}</td><td>${r.baseline_clips}</td>
        <td>${r.test_normal} / ${r.test_anomaly}</td><td>${r.median_distance_normal}</td>
        <td>${r.median_distance_anomaly}</td><td>${r.physics_auc??"—"}</td><td>${r.clap_auc??"—"}</td><td><strong>${r.auc}</strong></td></tr>`).join("")}
      <tr><td colspan="8"><strong>Mean fused AUC across machines</strong></td><td><strong>${v.mean_auc}</strong></td></tr></table>`;
    $("#validationLimits").textContent=
      "Read this honestly: AUC 0.5 is chance, 1.0 is perfect separation. Where a machine sits near chance, this engine on its own is not enough for that machine type — that is a measured limit, published here instead of hidden. CLAP embedding distance is not included in these numbers.";
    const hp=$("#heroProof");
    hp.children[0].querySelector("strong").textContent=v.mean_auc;
  }catch(e){ $("#validationNote").textContent="Validation results unavailable."; }
}
(async()=>{
  try{
    await (await fetch("/api/health")).json();
    $("#sysDot").className="dot ok"; $("#sysText").textContent="backend live";
    $("#footStat").textContent="backend · SQLite fleet record · CLAP in-browser";
  }catch(e){ $("#sysDot").className="dot bad"; $("#sysText").textContent="backend offline"; }
  setMode("baseline");
  refreshFleet(); loadValidation();
})();
