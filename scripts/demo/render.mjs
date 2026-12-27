// Render the demo to video. Needs Node 22+, Google Chrome and ffmpeg; no npm packages.
//   node scripts/demo/render.mjs docs/demo/migrationlab-demo.mp4      the video, a poster and captions
//   node scripts/demo/render.mjs --stills DIR 10,40,95                single frames, for checking
import {spawn} from "node:child_process";
import {mkdtempSync, writeFileSync, rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join, dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
const here = dirname(fileURLToPath(import.meta.url)), FPS = 10;
const profile = mkdtempSync(join(tmpdir(), "demo-chrome-"));
const chrome = spawn("google-chrome", ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1280,720",
  "--remote-debugging-port=0", `--user-data-dir=${profile}`, `file://${here}/demo.html#render`], {stdio: ["ignore", "ignore", "pipe"]});
const closed = new Promise(r => chrome.once("exit", r));
const browser = await new Promise(r => { let s = ""; chrome.stderr.on("data", d => { s += d; const m = s.match(/ws:\/\/[^\s]+/); if (m) r(m[0]); }); });
const port = new URL(browser).port;
let page; while (!(page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(p => p.type === "page"))) await new Promise(r => setTimeout(r, 100));
const ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let id = 0; const wait = new Map();
ws.onmessage = m => { const d = JSON.parse(m.data); if (wait.has(d.id)) { wait.get(d.id)(d.result); wait.delete(d.id); } };
const send = (method, params = {}) => new Promise(r => { wait.set(++id, r); ws.send(JSON.stringify({id, method, params})); });
const js = async e => (await send("Runtime.evaluate", {expression: e, returnByValue: true})).result.value;
await send("Emulation.setDeviceMetricsOverride", {width: 1280, height: 720, deviceScaleFactor: 1, mobile: false});
while (!(await js("typeof seek === 'function' && document.readyState === 'complete'"))) await new Promise(r => setTimeout(r, 100));
const shot = async () => Buffer.from((await send("Page.captureScreenshot", {format: "png"})).data, "base64");
const args = process.argv.slice(2);
if (args[0] === "--stills") {
  for (const t of args[2].split(",")) { await js(`seek(${t})`); writeFileSync(join(args[1], `t${t.padStart(3, "0")}.png`), await shot()); }
} else {
  const out = resolve(args[0]), total = await js("TOTAL"), caps = await js("CAPTIONS");
  const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", FPS, "-c:v", "png", "-i", "-",
    "-c:v", "libx264", "-crf", "20", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], {stdio: ["pipe", "inherit", "inherit"]});
  let seen = null, png = null, drawn = 0;
  for (let f = 0; f < total * FPS; f++) {
    const key = await js(`seek(${f / FPS})`);
    if (key !== seen) { png = await shot(); seen = key; drawn++; }   // still pictures are reused
    if (!ff.stdin.write(png)) await new Promise(r => ff.stdin.once("drain", r));
  }
  ff.stdin.end(); const code = await new Promise(r => ff.once("exit", r));
  const ts = s => new Date(s * 1000).toISOString().slice(11, 23);
  writeFileSync(out.replace(/\.mp4$/, ".vtt"), "WEBVTT\n\n" + caps.map(c => `${ts(c.from)} --> ${ts(c.to)}\n${c.text}\n`).join("\n"));
  console.log(`${out}: ${total} s, ${drawn} distinct frames, ffmpeg exit ${code}`);
}
ws.close(); chrome.kill(); await closed; rmSync(profile, {recursive: true, force: true});
