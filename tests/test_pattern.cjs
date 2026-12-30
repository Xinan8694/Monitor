// Feed the actual test card's drawing routine to FFmpeg. No browser or display is emulated.
// Run from the repository root with Node, Python 3 and FFmpeg on PATH.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const vm = require("node:vm");

const tools = path.join(__dirname, "..", "tools", "dual_input");
const pixels = Buffer.alloc(3072);
let patch, sweep;
const canvas = {
  fillText() {},
  fillRect(x, y, w, h) {
    if (sweep) sweep.push([x,y,w,h,this.fillStyle]);
    if (y === 1220) patch = [x, w, h, this.fillStyle];
    if (y !== 1016) return;
    assert.equal(h, 128);
    const color = this.fillStyle;
    const [red, green, blue] = [1, 3, 5].map(i=>parseInt(color.slice(i,i+2),16));
    const offset = x < 1920 ? x - 128 : 1536 + x - 2176;
    pixels.fill(Math.round(.299*red+.587*green+.114*blue),offset,offset+w);
  }
};
const mock = {getContext:()=>canvas};
const events = {};
const env = vm.createContext({document:{
  querySelector:()=>mock,
  addEventListener(type,fn){ (events[type] ??= []).push(fn); }
}});
const html = fs.readFileSync(path.join(tools,"pattern.html"),"utf8");
vm.runInContext(html.split("<script>")[1].split("</script>")[0],env);
function send(type, values={}){ events[type].forEach(fn=>fn(values)); }
send("mousedown",{button:0});
assert.equal(patch,undefined);
env.document.fullscreenElement=mock;
for (const [x,color] of [[128,"#253742"],[2176,"#000"]]){
  vm.runInContext(`left=${x};bg="${color}";`,env);
  send("mousedown",{button:0});
  assert.deepEqual(patch,[x+576,384,216,"#ffffff"]);
  send("keydown",{code:"Enter"});
  send("mouseup",{button:0});
  assert.equal(patch[3],"#ffffff");
  send("keyup",{code:"Enter"});
  assert.equal(patch[3],color);
  send("keydown",{code:"Enter"});
  assert.equal(patch[3],"#ffffff");
  send("blur");
  assert.equal(patch[3],color);
}
// Exercise both edges, concurrent corner updates and clearing of the old positions.
for (const [value,x,y] of [[0,3808,2128],[120,1904,1064],[240,0,0],[241,15,8]]){
  sweep = [];
  vm.runInContext(`role="B"; bg="#000"; ink="#ffc358"; code(${value});`,env);
  assert.deepEqual(sweep.slice(0,4),[
    [0,720,3840,32,"#000"], [600,0,32,2160,"#000"],
    [x,720,32,32,"#ffffff"], [600,y,32,32,"#00ffff"]
  ]);
  for (const cx of [0,3808]) for (const cy of [0,2128])
    assert.ok(sweep.some(([a,b,w,h,c])=>a===cx && b===cy && w===32 && h===32 &&
      c===(value&1?"#ffffff":"#000")));
}
sweep = undefined;
const paint = new vm.Script(`
  role="A"; ink="#4ce4f8"; left=128; code((16340+Math.floor(t/3))%16384);
  role="B"; ink="#ffc358"; left=2176; code(Math.floor(Math.min(t,479)/4));
`);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "monitor-test-"));
try {
  const raw = path.join(tmp, "test.raw");
  const clip = path.join(tmp, "test.mkv");
  const fd = fs.openSync(raw, "wx");
  try {
    for (let t=0; t<960; t++) {
      env.t = t;
      paint.runInContext(env);
      if (t===10) pixels.fill(98,0,96);
      for (let row=0; row<8; row++) fs.writeSync(fd,pixels);
    }
  } finally { fs.closeSync(fd); }
  execFileSync("ffmpeg", ["-loglevel","error","-f","rawvideo","-pixel_format","gray",
    "-video_size","3072x8","-framerate","480","-i",raw,"-c:v","ffv1",clip]);
  const result = JSON.parse(execFileSync(process.env.PYTHON || (process.platform==="win32"?"python":"python3"),
    ["-B",path.join(tools,"optical.py"),clip,"--fps","480",
     "--a","0,0,1536,8","--b","1536,0,1536,8"],{encoding:"utf8"}));
  assert.deepEqual([result.A.samples,result.A.invalid,result.A.step_one,result.A.other_steps],[960,1,319,0]);
  assert.deepEqual([result.B.changes,result.B.invalid,result.B.longest_equal_run],[119,0,484]);
  console.log(JSON.stringify(result,null,2));
} finally { fs.rmSync(tmp,{recursive:true,force:true}); }
