/* ===========================================================================
   GeneFunctionExplorer —— 前端逻辑（原生 JavaScript，无构建链）
   v1.4：国际化、基因示例、并发提速、断点续传、测速/ETA、归类总结、知识注释、重试、自动打开浏览器
   =========================================================================== */

(function () {
  "use strict";

  // ---------------- 状态 ----------------
  const state = {
    jobId: null,
    timestamp: "",
    fetchSequences: false,
    results: [],
    selected: new Set(),
    sortCol: null,
    sortDir: "asc",
    page: 1,
    pageSize: 20,
    globalQuery: "",
    pfamQuery: "",
    pantherQuery: "",
    interproRows: [],
    interproSource: "",
    jobStatus: null,
    filtersBuilt: false,
    exampleGene: null,
  };

  const speciesState = { divisions: [], currentDivision: null, query: "" };
  const speciesCache = new Map();
  let speciesSearchTimer = null;

  // ---------------- 国际化 ----------------
  let LANG = localStorage.getItem("gfe-lang") || "zh";
  const I18N = {
    zh: {
      "nav.tool": "分析工具", "nav.workflow": "工作流程", "nav.help": "使用说明", "nav.manual": "使用手册",
      "crumb.home": "首页", "crumb.title": "基因功能注释与结构域验证",
      "hero.title": "基因功能注释 · 序列获取 · 结构域验证",
      "hero.lead": "输入基因组版本与基因列表，自动检索每个基因 canonical 转录本的 Pfam / PANTHER 注释、cDNA 与蛋白长度，汇成可筛选表格并支持 Excel / FASTA 导出、结果归类总结与实时测速；勾选基因可提交 InterProScan 结构域验证，并用 UniProt / InterPro / NCBI 做知识注释与文献汇总；大批量任务并发处理、可暂停续传。",
      "hero.start": "开始使用", "hero.manual": "下载使用手册（DOCX）",
      "wf.title": "工作流程",
      "wf.s1t": "选择基因组", "wf.s1p": "按分类树选择物种（脊椎动物、植物、真菌、后生动物、原生生物、细菌），支持中文名 / 拉丁名搜索。",
      "wf.s2t": "输入基因", "wf.s2p": "粘贴 gene symbol 或 Ensembl 基因 ID，或上传 .txt / .csv；可选同时获取 Protein 与 CDS 序列。",
      "wf.s3t": "查看与导出", "wf.s3p": "在结果表中筛选、排序、多选，导出 Excel 与 FASTA；勾选基因可提交结构域验证。",
      "tool.title": "分析工具", "tool.desc": "工具在本地运行；基因数据经网络查询 Ensembl 与 EBI，任务会保存到本地，支持断点续传。",
      "input.title": "输入", "input.species": "基因组版本", "input.speciesPh": "请选择基因组版本…",
      "input.speciesSearch": "搜索物种（中文名 / 拉丁名）…", "input.speciesHint": "按「分类 → 物种」选择，无需自己查物种名。",
      "input.genes": "基因 ID 列表", "input.genesPh": "每行一个基因 ID，例如 BRCA2",
      "input.genesPhEx": "每行一个基因 ID，例如 {0}（该基因组的 ID 示例）",
      "input.upload": "文件上传", "input.drop": "拖拽文件到这里，或", "input.browse": "点击选择",
      "input.dropHint": "支持 .txt / .csv，一行一个基因 ID", "input.fetch": "获取 Protein/CDS 序列",
      "input.fetchHint": "仅需功能注释时保持关闭", "input.submit": "提交",
      "ctrl.pause": "暂停", "ctrl.resume": "继续", "ctrl.cancel": "中断", "jobs.title": "已保存的任务",
      "result.title": "结果", "result.exportExcel": "导出 Excel", "result.exportProtein": "导出 Protein fasta",
      "result.exportCds": "导出 CDS fasta", "result.interpro": "提交结构域验证", "result.search": "全局搜索关键字…",
      "result.empty": "暂无结果。请先输入基因 ID 并提交。", "result.noMatch": "没有匹配当前筛选条件的结果。",
      "ipr.title": "结构域验证", "ipr.desc": "勾选基因后提交 InterProScan；若 EBI 暂不可用会自动回退为 Ensembl 预计算注释。",
      "ipr.task": "验证任务", "ipr.email": "邮箱（必填，EBI 任务通知用）", "ipr.emailHint": "请填写真实邮箱；example.com 等测试域名会被 EBI 拒绝。",
      "ipr.export": "导出验证结果 Excel", "ipr.search": "搜索验证结果（Gene ID / accession / 名称）…",
      "ipr.empty": "尚无验证结果。请先在结果表中勾选基因并点击「提交结构域验证」。",
      "help.title": "使用说明与常见问题",
      "help.q1": "如何选择基因组版本？", "help.a1": "点击「基因组版本」下拉框，按分类（脊椎动物 / 植物 / 真菌 / 后生动物 / 原生生物 / 细菌）选择，可用中文名或拉丁名搜索；也可以点面板底部「手动输入」直接填写 Ensembl 物种名，例如 homo_sapiens。",
      "help.q2": "结果表格包含哪些字段？", "help.a2": "固定为 6 列：Gene ID、Transcript ID、Pfam、PANTHER、cDNA length (bp)、Protein length (aa)。多条 Pfam / PANTHER 注释用 ; 分隔放在同一单元格。",
      "help.q3": "如何大批量查询并断点续传？", "help.a3": "工具并发处理并自动限速；任务会保存到本地，可暂停 / 继续 / 中断，关电脑后重新打开可在「已保存的任务」中继续。",
      "help.q4": "结构域验证为什么需要真实邮箱？", "help.a4": "InterProScan 由 EBI 提供，提交时必须携带邮箱用于任务通知；example.com 等测试域名会被 EBI 拒绝。",
      "help.q5": "数据来源与引用", "help.a5": "基因与注释数据来自 Ensembl REST API；结构域验证来自 InterProScan（EBI）。本工具仅供科研参考。",
      "help.manual": "下载完整使用手册（DOCX，含截图）",
      "footer.tag": "本地单机 Web 工具 · v1.4", "footer.data": "数据来源", "footer.docs": "文档",
      "footer.manual": "使用手册（DOCX）", "footer.note": "数据来自 Ensembl 与 InterPro/EBI 公共接口，仅供科研参考。",
      "st.needSpecies": "请先选择基因组版本", "st.needGenes": "请输入基因 ID",
      "st.submitted": "已提交 {0} 个基因，处理中…", "st.progress": "处理中… 已处理 {0} / {1}",
      "st.done": "完成：共 {0} 个基因，成功 {1}，失败 {2}",
      "st.paused": "任务已暂停（已完成 {0} / {1}）", "st.cancelled": "任务已中断，已完成 {0} / {1} 个基因",
      "st.pollFail": "轮询进度失败：", "stats.total": "共", "stats.success": "成功", "stats.failed": "失败",
      "species.loading": "加载中…", "species.empty": "没有匹配的物种", "species.noDiv": "未获取到分类列表",
      "species.loadFail": "分类列表加载失败：", "manual.input": "手动输入", "manual.prompt": "请输入 Ensembl 物种名，例如 homo_sapiens / triticum_dicoccoides：",
      "jobs.none": "暂无已保存的任务", "jobs.resume": "继续",
    },
    en: {
      "nav.tool": "Analysis", "nav.workflow": "Workflow", "nav.help": "Help", "nav.manual": "Manual",
      "crumb.home": "Home", "crumb.title": "Gene Function Annotation & Domain Validation",
      "hero.title": "Gene annotation · sequence retrieval · domain validation",
      "hero.lead": "Enter a genome version and a list of genes. The tool fetches each gene's canonical transcript, Pfam / PANTHER annotations, cDNA and protein lengths into a filterable table with Excel / FASTA export, classification summaries and live speed/ETA. Select genes for InterProScan domain validation and enrich results with knowledge annotation and literature from UniProt / InterPro / NCBI. Large batches run concurrently and can be paused or resumed.",
      "hero.start": "Get started", "hero.manual": "Download manual (DOCX)",
      "wf.title": "Workflow",
      "wf.s1t": "Select a genome", "wf.s1p": "Choose a species via a category tree (vertebrates, plants, fungi, metazoa, protists, bacteria), with common/latin name search.",
      "wf.s2t": "Enter genes", "wf.s2p": "Paste gene symbols or Ensembl gene IDs, or upload .txt / .csv; optionally fetch Protein and CDS sequences.",
      "wf.s3t": "Review & export", "wf.s3p": "Filter, sort, multi-select, and export Excel / FASTA; submit selected genes for domain validation.",
      "tool.title": "Analysis tool", "tool.desc": "Runs locally; queries Ensembl & EBI over the network. Tasks are saved locally and support resume.",
      "input.title": "Input", "input.species": "Genome version", "input.speciesPh": "Select a genome version…",
      "input.speciesSearch": "Search species (common / latin name)…", "input.speciesHint": "Pick a category, then a species; no manual lookup needed.",
      "input.genes": "Gene ID list", "input.genesPh": "One gene ID per line, e.g. BRCA2",
      "input.genesPhEx": "One gene ID per line, e.g. {0} (example ID for this genome)",
      "input.upload": "File upload", "input.drop": "Drag & drop a file here, or", "input.browse": "browse",
      "input.dropHint": "Supports .txt / .csv, one gene ID per line", "input.fetch": "Fetch Protein/CDS sequences",
      "input.fetchHint": "Leave off if you only need functional annotation", "input.submit": "Submit",
      "ctrl.pause": "Pause", "ctrl.resume": "Resume", "ctrl.cancel": "Cancel", "jobs.title": "Saved tasks",
      "result.title": "Results", "result.exportExcel": "Export Excel", "result.exportProtein": "Export Protein FASTA",
      "result.exportCds": "Export CDS FASTA", "result.interpro": "Submit domain validation", "result.search": "Global keyword search…",
      "result.empty": "No results yet. Enter gene IDs and submit.", "result.noMatch": "No rows match the current filter.",
      "ipr.title": "Domain validation", "ipr.desc": "Submit selected genes to InterProScan; falls back to Ensembl precomputed annotations if EBI is unavailable.",
      "ipr.task": "Validation task", "ipr.email": "Email (required, for EBI notifications)", "ipr.emailHint": "Use a real email; test domains like example.com are rejected by EBI.",
      "ipr.export": "Export validation Excel", "ipr.search": "Search results (Gene ID / accession / name)…",
      "ipr.empty": "No results yet. Select genes and submit domain validation.",
      "help.title": "Help & FAQ",
      "help.q1": "How do I select a genome version?", "help.a1": "Click the genome dropdown and pick a category (vertebrates / plants / fungi / metazoa / protists / bacteria), search by common or latin name, or use the manual input to type an Ensembl species name such as homo_sapiens.",
      "help.q2": "What columns does the result table have?", "help.a2": "Six fixed columns: Gene ID, Transcript ID, Pfam, PANTHER, cDNA length (bp), Protein length (aa). Multiple Pfam / PANTHER entries are joined with ; in one cell.",
      "help.q3": "How do I run a large batch with resume?", "help.a3": "The tool processes genes concurrently with rate limiting. Tasks are saved locally and can be paused / resumed / cancelled; after closing the app, resume from Saved tasks.",
      "help.q4": "Why does domain validation need a real email?", "help.a4": "InterProScan is provided by EBI and requires an email for job notifications; test domains like example.com are rejected.",
      "help.q5": "Data sources & citation", "help.a5": "Gene and annotation data come from the Ensembl REST API; domain validation comes from InterProScan (EBI). For research use only.",
      "help.manual": "Download the full manual (DOCX, with screenshots)",
      "footer.tag": "Local web tool · v1.4", "footer.data": "Data sources", "footer.docs": "Docs",
      "footer.manual": "Manual (DOCX)", "footer.note": "Data from Ensembl and InterPro/EBI public APIs; for research use only.",
      "st.needSpecies": "Please select a genome version first", "st.needGenes": "Please enter gene IDs",
      "st.submitted": "Submitted {0} genes, processing…", "st.progress": "Processing… {0} / {1} done",
      "st.done": "Done: {0} genes total, {1} succeeded, {2} failed",
      "st.paused": "Task paused ({0} / {1} completed)", "st.cancelled": "Task cancelled, {0} / {1} genes completed",
      "st.pollFail": "Failed to poll progress: ", "stats.total": "Total", "stats.success": "success", "stats.failed": "failed",
      "species.loading": "Loading…", "species.empty": "No matching species", "species.noDiv": "No divisions loaded",
      "species.loadFail": "Failed to load divisions: ", "manual.input": "Manual input", "manual.prompt": "Enter an Ensembl species name, e.g. homo_sapiens / triticum_dicoccoides:",
      "jobs.none": "No saved tasks", "jobs.resume": "Resume",
    },
  };

  Object.assign(I18N.zh, {
    "result.report": "下载技术报告",
    "summary.title": "结果归类总结",
    "summary.desc": "运行完成后自动把结果按 Pfam / PANTHER 结构域归类整理，可导出归类总结表格。",
    "summary.export": "导出归类总结 Excel",
    "summary.empty": "暂无归类总结。运行任务后自动生成。",
    "knowledge.title": "知识注释与总结",
    "knowledge.desc": "对接 UniProt、InterPro、NCBI、Europe PMC：查询结构域功能、介绍与参考文献，汇总成表并可导出。",
    "knowledge.generate": "生成知识注释",
    "knowledge.export": "导出知识注释文本",
    "knowledge.empty": "点击「生成知识注释」查询 UniProt / InterPro / NCBI。",
    "timing.speed": "平均 {0}s/基因 · {1} 基因/分钟 · 剩余约 {2}",
    "timing.done": "总耗时 {0} · 平均 {1}s/基因",
    "summary.loaded": "归类总结：{0} 个 Pfam 归类，{1} 个 PANTHER 归类，未注释 {2}，失败 {3}",
    "knowledge.loaded": "已处理 {0} / {1} 个基因（UniProt / InterPro / NCBI）",
  });
  Object.assign(I18N.en, {
    "result.report": "Download technical report",
    "summary.title": "Result classification summary",
    "summary.desc": "After completion, results are grouped by Pfam / PANTHER domain; export the summary table.",
    "summary.export": "Export summary Excel",
    "summary.empty": "No summary yet. It is generated automatically after a run.",
    "knowledge.title": "Knowledge annotation & summary",
    "knowledge.desc": "Queries UniProt, InterPro, NCBI, Europe PMC for domain function, descriptions and references into one table.",
    "knowledge.generate": "Generate knowledge annotation",
    "knowledge.export": "Export knowledge text",
    "knowledge.empty": "Click 'Generate knowledge annotation' to query UniProt / InterPro / NCBI.",
    "timing.speed": "avg {0}s/gene · {1} genes/min · ETA {2}",
    "timing.done": "total {0} · avg {1}s/gene",
    "summary.loaded": "Summary: {0} Pfam groups, {1} PANTHER groups, {2} unannotated, {3} failed",
    "knowledge.loaded": "Processed {0} / {1} genes (UniProt / InterPro / NCBI)",
  });

  Object.assign(I18N.zh, {
    "st.manual": "重试 {0} 次仍失败，请人工查找：{1}",
    "help.q6": "知识注释与归类总结怎么用？",
    "help.a6": "运行完成后会自动生成归类总结（按 Pfam / PANTHER 分组，可导出 Excel）；点击「生成知识注释」会用结果里的 Pfam / PANTHER 注释到 InterPro 查询结构域名称、描述与文献（UniProt / NCBI 有记录时一并补充），可导出文本。",
    "help.q7": "失败的基因会重试吗？",
    "help.a7": "会。完成后只对失败基因自动重试，成功结果保留；每个基因最多尝试 5 次，并提示「正在重试失败的基因」。5 次仍失败会提示需人工查找，并写入可下载的技术报告。",
    "help.q8": "桌面快捷方式与自动打开浏览器",
    "help.a8": "运行 create_desktop_shortcut.ps1 可在桌面创建带图标的快捷方式；双击后启动服务并自动在浏览器打开 http://127.0.0.1:5000（可用环境变量 GFE_OPEN_BROWSER=0 关闭自动打开）。",
  });
  Object.assign(I18N.en, {
    "st.manual": "Failed after {0} attempts; manual lookup needed: {1}",
    "help.q6": "How do I use knowledge annotation and classification summary?",
    "help.a6": "After completion a classification summary is generated automatically (grouped by Pfam / PANTHER, exportable as Excel). Click 'Generate knowledge annotation' to query InterPro using the result's Pfam / PANTHER annotations for domain names, descriptions and literature (plus UniProt / NCBI when available); the table and summary can be exported as text.",
    "help.q7": "Are failed genes retried?",
    "help.a7": "Yes. Only failed genes are retried automatically; successful results are kept. Each gene is attempted up to 5 times, with the message 'Retrying failed genes'. After 5 failures the gene is flagged for manual lookup and a downloadable technical report is generated.",
    "help.q8": "Desktop shortcut and auto-open browser",
    "help.a8": "Run create_desktop_shortcut.ps1 to create a desktop shortcut with an icon. Double-clicking it starts the server and automatically opens http://127.0.0.1:5000 in your browser (set GFE_OPEN_BROWSER=0 to disable).",
  });

  function t(key, ...args) {
    let s = (I18N[LANG] && I18N[LANG][key]) || I18N.zh[key] || key;
    if (args.length) args.forEach((a, i) => (s = s.replace("{" + i + "}", a)));
    return s;
  }

  function applyLang() {
    document.documentElement.lang = LANG === "en" ? "en" : "zh-CN";
    langToggle.textContent = LANG === "en" ? "中文" : "EN";
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      const req = el.querySelector(".required");
      el.textContent = t(key);
      if (req) {
        el.appendChild(document.createTextNode(" "));
        el.appendChild(req);
      }
    });
    document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      el.placeholder = t(el.getAttribute("data-i18n-ph"));
    });
    if (speciesLabel.classList.contains("placeholder")) {
      speciesLabel.textContent = t("input.speciesPh");
    }
    updateGenesPlaceholder();
  }

  function setLang(l) {
    LANG = l;
    localStorage.setItem("gfe-lang", l);
    applyLang();
  }

  // ---------------- DOM 引用 ----------------
  const $ = (id) => document.getElementById(id);
  const langToggle = $("langToggle");
  const speciesHidden = $("species");
  const speciesCombo = $("speciesCombo");
  const speciesToggle = $("speciesToggle");
  const speciesLabel = $("speciesLabel");
  const speciesPanel = $("speciesPanel");
  const speciesSearch = $("speciesSearch");
  const divisionTabs = $("divisionTabs");
  const speciesList = $("speciesList");
  const speciesFoot = $("speciesFoot");
  const genesInput = $("genes");
  const fileInput = $("fileInput");
  const dropzone = $("dropzone");
  const browseBtn = $("browseBtn");
  const fetchSeqBox = $("fetchSeq");
  const submitBtn = $("submitBtn");
  const submitStatus = $("submitStatus");
  const jobTime = $("jobTime");
  const statsEl = $("stats");
  const resultBody = $("resultBody");
  const selectAll = $("selectAll");
  const emptyState = $("emptyState");
  const emptyStateText = $("emptyStateText");
  const pagination = $("pagination");
  const globalSearch = $("globalSearch");
  const pfamFilter = $("pfamFilter");
  const pantherFilter = $("pantherFilter");
  const exportExcelBtn = $("exportExcelBtn");
  const exportProteinBtn = $("exportProteinBtn");
  const exportCdsBtn = $("exportCdsBtn");
  const interproBtn = $("interproBtn");
  const interproEmail = $("interproEmail");
  const interproProgress = $("interproProgress");
  const interproSummary = $("interproSummary");
  const exportInterproBtn = $("exportInterproBtn");
  const interproSearch = $("interproSearch");
  const interproBody = $("interproBody");
  const interproEmpty = $("interproEmpty");
  const speedInfo = $("speedInfo");
  const reportBtn = $("reportBtn");
  const exportSummaryBtn = $("exportSummaryBtn");
  const summaryText = $("summaryText");
  const summaryBody = $("summaryBody");
  const summaryEmpty = $("summaryEmpty");
  const knowledgeBtn = $("knowledgeBtn");
  const exportKnowledgeBtn = $("exportKnowledgeBtn");
  const knowledgeStatus = $("knowledgeStatus");
  const knowledgeSummary = $("knowledgeSummary");
  const knowledgeBody = $("knowledgeBody");
  const knowledgeEmpty = $("knowledgeEmpty");
  const jobControls = $("jobControls");
  const pauseBtn = $("pauseBtn");
  const resumeBtn = $("resumeBtn");
  const cancelBtn = $("cancelBtn");
  const jobList = $("jobList");
  const jobListBody = $("jobListBody");

  // ---------------- 基础工具 ----------------
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
    );
  }

  function showStatus(msg, type) {
    submitStatus.innerHTML = `<span class="${type}">${escapeHtml(msg)}</span>`;
  }

  function toast(msg, type) {
    let el = document.getElementById("toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "toast";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.className = "toast " + (type || "info");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => el.classList.add("hide"), 4200);
  }

  function setSubmitting(on) {
    submitBtn.disabled = on;
    submitBtn.querySelector(".btn-label").hidden = on;
    submitBtn.querySelector(".spinner").hidden = !on;
  }

  function parseGenes(text) {
    const seen = new Set();
    const out = [];
    for (const line of String(text || "").split(/\r?\n/)) {
      for (const token of line.split(/[\s,;]+/)) {
        const tkn = token.trim();
        if (tkn && !seen.has(tkn)) {
          seen.add(tkn);
          out.push(tkn);
        }
      }
    }
    return out;
  }

  function formatJobTime(ts) {
    if (!ts || ts.length !== 12) return ts || "";
    return `${ts.slice(0, 4)}-${ts.slice(4, 6)}-${ts.slice(6, 8)} ${ts.slice(8, 10)}:${ts.slice(10, 12)}`;
  }

  function filenameFromResponse(resp, fallback) {
    const cd = resp.headers.get("Content-Disposition") || "";
    const m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)"?/i.exec(cd);
    if (m && m[1]) {
      try {
        return decodeURIComponent(m[1].trim());
      } catch (e) {
        return m[1].trim();
      }
    }
    return fallback;
  }

  async function postDownload(endpoint, body, fallbackName) {
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      throw new Error(data.error || "HTTP " + resp.status);
    }
    const blob = await resp.blob();
    const name = filenameFromResponse(resp, fallbackName);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ---------------- 物种树下拉 ----------------
  let speciesPanelOpen = false;

  function setSpeciesValue(name, label) {
    speciesHidden.value = name;
    speciesLabel.textContent = label || name;
    speciesLabel.classList.remove("placeholder");
    fetchExample(name);
  }

  function updateGenesPlaceholder() {
    genesInput.placeholder = state.exampleGene ? t("input.genesPhEx", state.exampleGene) : t("input.genesPh");
  }

  async function fetchExample(species) {
    state.exampleGene = null;
    if (!species) {
      updateGenesPlaceholder();
      return;
    }
    try {
      const resp = await fetch("/api/species/example?species=" + encodeURIComponent(species));
      const data = await resp.json();
      state.exampleGene = data.example || null;
    } catch (e) {
      state.exampleGene = null;
    }
    updateGenesPlaceholder();
  }

  function setSpeciesFoot(text) {
    speciesFoot.innerHTML = "";
    const span = document.createElement("span");
    span.textContent = text || "";
    const link = document.createElement("a");
    link.href = "#";
    link.textContent = t("manual.input");
    link.addEventListener("click", (e) => {
      e.preventDefault();
      manualSpeciesInput();
    });
    speciesFoot.appendChild(span);
    speciesFoot.appendChild(link);
  }

  function renderSpeciesMessage(msg) {
    speciesList.innerHTML = `<div class="species-empty">${escapeHtml(msg)}</div>`;
  }

  function renderDivisionTabs() {
    divisionTabs.innerHTML = "";
    for (const d of speciesState.divisions) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "division-tab" + (speciesState.currentDivision === d.name ? " active" : "");
      b.dataset.division = d.name;
      b.textContent = d.label;
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        selectDivision(d.name);
      });
      divisionTabs.appendChild(b);
    }
  }

  async function loadDivisions() {
    try {
      const resp = await fetch("/api/species");
      const data = await resp.json();
      speciesState.divisions = data.divisions || [];
      renderDivisionTabs();
      if (!speciesState.divisions.length) {
        renderSpeciesMessage(t("species.noDiv"));
        setSpeciesFoot(t("manual.input"));
        return;
      }
      if (speciesPanelOpen && !speciesState.currentDivision) {
        selectDivision(speciesState.divisions[0].name);
      }
    } catch (err) {
      renderSpeciesMessage(t("species.loadFail") + err.message);
      setSpeciesFoot(t("manual.input"));
    }
  }

  async function selectDivision(name) {
    speciesState.currentDivision = name;
    renderDivisionTabs();
    await loadSpecies(name, speciesSearch.value.trim());
  }

  async function loadSpecies(division, q) {
    speciesState.query = q || "";
    const key = division + "|" + speciesState.query;
    if (speciesCache.has(key)) {
      renderSpeciesList(speciesCache.get(key));
      return;
    }
    speciesList.innerHTML = `<div class="species-empty">${t("species.loading")}</div>`;
    speciesFoot.innerHTML = "";
    try {
      const params = new URLSearchParams({ division, limit: "300" });
      if (q) params.set("q", q);
      const resp = await fetch("/api/species?" + params.toString());
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "load failed");
      speciesCache.set(key, data);
      renderSpeciesList(data);
    } catch (err) {
      renderSpeciesMessage(t("species.loadFail") + err.message);
      setSpeciesFoot(t("manual.input"));
    }
  }

  function renderSpeciesList(data) {
    const items = (data && data.items) || [];
    const total = (data && data.total) || 0;
    speciesList.innerHTML = "";
    if (!items.length) {
      renderSpeciesMessage(t("species.empty"));
      setSpeciesFoot("");
      return;
    }
    const frag = document.createDocumentFragment();
    for (const item of items) {
      const row = document.createElement("div");
      row.className = "species-item";
      row.setAttribute("role", "option");
      const name = document.createElement("span");
      name.className = "sci-name";
      name.textContent = item.display_name || item.name;
      const sci = document.createElement("span");
      sci.className = "sci";
      sci.textContent = item.name;
      row.appendChild(name);
      row.appendChild(sci);
      row.addEventListener("click", () => selectSpecies(item));
      frag.appendChild(row);
    }
    speciesList.appendChild(frag);
    const shown = items.length;
    setSpeciesFoot(`${total}${total > shown ? ` (${shown})` : ""}`);
  }

  function selectSpecies(item) {
    const name = item.name || "";
    const label = item.display_name && item.display_name !== name ? `${item.display_name}（${name}）` : name;
    setSpeciesValue(name, label);
    closeSpeciesPanel();
  }

  function manualSpeciesInput() {
    const val = window.prompt(t("manual.prompt"), "homo_sapiens");
    if (val && val.trim()) {
      const name = val.trim();
      state.exampleGene = null;
      setSpeciesValue(name, name);
      closeSpeciesPanel();
    }
  }

  function openSpeciesPanel() {
    speciesPanel.hidden = false;
    speciesPanelOpen = true;
    speciesToggle.setAttribute("aria-expanded", "true");
    speciesSearch.focus();
    if (!speciesState.divisions.length) loadDivisions();
    else if (!speciesState.currentDivision) selectDivision(speciesState.divisions[0].name);
    else loadSpecies(speciesState.currentDivision, speciesSearch.value.trim());
  }

  function closeSpeciesPanel() {
    speciesPanel.hidden = true;
    speciesPanelOpen = false;
    speciesToggle.setAttribute("aria-expanded", "false");
  }

  // ---------------- 筛选 / 排序 ----------------
  function isBlank(v) {
    return v === null || v === undefined || v === "";
  }

  function getFiltered() {
    const q = state.globalQuery.trim().toLowerCase();
    const pq = state.pfamQuery;
    const aq = state.pantherQuery;
    let rows = state.results.filter((r) => {
      if (q) {
        const hay = `${r.gene_id} ${r.transcript_id} ${r.pfam} ${r.panther}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (pq && !String(r.pfam || "").includes(pq)) return false;
      if (aq && !String(r.panther || "").includes(aq)) return false;
      return true;
    });
    if (state.sortCol) {
      rows = rows.slice().sort((a, b) => {
        const av = a[state.sortCol];
        const bv = b[state.sortCol];
        const aNull = isBlank(av);
        const bNull = isBlank(bv);
        if (aNull && bNull) return 0;
        if (aNull) return 1;
        if (bNull) return -1;
        const cmp = Number(av) - Number(bv);
        return state.sortDir === "asc" ? cmp : -cmp;
      });
    }
    return rows;
  }

  function getExportIds() {
    const filtered = getFiltered().map((r) => r.gene_id);
    if (state.selected.size > 0) {
      const sel = filtered.filter((id) => state.selected.has(id));
      return sel.length ? sel : filtered;
    }
    return filtered;
  }

  function updateSelectAll() {
    const filtered = getFiltered();
    const allSelected = filtered.length > 0 && filtered.every((r) => state.selected.has(r.gene_id));
    const someSelected = filtered.some((r) => state.selected.has(r.gene_id));
    selectAll.checked = allSelected;
    selectAll.indeterminate = !allSelected && someSelected;
  }

  function updateButtons() {
    const hasResults = state.results.length > 0;
    const hasProtein = state.fetchSequences && state.results.some((r) => r.has_protein);
    const hasCds = state.fetchSequences && state.results.some((r) => r.has_cds);
    exportExcelBtn.disabled = !hasResults;
    exportProteinBtn.disabled = !hasProtein;
    exportCdsBtn.disabled = !hasCds;
    interproBtn.disabled = !hasProtein;
  }

  function renderStats() {
    if (!state.results.length) {
      statsEl.innerHTML = "";
      return;
    }
    const total = state.results.length;
    const failed = state.results.filter((r) => r.error).length;
    const success = total - failed;
    statsEl.innerHTML =
      `${t("stats.total")} <b>${total}</b>，` +
      `${t("stats.success")} <span class="ok-num">${success}</span>，` +
      `${t("stats.failed")} <span class="fail-num">${failed}</span>`;
  }

  function renderTable() {
    const filtered = getFiltered();
    const totalPages = Math.max(1, Math.ceil(filtered.length / state.pageSize));
    if (state.page > totalPages) state.page = totalPages;
    const start = (state.page - 1) * state.pageSize;
    const pageRows = filtered.slice(start, start + state.pageSize);

    resultBody.innerHTML = "";
    for (const r of pageRows) {
      const tr = document.createElement("tr");
      if (r.error) tr.classList.add("row-error");

      const tdCheck = document.createElement("td");
      tdCheck.className = "row-check";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state.selected.has(r.gene_id);
      cb.addEventListener("change", () => {
        if (cb.checked) state.selected.add(r.gene_id);
        else state.selected.delete(r.gene_id);
        updateSelectAll();
      });
      tdCheck.appendChild(cb);
      tr.appendChild(tdCheck);

      const tdGene = document.createElement("td");
      tdGene.className = "mono";
      if (r.error) {
        const dot = document.createElement("span");
        dot.className = "err-dot";
        dot.title = r.error;
        tdGene.appendChild(dot);
      }
      tdGene.appendChild(document.createTextNode(r.gene_id));
      tr.appendChild(tdGene);

      const tdTranscript = document.createElement("td");
      tdTranscript.className = "mono";
      tdTranscript.textContent = r.transcript_id || "-";
      tr.appendChild(tdTranscript);

      const tdPfam = document.createElement("td");
      tdPfam.textContent = r.pfam || "-";
      tr.appendChild(tdPfam);
      const tdPanther = document.createElement("td");
      tdPanther.textContent = r.panther || "-";
      tr.appendChild(tdPanther);

      const tdCdna = document.createElement("td");
      tdCdna.className = "num-cell";
      tdCdna.textContent = isBlank(r.cdna_length) ? "-" : String(r.cdna_length);
      tr.appendChild(tdCdna);
      const tdProt = document.createElement("td");
      tdProt.className = "num-cell";
      tdProt.textContent = isBlank(r.protein_length) ? "-" : String(r.protein_length);
      tr.appendChild(tdProt);

      resultBody.appendChild(tr);
    }

    const noData = state.results.length === 0;
    const noMatch = !noData && filtered.length === 0;
    emptyState.hidden = !(noData || noMatch);
    emptyStateText.textContent = noData ? t("result.empty") : noMatch ? t("result.noMatch") : "";

    updateSelectAll();
    renderPagination(filtered.length, totalPages);
  }

  function renderPagination(total, totalPages) {
    pagination.innerHTML = "";
    if (total === 0) return;

    const info = document.createElement("span");
    info.className = "page-info";
    info.textContent = `Page ${state.page} / ${totalPages} · ${total}`;
    pagination.appendChild(info);

    const mkBtn = (label, disabled, targetPage) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "page-btn";
      b.textContent = label;
      b.disabled = disabled;
      if (targetPage != null && !disabled) {
        b.addEventListener("click", () => {
          state.page = targetPage;
          renderTable();
        });
      }
      return b;
    };

    pagination.appendChild(mkBtn("‹", state.page <= 1, state.page - 1));
    const pages = windowedPages(state.page, totalPages);
    let last = 0;
    for (const p of pages) {
      if (p - last > 1) {
        const ell = document.createElement("span");
        ell.className = "page-info";
        ell.textContent = "…";
        pagination.appendChild(ell);
      }
      const b = mkBtn(String(p), false, p);
      if (p === state.page) b.classList.add("active");
      pagination.appendChild(b);
      last = p;
    }
    pagination.appendChild(mkBtn("›", state.page >= totalPages, state.page + 1));
  }

  function windowedPages(current, total) {
    if (total <= 9) return Array.from({ length: total }, (_, i) => i + 1);
    const set = new Set([1, total, current, current - 1, current + 1]);
    return Array.from(set)
      .filter((p) => p >= 1 && p <= total)
      .sort((a, b) => a - b);
  }

  function populateFilters() {
    const pfamSet = new Set();
    const pantherSet = new Set();
    for (const r of state.results) {
      for (const part of String(r.pfam || "").split("; ")) {
        const tkn = part.trim();
        if (tkn && tkn !== "-") pfamSet.add(tkn);
      }
      for (const part of String(r.panther || "").split("; ")) {
        const tkn = part.trim();
        if (tkn && tkn !== "-") pantherSet.add(tkn);
      }
    }
    fillSelect(pfamFilter, pfamSet, "Pfam");
    fillSelect(pantherFilter, pantherSet, "PANTHER");
  }

  function fillSelect(selectEl, values, prefix) {
    selectEl.innerHTML = "";
    const all = document.createElement("option");
    all.value = "";
    all.textContent = `${prefix}：${LANG === "en" ? "All" : "全部"}`;
    selectEl.appendChild(all);
    for (const v of Array.from(values).sort()) {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      selectEl.appendChild(opt);
    }
  }

  // ---------------- 任务控制 ----------------
  function updateJobControls(status) {
    jobControls.hidden = !(status === "running" || status === "paused");
    if (status === "running") {
      pauseBtn.hidden = false;
      resumeBtn.hidden = true;
      cancelBtn.hidden = false;
    } else if (status === "paused") {
      pauseBtn.hidden = true;
      resumeBtn.hidden = false;
      cancelBtn.hidden = false;
    } else {
      jobControls.hidden = true;
    }
  }

  async function loadJobs() {
    try {
      const resp = await fetch("/api/jobs");
      const data = await resp.json();
      const jobs = (data.jobs || []).filter((j) => j.status !== "done");
      jobList.hidden = jobs.length === 0;
      jobListBody.innerHTML = "";
      if (!jobs.length) return;
      for (const j of jobs) {
        const row = document.createElement("div");
        row.className = "job-item";
        const label = document.createElement("span");
        label.className = "job-item-label";
        label.textContent = `${j.species || ""} · ${j.done}/${j.total} · ${j.status}`;
        row.appendChild(label);
        if (j.status === "paused" || j.status === "cancelled") {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn-small";
          b.textContent = t("jobs.resume");
          b.addEventListener("click", () => resumeJob(j.job_id));
          row.appendChild(b);
        }
        jobListBody.appendChild(row);
      }
    } catch (e) {
      /* ignore */
    }
  }

  async function pauseJob() {
    if (!state.jobId) return;
    await fetch(`/api/job/${state.jobId}/pause`, { method: "POST" });
    state.jobStatus = "paused";
    updateJobControls("paused");
  }

  async function resumeJob(jobId) {
    state.jobId = jobId;
    await fetch(`/api/job/${jobId}/resume`, { method: "POST" });
    state.filtersBuilt = false;
    setSubmitting(true);
    await pollProgress(jobId);
  }

  async function cancelJob() {
    if (!state.jobId) return;
    await fetch(`/api/job/${state.jobId}/cancel`, { method: "POST" });
    await pollProgress(state.jobId);
  }

  // ---------------- 提交与进度轮询 ----------------
  async function submitLookup() {
    const species = speciesHidden.value.trim();
    const genes = parseGenes(genesInput.value);
    const fetchSeq = fetchSeqBox.checked;

    if (!species) {
      showStatus(t("st.needSpecies"), "err");
      speciesToggle.focus();
      return;
    }
    if (genes.length === 0) {
      showStatus(t("st.needGenes"), "err");
      genesInput.focus();
      return;
    }

    setSubmitting(true);
    state.fetchSequences = fetchSeq;
    state.filtersBuilt = false;
    resetResultsPanels();
    showStatus(t("st.submitted", genes.length), "warn");
    try {
      const resp = await fetch("/api/lookup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ species, genes, fetch_sequences: fetchSeq }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "submit failed");
      state.jobId = data.job_id;
      state.timestamp = data.timestamp || "";
      if (state.timestamp) jobTime.textContent = formatJobTime(state.timestamp);
      await pollProgress(data.job_id);
    } catch (err) {
      showStatus(err.message, "err");
      setSubmitting(false);
    }
  }

  async function pollProgress(jobId) {
    for (;;) {
      let data;
      try {
        const resp = await fetch(`/api/progress/${jobId}`);
        data = await resp.json();
      } catch (err) {
        showStatus(t("st.pollFail") + err.message, "err");
        setSubmitting(false);
        return;
      }
      state.jobStatus = data.status;
      state.timestamp = data.timestamp || state.timestamp;
      if (state.timestamp) jobTime.textContent = formatJobTime(state.timestamp);
      state.results = data.results || [];
      if (data.timing) renderSpeed(data.timing);
      if (!state.filtersBuilt && state.results.length) {
        populateFilters();
        state.filtersBuilt = true;
      }
      renderStats();
      renderTable();
      updateButtons();
      updateJobControls(data.status);

      if (data.status === "done") {
        state.results = data.results || [];
        populateFilters();
        renderStats();
        renderTable();
        updateButtons();
        let doneMsg = t("st.done", data.stats.total, data.stats.success, data.stats.failed);
        if (data.manual_genes && data.manual_genes.length) {
          doneMsg += " · " + t("st.manual", 5, data.manual_genes.join(", "));
        }
        showStatus(doneMsg, data.stats.failed > 0 ? "warn" : "ok");
        setSubmitting(false);
        knowledgeBtn.disabled = false;
        reportBtn.disabled = false;
        loadSummary(jobId);
        loadJobs();
        return;
      }
      if (data.status === "cancelled") {
        showStatus(t("st.cancelled", data.done, data.total), "warn");
        setSubmitting(false);
        reportBtn.disabled = false;
        if (state.results.length) {
          knowledgeBtn.disabled = false;
          loadSummary(jobId);
        }
        loadJobs();
        return;
      }
      if (data.status === "paused") {
        showStatus(t("st.paused", data.done, data.total), "warn");
        setSubmitting(false);
        loadJobs();
        return;
      }
      showStatus(data.retry_note || t("st.progress", data.done, data.total), "warn");
      await sleep(800);
    }
  }

  // ---------------- 导出 ----------------
  async function exportExcel() {
    const ids = getFiltered().map((r) => r.gene_id);
    if (!ids.length) return toast(t("result.noMatch"), "warn");
    try {
      await postDownload("/api/export/excel", { job_id: state.jobId, gene_ids: ids }, "annotation.xlsx");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function exportFasta(type) {
    const ids = getExportIds();
    if (!ids.length) return toast(t("result.noMatch"), "warn");
    try {
      await postDownload(
        "/api/export/fasta",
        { job_id: state.jobId, type, gene_ids: ids },
        type === "protein" ? "protein.fasta" : "cds.fasta"
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------- InterPro ----------------
  function validEmailClient(email) {
    if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return false;
    const domain = email.split("@").pop().toLowerCase();
    const blocked = ["example.com", "example.org", "example.net", "test.com", "test.org", "test.net", "invalid", "localhost"];
    if (blocked.includes(domain) || domain.startsWith("example.")) return false;
    if (email.toLowerCase() === "your@email.com") return false;
    return true;
  }

  async function submitInterPro() {
    if (!state.jobId) return;
    const filtered = getFiltered().map((r) => r.gene_id);
    const sel = filtered.filter((id) => state.selected.has(id));
    if (sel.length === 0) {
      return toast(t("ipr.empty"), "warn");
    }
    const email = interproEmail.value.trim();
    if (!validEmailClient(email)) {
      interproEmail.focus();
      return toast(t("ipr.emailHint"), "warn");
    }

    state.interproRows = [];
    state.interproSource = "";
    renderInterproTable();
    interproProgress.innerHTML = `<div class="progress-text">Ensembl…</div>`;

    try {
      const pr = await fetch("/api/interpro/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: state.jobId, gene_ids: sel }),
      });
      if (pr.ok) {
        const pd = await pr.json();
        if ((pd.rows || []).length) {
          state.interproRows = pd.rows;
          state.interproSource = "ensembl";
          renderInterproTable();
          interproProgress.innerHTML = `<div class="notice info">Ensembl precomputed domains shown. InterProScan is queued and will replace them.</div>`;
        }
      }
    } catch (e) {
      /* ignore */
    }

    try {
      const resp = await fetch("/api/interpro/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: state.jobId, gene_ids: sel, email }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "submit failed");
      if (data.mode === "ensembl") {
        if (!state.interproRows.length) state.interproRows = data.rows || [];
        renderInterproTable();
        interproProgress.innerHTML = `<div class="notice warn">⚠ ${escapeHtml(data.message || "InterProScan unavailable")}</div>`;
        return;
      }
      await pollInterproJobs(data.jobs || []);
    } catch (err) {
      interproProgress.innerHTML = `<div class="notice err">${escapeHtml(err.message)}</div>`;
    }
  }

  async function pollInterproJobs(jobs) {
    const statusMap = new Map();
    const submitFailed = [];
    const iprscanRows = [];
    for (const j of jobs) {
      if (j.interpro_job_id) {
        statusMap.set(j.interpro_job_id, { gene_id: j.gene_id, transcript_id: j.transcript_id, status: "queued", error: "" });
      } else {
        submitFailed.push(j);
      }
    }
    renderInterproProgress(statusMap, submitFailed);

    for (;;) {
      const pending = [...statusMap.entries()].filter(([, info]) => info.status !== "done" && info.status !== "failed");
      if (pending.length === 0) break;
      await Promise.all(
        pending.map(async ([jobId, info]) => {
          try {
            const resp = await fetch(`/api/interpro/status/${jobId}`);
            const st = await resp.json();
            const s = String(st.status || "").toUpperCase();
            if (s === "FINISHED") {
              info.status = "done";
              const rr = await fetch(`/api/interpro/result/${jobId}`);
              const rd = await rr.json();
              if (rd.rows && rd.rows.length) iprscanRows.push(...rd.rows);
              if (rd.error && (!rd.rows || !rd.rows.length)) info.error = rd.error;
            } else if (["FAILURE", "ERROR", "FAILED", "NOT_FOUND", "CANCELLED"].includes(s)) {
              info.status = "failed";
              info.error = st.error || s;
            } else if (["QUEUED", "PENDING", "SUBMITTED"].includes(s)) {
              info.status = "queued";
            } else {
              info.status = "running";
            }
          } catch (err) {
            info.status = "failed";
            info.error = err.message;
          }
        })
      );
      renderInterproProgress(statusMap, submitFailed);
      renderInterproTable();
      if ([...statusMap.values()].every((i) => i.status === "done" || i.status === "failed")) break;
      await sleep(4000);
    }

    if (iprscanRows.length) {
      state.interproRows = iprscanRows;
      state.interproSource = "iprscan";
      renderInterproTable();
      interproProgress.innerHTML = `<div class="notice info">✅ InterProScan finished.</div>`;
    } else if (state.interproRows.length) {
      interproProgress.innerHTML = `<div class="notice warn">InterProScan did not return results; keeping Ensembl annotations.</div>`;
    } else if (submitFailed.length) {
      const first = submitFailed.find((j) => j.error);
      interproProgress.innerHTML = `<div class="notice err">${escapeHtml(first ? first.error : "unknown error")}</div>`;
    }
  }

  function renderInterproProgress(statusMap, submitFailed) {
    let done = 0, running = 0, queued = 0, failed = 0;
    for (const info of statusMap.values()) {
      if (info.status === "done") done++;
      else if (info.status === "running") running++;
      else if (info.status === "failed") failed++;
      else queued++;
    }
    failed += submitFailed.length;
    const total = statusMap.size + submitFailed.length;
    const pct = total ? Math.round((done / total) * 100) : 0;
    let html =
      `<div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>` +
      `<div class="progress-text">queued ${queued} · running ${running} · done ${done} · failed ${failed} (${total})</div>` +
      `<div class="job-chips">`;
    const chip = (info, cls, label) =>
      `<span class="job-chip ${cls}" title="${escapeHtml(info.error || "")}">${escapeHtml(info.gene_id)} · ${label}</span>`;
    for (const info of statusMap.values()) {
      if (info.status === "done") html += chip(info, "done", "done");
      else if (info.status === "failed") html += chip(info, "failed", "failed");
      else if (info.status === "running") html += chip(info, "running", "running");
      else html += chip(info, "queued", "queued");
    }
    for (const f of submitFailed) html += `<span class="job-chip failed">${escapeHtml(f.gene_id)} · failed</span>`;
    html += "</div>";
    interproProgress.innerHTML = html;
  }

  function renderInterproTable() {
    const q = interproSearch.value.trim().toLowerCase();
    const rows = state.interproRows.filter((r) => {
      if (!q) return true;
      const hay = `${r.gene_id} ${r.transcript_id} ${r.accession} ${r.name} ${r.type} ${r.source} ${r.interpro}`.toLowerCase();
      return hay.includes(q);
    });
    interproBody.innerHTML = "";
    for (const r of rows) {
      const tr = document.createElement("tr");
      for (const key of ["gene_id", "transcript_id", "accession", "name", "type", "source", "start", "stop", "interpro"]) {
        const td = document.createElement("td");
        if (key === "gene_id" || key === "transcript_id" || key === "accession" || key === "interpro") td.className = "mono";
        td.textContent = r[key] == null ? "" : String(r[key]);
        tr.appendChild(td);
      }
      interproBody.appendChild(tr);
    }
    interproEmpty.hidden = rows.length > 0;
    exportInterproBtn.disabled = state.interproRows.length === 0;
    const total = state.interproRows.length;
    const genes = new Set(state.interproRows.map((r) => r.gene_id)).size;
    interproSummary.innerHTML = total ? `${total} records · ${genes} genes` : "";
  }

  async function exportInterpro() {
    if (!state.interproRows.length) return;
    try {
      await postDownload("/api/export/interpro/excel", { rows: state.interproRows, job_id: state.jobId }, "interpro.xlsx");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------- 文件上传 ----------------
  function handleFiles(files) {
    if (!files || !files.length) return;
    const file = files[0];
    const reader = new FileReader();
    reader.onload = () => {
      genesInput.value = String(reader.result || "");
    };
    reader.onerror = () => toast("read failed", "error");
    reader.readAsText(file);
  }

  // ---------------- 测速 / 归类总结 / 知识注释 / 技术报告 ----------------
  function formatDuration(sec) {
    sec = Number(sec) || 0;
    if (sec < 60) return Math.round(sec) + "s";
    const m = Math.floor(sec / 60);
    const s = Math.round(sec % 60);
    if (m < 60) return `${m}m ${s}s`;
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m ${s}s`;
  }

  function renderSpeed(timing) {
    if (!timing) {
      speedInfo.textContent = "";
      return;
    }
    if (state.jobStatus === "done" || state.jobStatus === "cancelled") {
      speedInfo.textContent = t("timing.done", formatDuration(timing.elapsed_seconds || 0), timing.avg_seconds || 0);
    } else {
      speedInfo.textContent = t(
        "timing.speed",
        timing.avg_seconds || 0,
        timing.genes_per_minute || 0,
        formatDuration(timing.eta_seconds || 0)
      );
    }
  }

  async function loadSummary(jobId) {
    try {
      const resp = await fetch(`/api/summary/${jobId}`);
      if (!resp.ok) return;
      renderSummary(await resp.json());
    } catch (e) {
      /* ignore */
    }
  }

  function renderSummary(s) {
    summaryBody.innerHTML = "";
    if (!s || !s.total) {
      summaryEmpty.hidden = false;
      summaryText.textContent = "";
      exportSummaryBtn.disabled = true;
      return;
    }
    summaryEmpty.hidden = true;
    exportSummaryBtn.disabled = false;
    summaryText.textContent = t(
      "summary.loaded",
      (s.pfam || []).length,
      (s.panther || []).length,
      (s.unannotated || []).length,
      (s.failed_genes || []).length
    );
    const addRow = (kind, g) => {
      const tr = document.createElement("tr");
      const cells = [kind, g.accession || "", g.name || "", String(g.count || 0), (g.genes || []).join(", ")];
      cells.forEach((c, i) => {
        const td = document.createElement("td");
        if (i === 1) td.className = "mono";
        td.textContent = c;
        tr.appendChild(td);
      });
      summaryBody.appendChild(tr);
    };
    (s.pfam || []).forEach((g) => addRow("Pfam", g));
    (s.panther || []).forEach((g) => addRow("PANTHER", g));
  }

  async function exportSummary() {
    if (!state.jobId) return;
    try {
      await postDownload("/api/export/summary/excel", { job_id: state.jobId }, "summary.xlsx");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function loadKnowledge() {
    if (!state.jobId) return;
    knowledgeBtn.disabled = true;
    knowledgeStatus.textContent = "…";
    try {
      const resp = await fetch(`/api/knowledge/${state.jobId}?limit=20`);
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "failed");
      renderKnowledge(data);
    } catch (err) {
      knowledgeStatus.textContent = "error: " + err.message;
    }
    knowledgeBtn.disabled = false;
  }

  function renderKnowledge(data) {
    const rows = data.rows || [];
    knowledgeBody.innerHTML = "";
    for (const r of rows) {
      const tr = document.createElement("tr");
      const domains = (r.domains || []).map((d) => `${d.id || ""} ${d.name || ""} (${d.type || ""})`).join("; ");
      const funcs = (r.domains || []).map((d) => d.description || "").filter(Boolean).join(" ");
      const refs = (r.refs || [])
        .map((x) => `${x.year || ""} ${x.title || ""}${x.pmid ? " (PMID:" + x.pmid + ")" : ""}`)
        .join("; ");
      const ncbi = r.ncbi ? `${r.ncbi.gene_id || ""} ${r.ncbi.description || ""}` : "";
      const cells = [
        r.gene_id || "",
        r.uniprot || "",
        r.protein_name || "",
        domains,
        (funcs || r.function || "").slice(0, 400),
        refs,
        ncbi,
      ];
      cells.forEach((c, i) => {
        const td = document.createElement("td");
        if (i === 0 || i === 1) td.className = "mono";
        td.textContent = c;
        tr.appendChild(td);
      });
      knowledgeBody.appendChild(tr);
    }
    knowledgeEmpty.hidden = rows.length > 0;
    exportKnowledgeBtn.disabled = rows.length === 0;
    knowledgeSummary.hidden = !data.summary;
    knowledgeSummary.textContent = data.summary || "";
    knowledgeStatus.textContent =
      t("knowledge.loaded", data.processed || rows.length, data.total || rows.length) +
      (data.truncated ? " (truncated)" : "");
  }

  async function exportKnowledge() {
    if (!state.jobId) return;
    try {
      await postDownload("/api/export/knowledge/text", { job_id: state.jobId, limit: 20 }, "knowledge.txt");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function downloadReport() {
    if (!state.jobId) return;
    try {
      const resp = await fetch(`/api/report/${state.jobId}`);
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const blob = await resp.blob();
      const name = filenameFromResponse(resp, "report.txt");
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function resetResultsPanels() {
    summaryBody.innerHTML = "";
    summaryText.textContent = "";
    summaryEmpty.hidden = false;
    exportSummaryBtn.disabled = true;
    knowledgeBody.innerHTML = "";
    knowledgeSummary.hidden = true;
    knowledgeSummary.textContent = "";
    knowledgeStatus.textContent = "";
    knowledgeEmpty.hidden = false;
    knowledgeBtn.disabled = true;
    exportKnowledgeBtn.disabled = true;
    reportBtn.disabled = true;
    speedInfo.textContent = "";
  }

  // ---------------- 事件绑定 ----------------
  submitBtn.addEventListener("click", submitLookup);
  reportBtn.addEventListener("click", downloadReport);
  exportSummaryBtn.addEventListener("click", exportSummary);
  knowledgeBtn.addEventListener("click", loadKnowledge);
  exportKnowledgeBtn.addEventListener("click", exportKnowledge);
  langToggle.addEventListener("click", () => setLang(LANG === "zh" ? "en" : "zh"));
  pauseBtn.addEventListener("click", pauseJob);
  resumeBtn.addEventListener("click", () => resumeJob(state.jobId));
  cancelBtn.addEventListener("click", cancelJob);

  speciesToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    if (speciesPanelOpen) closeSpeciesPanel();
    else openSpeciesPanel();
  });
  document.addEventListener("click", (e) => {
    if (!speciesPanelOpen) return;
    const path = typeof e.composedPath === "function" ? e.composedPath() : [];
    if (path.includes(speciesCombo) || speciesCombo.contains(e.target)) return;
    closeSpeciesPanel();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && speciesPanelOpen) closeSpeciesPanel();
  });
  speciesSearch.addEventListener("input", () => {
    clearTimeout(speciesSearchTimer);
    const q = speciesSearch.value.trim();
    speciesSearchTimer = setTimeout(() => {
      if (speciesState.currentDivision) loadSpecies(speciesState.currentDivision, q);
    }, 250);
  });

  selectAll.addEventListener("change", () => {
    const filtered = getFiltered();
    if (selectAll.checked) filtered.forEach((r) => state.selected.add(r.gene_id));
    else filtered.forEach((r) => state.selected.delete(r.gene_id));
    renderTable();
  });

  document.querySelectorAll(".th-sort").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.sort;
      if (state.sortCol === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      else {
        state.sortCol = col;
        state.sortDir = "asc";
      }
      document.querySelectorAll(".th-sort").forEach((t) => t.classList.remove("asc", "desc"));
      th.classList.add(state.sortDir);
      state.page = 1;
      renderTable();
    });
  });

  globalSearch.addEventListener("input", () => {
    state.globalQuery = globalSearch.value;
    state.page = 1;
    renderTable();
  });
  pfamFilter.addEventListener("change", () => {
    state.pfamQuery = pfamFilter.value;
    state.page = 1;
    renderTable();
  });
  pantherFilter.addEventListener("change", () => {
    state.pantherQuery = pantherFilter.value;
    state.page = 1;
    renderTable();
  });

  interproSearch.addEventListener("input", renderInterproTable);
  exportExcelBtn.addEventListener("click", exportExcel);
  exportProteinBtn.addEventListener("click", () => exportFasta("protein"));
  exportCdsBtn.addEventListener("click", () => exportFasta("cds"));
  interproBtn.addEventListener("click", submitInterPro);
  exportInterproBtn.addEventListener("click", exportInterpro);

  dropzone.addEventListener("click", () => fileInput.click());
  browseBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.click();
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    handleFiles(e.dataTransfer.files);
  });
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    handleFiles(fileInput.files);
    fileInput.value = "";
  });

  // ---------------- 初始化 ----------------
  applyLang();
  resetResultsPanels();
  renderTable();
  updateButtons();
  updateJobControls(null);
  loadDivisions();
  loadJobs();
})();
