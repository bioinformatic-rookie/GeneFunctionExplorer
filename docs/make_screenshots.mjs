// 用 Edge headless + CDP 自动截取 GeneFunctionExplorer 界面截图（用于使用手册）
// 运行：node docs/make_screenshots.mjs   （需 app.py 已在 5000 端口运行）
import { spawn } from "node:child_process";
import { setTimeout as sleep } from "node:timers/promises";
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";

const EDGE =
  process.env.EDGE_PATH ||
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = path.resolve(process.cwd(), "docs/screenshots");
const APP_URL = process.env.APP_URL || "http://127.0.0.1:5000/";
const PORT = Number(process.env.CDP_PORT || 9333);

mkdirSync(OUT, { recursive: true });

const userDir = path.join(process.env.TEMP || ".", "gfe-cdp-" + Date.now());
const proc = spawn(
  EDGE,
  [
    "--headless=new",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--remote-debugging-port=" + PORT,
    "--user-data-dir=" + userDir,
    "--window-size=1440,1100",
    "about:blank",
  ],
  { stdio: "ignore" }
);

async function waitTarget() {
  for (let i = 0; i < 100; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (page) return page;
    } catch (e) {
      /* not ready */
    }
    await sleep(200);
  }
  throw new Error("DevTools target not found");
}

const page = await waitTarget();
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  ws.onopen = resolve;
  ws.onerror = reject;
});

let msgId = 0;
const pending = new Map();
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) {
    pending.get(m.id)(m);
    pending.delete(m.id);
  }
};
function send(method, params = {}) {
  return new Promise((resolve) => {
    const id = ++msgId;
    pending.set(id, resolve);
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function evalJs(expression) {
  const r = await send("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  return r.result && r.result.result ? r.result.result.value : undefined;
}

async function waitFor(expression, timeoutMs = 15000, interval = 300) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      if (await evalJs(expression)) return true;
    } catch (e) {
      /* ignore */
    }
    await sleep(interval);
  }
  return false;
}

async function navigate(url) {
  await send("Page.navigate", { url });
  await waitFor('document.readyState === "complete"', 20000);
  await sleep(400);
}

async function shot(name) {
  const r = await send("Page.captureScreenshot", { format: "png" });
  const buf = Buffer.from(r.result.data, "base64");
  writeFileSync(path.join(OUT, name), buf);
  console.log("saved", name, buf.length, "bytes");
}

try {
  await send("Page.enable");
  await send("Runtime.enable");

  // 01 首页（介绍 + 工作流程）
  await navigate(APP_URL);
  await waitFor('document.querySelectorAll(".division-tab").length >= 6', 15000);
  await evalJs("window.scrollTo(0,0)");
  await sleep(400);
  await shot("01-home.png");

  // 02 物种树下拉（植物 / triticum）
  await evalJs('document.querySelector(".input-panel").scrollIntoView({block:"start"})');
  await sleep(400);
  await evalJs('document.getElementById("speciesToggle").click()');
  await sleep(400);
  await evalJs('[...document.querySelectorAll(".division-tab")].find(b=>b.dataset.division==="EnsemblPlants")?.click()');
  await sleep(700);
  await evalJs(
    'const s=document.getElementById("speciesSearch"); s.value="triticum"; s.dispatchEvent(new Event("input",{bubbles:true}));'
  );
  await sleep(900);
  await shot("02-species.png");

  // 03 结果表格（真实查询 BRCA2 / TP53 / EGFR）
  await navigate(APP_URL);
  await waitFor('document.querySelectorAll(".division-tab").length >= 6', 15000);
  await evalJs(`
    (function(){
      document.getElementById('species').value='homo_sapiens';
      const lb=document.getElementById('speciesLabel');
      lb.textContent='Human（homo_sapiens）'; lb.classList.remove('placeholder');
      document.getElementById('genes').value='BRCA2\\nTP53\\nEGFR';
      document.getElementById('fetchSeq').checked=true;
      document.getElementById('submitBtn').click();
    })()
  `);
  const ok = await waitFor(
    'document.querySelectorAll("#resultBody tr").length >= 3 && document.getElementById("submitBtn").disabled === false',
    180000,
    1000
  );
  console.log("results ready:", ok);
  await sleep(600);
  await evalJs('document.querySelector(".result-panel").scrollIntoView({block:"start"})');
  await sleep(500);
  await shot("03-results.png");

  // 04 结构域验证区
  await evalJs('document.querySelector("#validation").scrollIntoView({block:"start"})');
  await sleep(500);
  await shot("04-interpro.png");

  // 05 使用说明 / 常见问题
  await evalJs('document.querySelector("#help").scrollIntoView({block:"start"})');
  await sleep(500);
  await shot("05-help.png");
} finally {
  try {
    ws.close();
  } catch (e) {
    /* ignore */
  }
  proc.kill();
}
