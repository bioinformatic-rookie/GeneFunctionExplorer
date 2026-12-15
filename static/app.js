/* ===========================================================================
   GeneFunctionExplorer —— 前端逻辑（原生 JavaScript，无构建链）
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
  };

  const speciesState = {
    divisions: [],
    currentDivision: null,
    query: "",
  };
  const speciesCache = new Map();
  let speciesSearchTimer = null;

  // ---------------- DOM 引用 ----------------
  const $ = (id) => document.getElementById(id);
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
        const t = token.trim();
        if (t && !seen.has(t)) {
          seen.add(t);
          out.push(t);
        }
      }
    }
    return out;
  }

  function formatJobTime(ts) {
    if (!ts || ts.length !== 12) return ts || "";
    return `${ts.slice(0, 4)}-${ts.slice(4, 6)}-${ts.slice(6, 8)} ${ts.slice(8, 10)}:${ts.slice(10, 12)}`;
  }

  // 从响应头解析服务端指定的文件名（任务提交时间）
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
  }

  function setSpeciesFoot(text) {
    speciesFoot.innerHTML = "";
    const span = document.createElement("span");
    span.textContent = text || "";
    const link = document.createElement("a");
    link.href = "#";
    link.textContent = "手动输入";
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
        renderSpeciesMessage("未获取到分类列表");
        setSpeciesFoot("可手动输入物种名");
        return;
      }
      if (speciesPanelOpen && !speciesState.currentDivision) {
        selectDivision(speciesState.divisions[0].name);
      }
    } catch (err) {
      renderSpeciesMessage("分类列表加载失败：" + err.message);
      setSpeciesFoot("可手动输入物种名");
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
      renderSpeciesList(speciesCache.get(key), division, speciesState.query);
      return;
    }
    speciesList.innerHTML = `<div class="species-empty">加载中…</div>`;
    speciesFoot.innerHTML = "";
    try {
      const params = new URLSearchParams({ division, limit: "300" });
      if (q) params.set("q", q);
      const resp = await fetch("/api/species?" + params.toString());
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "加载失败");
      speciesCache.set(key, data);
      renderSpeciesList(data, division, speciesState.query);
    } catch (err) {
      renderSpeciesMessage("加载失败：" + err.message);
      setSpeciesFoot("可手动输入物种名");
    }
  }

  function renderSpeciesList(data, division, q) {
    const items = (data && data.items) || [];
    const total = (data && data.total) || 0;
    speciesList.innerHTML = "";
    if (!items.length) {
      renderSpeciesMessage(q ? "没有匹配的物种" : "该分类下没有物种");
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
    setSpeciesFoot(`共 ${total} 个物种${total > shown ? `，显示前 ${shown} 个` : ""}`);
  }

  function selectSpecies(item) {
    const name = item.name || "";
    const label = item.display_name && item.display_name !== name ? `${item.display_name}（${name}）` : name;
    setSpeciesValue(name, label);
    closeSpeciesPanel();
  }

  function manualSpeciesInput() {
    const val = window.prompt(
      "请输入 Ensembl 物种名，例如 homo_sapiens / triticum_dicoccoides：",
      "homo_sapiens"
    );
    if (val && val.trim()) {
      const name = val.trim();
      setSpeciesValue(name, name);
      closeSpeciesPanel();
    }
  }

  function openSpeciesPanel() {
    speciesPanel.hidden = false;
    speciesPanelOpen = true;
    speciesToggle.setAttribute("aria-expanded", "true");
    speciesSearch.focus();
    if (!speciesState.divisions.length) {
      loadDivisions();
    } else if (!speciesState.currentDivision) {
      selectDivision(speciesState.divisions[0].name);
    } else {
      loadSpecies(speciesState.currentDivision, speciesSearch.value.trim());
    }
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

  // ---------------- 结果表格渲染 ----------------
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
    interproBtn.title = hasProtein
      ? "勾选基因后提交结构域验证"
      : "需先勾选「获取 Protein/CDS 序列」并重新提交，然后勾选基因";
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
      `共 <b>${total}</b> 个基因，成功 <span class="ok-num">${success}</span>，` +
      `失败 <span class="fail-num">${failed}</span>`;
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
      cb.title = r.error ? "该基因处理失败" : "";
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
    if (noData) {
      emptyStateText.textContent = "暂无结果。请先输入基因 ID 并提交。";
    } else if (noMatch) {
      emptyStateText.textContent = "没有匹配当前筛选条件的结果。";
    }

    updateSelectAll();
    renderPagination(filtered.length, totalPages);
  }

  function renderPagination(total, totalPages) {
    pagination.innerHTML = "";
    if (total === 0) return;

    const info = document.createElement("span");
    info.className = "page-info";
    info.textContent = `第 ${state.page} / ${totalPages} 页 · 共 ${total} 条`;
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
        const t = part.trim();
        if (t && t !== "-") pfamSet.add(t);
      }
      for (const part of String(r.panther || "").split("; ")) {
        const t = part.trim();
        if (t && t !== "-") pantherSet.add(t);
      }
    }
    fillSelect(pfamFilter, pfamSet, "Pfam：全部");
    fillSelect(pantherFilter, pantherSet, "PANTHER：全部");
  }

  function fillSelect(selectEl, values, allLabel) {
    const current = selectEl.value;
    selectEl.innerHTML = "";
    const all = document.createElement("option");
    all.value = "";
    all.textContent = allLabel;
    selectEl.appendChild(all);
    for (const v of Array.from(values).sort()) {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      selectEl.appendChild(opt);
    }
    selectEl.value = current;
  }

  // ---------------- 提交与进度轮询 ----------------
  async function submitLookup() {
    const species = speciesHidden.value.trim();
    const genes = parseGenes(genesInput.value);
    const fetchSeq = fetchSeqBox.checked;

    if (!species) {
      showStatus("请先选择基因组版本", "err");
      speciesToggle.focus();
      return;
    }
    if (genes.length === 0) {
      showStatus("请输入基因 ID", "err");
      genesInput.focus();
      return;
    }

    setSubmitting(true);
    state.fetchSequences = fetchSeq;
    showStatus(`已提交 ${genes.length} 个基因，处理中…`, "warn");
    try {
      const resp = await fetch("/api/lookup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ species, genes, fetch_sequences: fetchSeq }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "提交失败");
      state.jobId = data.job_id;
      state.timestamp = data.timestamp || "";
      if (state.timestamp) jobTime.textContent = "任务时间：" + formatJobTime(state.timestamp);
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
        showStatus("轮询进度失败：" + err.message, "err");
        setSubmitting(false);
        return;
      }
      if (data.status === "done") {
        state.results = data.results || [];
        state.timestamp = data.timestamp || state.timestamp;
        if (state.timestamp) jobTime.textContent = "任务时间：" + formatJobTime(state.timestamp);
        state.selected.clear();
        state.page = 1;
        state.sortCol = null;
        state.sortDir = "asc";
        populateFilters();
        renderStats();
        renderTable();
        updateButtons();
        const failed = data.stats.failed;
        showStatus(
          `完成：共 ${data.stats.total} 个基因，成功 ${data.stats.success}，失败 ${failed}`,
          failed > 0 ? "warn" : "ok"
        );
        setSubmitting(false);
        return;
      }
      showStatus(`处理中… 已处理 ${data.done} / ${data.total}`, "warn");
      await sleep(800);
    }
  }

  // ---------------- 导出 ----------------
  async function exportExcel() {
    const ids = getFiltered().map((r) => r.gene_id);
    if (!ids.length) return toast("没有可导出的行", "warn");
    try {
      await postDownload("/api/export/excel", { job_id: state.jobId, gene_ids: ids }, "annotation.xlsx");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function exportFasta(type) {
    const ids = getExportIds();
    if (!ids.length) return toast("没有可导出的基因", "warn");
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

  // ---------------- InterPro 结构域验证 ----------------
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
      return toast("请先在结果表中勾选基因，再提交结构域验证", "warn");
    }
    const email = interproEmail.value.trim();
    if (!validEmailClient(email)) {
      interproEmail.focus();
      return toast("请填写有效邮箱（不能用 example.com 等测试域名，EBI 会拒绝）", "warn");
    }

    state.interproRows = [];
    state.interproSource = "";
    renderInterproTable();
    interproProgress.innerHTML = `<div class="progress-text">正在获取 Ensembl 预计算注释…</div>`;

    // 1) 秒级预览：Ensembl 预计算结构域（InterProScan 排队时先展示，避免干等）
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
          interproProgress.innerHTML = `<div class="notice info">已显示 Ensembl 预计算结构域（秒级）。InterProScan 正在排队，完成后会自动替换为验证结果。</div>`;
        }
      }
    } catch (e) {
      /* 预览失败不影响正式提交 */
    }

    // 2) 正式提交 InterProScan
    try {
      const resp = await fetch("/api/interpro/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: state.jobId, gene_ids: sel, email }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "提交失败");

      if (data.mode === "ensembl") {
        if (!state.interproRows.length) state.interproRows = data.rows || [];
        state.interproSource = "ensembl";
        renderInterproTable();
        interproProgress.innerHTML = `<div class="notice warn">⚠ ${escapeHtml(
          data.message || "InterProScan 暂不可用，已回退为 Ensembl 预计算结构域注释"
        )}</div>`;
        return;
      }
      await pollInterproJobs(data.jobs || []);
    } catch (err) {
      // 保留已展示的 Ensembl 预览
      if (state.interproRows.length) {
        interproProgress.innerHTML = `<div class="notice warn">InterProScan 提交失败：${escapeHtml(
          err.message
        )}。已保留 Ensembl 预计算注释。</div>`;
      } else {
        interproProgress.innerHTML = `<div class="notice err">提交失败：${escapeHtml(err.message)}</div>`;
      }
    }
  }

  async function pollInterproJobs(jobs) {
    const statusMap = new Map();
    const submitFailed = [];
    const iprscanRows = [];
    for (const j of jobs) {
      if (j.interpro_job_id) {
        statusMap.set(j.interpro_job_id, {
          gene_id: j.gene_id,
          transcript_id: j.transcript_id,
          status: "queued",
          error: "",
        });
      } else {
        submitFailed.push(j);
      }
    }

    renderInterproProgress(statusMap, submitFailed);

    for (;;) {
      const pending = [...statusMap.entries()].filter(
        ([, info]) => info.status !== "done" && info.status !== "failed"
      );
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
      interproProgress.innerHTML = `<div class="notice info">✅ InterProScan 验证完成，已更新为 InterProScan 结果。</div>`;
    } else if (state.interproRows.length) {
      renderInterproTable();
      interproProgress.innerHTML = `<div class="notice warn">InterProScan 暂未返回结果，当前保留 Ensembl 预计算注释。</div>`;
    } else if (submitFailed.length) {
      const first = submitFailed.find((j) => j.error);
      interproProgress.innerHTML = `<div class="notice err">提交失败：${escapeHtml(
        first ? first.error : "未知错误"
      )}</div>`;
    }
  }

  function renderInterproProgress(statusMap, submitFailed) {
    let done = 0,
      running = 0,
      queued = 0,
      failed = 0;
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
      `<div class="progress-text">排队中 ${queued} · 运行中 ${running} · 完成 ${done} · 失败 ${failed}（共 ${total}）</div>` +
      `<div class="job-chips">`;

    const chip = (info, cls, label) =>
      `<span class="job-chip ${cls}" title="${escapeHtml(info.error || "")}">${escapeHtml(info.gene_id)} · ${label}</span>`;

    for (const info of statusMap.values()) {
      if (info.status === "done") html += chip(info, "done", "完成");
      else if (info.status === "failed") html += chip(info, "failed", "失败");
      else if (info.status === "running") html += chip(info, "running", "运行中");
      else html += chip(info, "queued", "排队中");
    }
    for (const f of submitFailed) {
      html += `<span class="job-chip failed" title="${escapeHtml(f.error)}">${escapeHtml(f.gene_id)} · 提交失败</span>`;
    }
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
        if (key === "gene_id" || key === "transcript_id" || key === "accession" || key === "interpro") {
          td.className = "mono";
        }
        td.textContent = r[key] == null ? "" : String(r[key]);
        tr.appendChild(td);
      }
      interproBody.appendChild(tr);
    }

    interproEmpty.hidden = rows.length > 0;
    exportInterproBtn.disabled = state.interproRows.length === 0;

    const total = state.interproRows.length;
    const genes = new Set(state.interproRows.map((r) => r.gene_id)).size;
    interproSummary.innerHTML = total ? `共 <b>${total}</b> 条结构域记录，涉及 <b>${genes}</b> 个基因` : "";
  }

  async function exportInterpro() {
    if (!state.interproRows.length) return;
    try {
      await postDownload(
        "/api/export/interpro/excel",
        { rows: state.interproRows, job_id: state.jobId },
        "interpro.xlsx"
      );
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
      toast(`已载入文件「${file.name}」，可继续编辑`, "info");
    };
    reader.onerror = () => toast("读取文件失败", "error");
    reader.readAsText(file);
  }

  // ---------------- 事件绑定 ----------------
  submitBtn.addEventListener("click", submitLookup);

  // 物种下拉
  speciesToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    if (speciesPanelOpen) closeSpeciesPanel();
    else openSpeciesPanel();
  });
  document.addEventListener("click", (e) => {
    if (!speciesPanelOpen) return;
    // 用 composedPath 判断，避免点击后节点被重建导致误判为「点击外部」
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

  // 文件上传交互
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

  // 初始渲染
  renderTable();
  updateButtons();
  loadDivisions();
})();
