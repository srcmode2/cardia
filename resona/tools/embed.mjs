import { AutoProcessor, ClapAudioModelWithProjection } from "@huggingface/transformers";
import fs from "fs";
const processor = await AutoProcessor.from_pretrained("Xenova/clap-htsat-unfused");
const model = await ClapAudioModelWithProjection.from_pretrained("Xenova/clap-htsat-unfused");
function readWav48(path){
  const buf = fs.readFileSync(path);
  // find data chunk
  let off=12, data=null;
  while(off<buf.length-8){ const id=buf.toString("ascii",off,off+4); const sz=buf.readUInt32LE(off+4);
    if(id==="data"){ data=buf.subarray(off+8,off+8+sz); break; } off+=8+sz+(sz%2); }
  const n=data.length/2, x=new Float32Array(n);
  for(let i=0;i<n;i++) x[i]=data.readInt16LE(i*2)/32768;
  const y=new Float32Array(n*3);
  for(let i=0;i<n;i++){ const a=x[i], b=x[Math.min(n-1,i+1)];
    y[i*3]=a; y[i*3+1]=a+(b-a)/3; y[i*3+2]=a+2*(b-a)/3; }
  return y;
}
const out={};
const t0=Date.now(); let count=0;
for(const machine of ["fan","pump"]) for(const mid of ["00","02"]){
  const sets={train:[],normal:[],anomaly:[]};
  const jobs=[["train","train","normal",40],["normal","test","normal",30],["anomaly","test","anomaly",30]];
  for(const [key,split,label,n] of jobs){
    for(let i=0;i<n;i++){
      const p=`../data/dcase/${machine}/${split}/${label}_id_${mid}_${String(i).padStart(8,"0")}.wav`;
      const inputs=await processor(readWav48(p));
      const {audio_embeds}=await model(inputs);
      sets[key].push(Array.from(audio_embeds.data));
      if(++count%50===0) console.log(count, ((Date.now()-t0)/1000).toFixed(0)+"s");
    }
  }
  out[`${machine}_${mid}`]=sets;
}
fs.writeFileSync("../data/clap_embeddings.json", JSON.stringify(out));
console.log("done",count,((Date.now()-t0)/1000).toFixed(0)+"s");
