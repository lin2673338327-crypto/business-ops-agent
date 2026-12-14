/* ============================================================
   示例箱包周度运营周报 · 前端交互
   与后端约定的 SSE 事件：start / log / step / delta / completed / error
   ============================================================ */
(() => {
  const CHANNELS = ["天猫旗舰店", "抖音自播", "京东自营", "跨境独立站", "售后与退换"];
  const state = {
    startDate: null, endDate: null, periodMode: "this",
    channels: new Set(CHANNELS), busy: false,
    current: null, tab: "pretty", streamText: "",
  };

  const $ = (id) => document.getElementById(id);
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };

  const toast = (msg) => {
    const t = $("toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2600);
  };

  // ---------------- 统计周期
  function computePeriod(mode) {
    const today = new Date(); today.setHours(0, 0, 0, 0);
    let end;
    if (mode === "this") {
      end = addDays(today, -1);
    } else {
      const dow = (today.getDay() + 6) % 7;  // 周一=0
      const thisMonday = addDays(today, -dow);
      end = addDays(thisMonday, -1);
    }
    const start = addDays(end, -6);
    state.startDate = iso(start); state.endDate = iso(end);
    $("startDate").value = state.startDate; $("endDate").value = state.endDate;
    const wow = mode === "this" ? "本周（最近完整 7 天）" : "上周（同一批 SKU 的上周数据）";
    $("periodNote").textContent = `${wow} · 共 7 天`;
  }
  $("periodSeg").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-mode]"); if (!btn) return;
    state.periodMode = btn.dataset.mode;
    [...$("periodSeg").children].forEach((b) => b.classList.toggle("active", b === btn));
    computePeriod(state.periodMode);
  });
  ["startDate", "endDate"].forEach((id) => $(id).addEventListener("change", () => {
    state.startDate = $("startDate").value; state.endDate = $("endDate").value;
    const days = (new Date(state.endDate) - new Date(state.startDate)) / 86400000 + 1;
    $("periodNote").textContent = `自定义周期 · 共 ${days} 天` + (days === 7 ? "" : "（需为 7 天）");
  }));

  // ---------------- 渠道
  CHANNELS.forEach((c) => {
    const el = document.createElement("button");
    el.className = "tag on"; el.textContent = c; el.dataset.ch = c;
    el.addEventListener("click", () => {
      el.classList.toggle("on");
      el.classList.contains("on") ? state.channels.add(c) : state.channels.delete(c);
    });
    $("channelTags").appendChild(el);
  });

  // ---------------- 示例
  $("focusExamples").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-text]"); if (!b) return;
    $("focusNote").value = b.dataset.text;
  });

  // ---------------- 日志
  const logClass = (t) => t.includes("[HTTP") ? "l-http" : t.includes("[Storage]") ? "l-store"
    : t.toLowerCase().includes("error") ? "l-err" : "l-sdk";
  function appendLog(text) {
    const box = $("logs");
    const div = document.createElement("div");
    div.className = logClass(text); div.textContent = text;
    box.appendChild(div);
    if (box.scrollHeight - box.scrollTop < box.clientHeight + 120) box.scrollTop = box.scrollHeight;
  }
  $("btnToggleLogs").addEventListener("click", () => {
    const open = $("logs").classList.toggle("open");
    $("btnToggleLogs").textContent = open ? "收起后台调用日志 ▴" : "查看后台调用日志 ▾";
  });

  // ---------------- 进度条
  const ORDER = ["fetch_data", "load_skill", "pi_analyze", "save_files"];
  function resetSteps() {
    ORDER.forEach((k) => {
      const el = document.querySelector(`.step[data-key="${k}"]`);
      el.className = "step";
      $(`desc-${k}`).textContent = { fetch_data: "调用业务数据接口", load_skill: "初始化 Pi SDK 会话",
        pi_analyze: "按模板逐段生成", save_files: "自动归档到 reports/" }[k];
    });
  }
  function stepStatus(key, status, message) {
    const el = document.querySelector(`.step[data-key="${key}"]`); if (!el) return;
    if (status === "done" || status === "running" || status === "error") el.className = "step " + status;
    if (message) $(`desc-${key}`).textContent = message;
  }
  function failCurrentStep(msg) {
    const running = document.querySelector(".step.running");
    if (running) { running.className = "step error"; $(`desc-${running.dataset.key}`).textContent = msg.slice(0, 60); }
  }

  // ---------------- 渲染
  function renderReport(md) {
    return window.marked ? marked.parse(md) : `<pre>${md.replace(/[<>&]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c]))}</pre>`;
  }
  function setTab(tab) {
    state.tab = tab;
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    paintReader();
  }
  function paintReader() {
    const r = $("reader");
    if (!state.current || !state.current.markdown) return;
    if (state.tab === "raw") {
      r.innerHTML = `<pre class="raw">${state.current.markdown.replace(/[<>&]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c]))}</pre>`;
      return;
    }
    const brief = state.current.brief;
    if (brief && brief.ok) {
      r.innerHTML = `<div class="md-body">${renderReport(brief.conclusion + "\n\n" + brief.suggestion)}</div>`;
      return;
    }
    // 抽取失败时退回完整版，避免给出残缺内容
    r.innerHTML = `<div class="md-body">${renderReport(state.current.markdown)}</div>`;
  }
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));

  // 只使用当前周报大盘表，缺失指标不推算。
  function showMetrics(md) {
    const container = $("metrics");
    container.replaceChildren();
    const lines = md.replaceAll("**","").split("\n");
    const start = lines.findIndex(line => /^##\s*二/.test(line));
    const values = new Map();
    for (const line of start < 0 ? [] : lines.slice(start+1)) {
      if (/^#{2,3}\s/.test(line) && values.size) break;
      if (!line.trim().startsWith("|")) continue;
      const [key,val,,change] = line.trim().slice(1).split("|").map(x=>x.trim());
      if (!val || !change) continue;
      if (/^GMV/.test(key)) {
        values.set("本周成交额",val);
        values.set("成交额环比",change.split("/")[0].trim());
      }
      if (key==="毛利率" || key==="退货率") values.set(key,val);
    }
    for (const [label,value] of values) {
      const card=document.createElement("div"), title=document.createElement("span"), num=document.createElement("strong");
      title.textContent=label; num.textContent=value;
      if (label==="成交额环比") num.className=value.startsWith("+")?"up":value.startsWith("-")?"down":"";
      card.append(title,num); container.append(card);
    }
    container.hidden = !values.size;
  }

  function showReport(info) {
    showMetrics(info.markdown);
    $("reader").scrollTop=0;
    state.current = info;
    const badgeCls = info.trigger.includes("周五定时") && !info.trigger.includes("模拟") ? "cron"
      : info.trigger.includes("模拟") ? "sim" : "manual";
    $("currentFile").title = info.filename || "周报";
    const period = (info.filename || "").match(/^\d{4}-W\d+/)?.[0] || "";
    $("currentFile").textContent = period + " 经营周报 ";
    const badge = document.createElement("span");
    badge.className = "badge " + badgeCls;
    badge.textContent = info.trigger || "手动生成";
    $("currentFile").append(badge);
    $("btnPreview").href = info.preview_url || "#";
    $("btnDownload").href = info.download_url || "#";
    paintReader();
  }

  function clearReportArea() {
    $("metrics").hidden = true;
    state.current = null;
    $("currentFile").textContent = "正在生成…";
    $("reader").innerHTML = `<pre class="raw" id="liveRaw"></pre>`;
  }
  function appendLive(text) {
    const el = $("liveRaw");
    if (!el) return;
    state.streamText += text;
    el.textContent = state.streamText;
    const reader = $("reader");
    reader.scrollTop = reader.scrollHeight;
  }

  // ---------------- 复制
  $("btnCopy").addEventListener("click", async () => {
    if (!state.current?.markdown) return toast("还没有可复制的周报");
    try { await navigator.clipboard.writeText(state.current.markdown); toast("已复制全文，可直接粘贴到飞书"); }
    catch { toast("复制失败，请切到「Markdown 原文」手动选择复制"); }
  });

  // ---------------- 历史
  async function loadHistory() {
    try {
      const res = await fetch("/api/reports"); const data = await res.json();
      const list = $("historyList");
      $("historyCount").textContent = `${data.count} 份`;
      if (!data.count) {
        list.textContent = "暂无历史报告。当前示例使用合成数据。";
        if (!state.current && !state.busy) {
          const sample = await fetch("/static/example.md");
          if (!sample.ok) return;
          const markdown = await sample.text();
          if (!state.current && !state.busy) showReport({
            filename:"2026-W48_demo.md", markdown, trigger:"合成示例",
            preview_url:"/static/example.html",download_url:"/static/example.md"
          });
        }
        return;
      }
      list.innerHTML = data.items.map((it) => {
        const cls = it.trigger.includes("周五定时") ? "cron" : it.trigger.includes("模拟") ? "sim" : "manual";
        const label = it.trigger === "模拟周五定时" ? "模拟定时" : it.trigger;
        return `<div class="hist-item">
          <div class="hist-top"><span class="hist-title">${it.week} · 示例箱包周报</span>
            <span class="badge ${cls}">${label}</span></div>
          <div class="hist-meta">${it.generated_at} · ${it.start_date}~${it.end_date}</div>
          <div class="hist-actions">
            <button class="mini-btn" data-act="view" data-file="${encodeURIComponent(it.md_file)}">查看</button>
            <a class="mini-btn" href="${it.preview_url}" target="_blank">HTML 预览</a>
            <a class="mini-btn" href="${it.download_url}">下载 MD</a>
          </div></div>`;
      }).join("");
      list.querySelectorAll('[data-act="view"]').forEach((b) => b.addEventListener("click", () => viewReport(decodeURIComponent(b.dataset.file))));
      if (!state.current) {
        const latest = data.items[0];
        if (latest && !state.busy) viewReport(latest.md_file, true);
      }
    } catch (e) { console.warn(e); }
  }
  async function viewReport(file, silent) {
    try {
      const res = await fetch(`/api/reports/${encodeURIComponent(file)}/content`);
      if (!res.ok) throw new Error("加载失败");
      const data = await res.json();
      const it = data.meta || {};
      showReport({
        filename: file, markdown: data.markdown, brief: data.brief, trigger: it.trigger || "已归档",
        preview_url: `/api/reports/${encodeURIComponent(file)}/preview`,
        download_url: `/api/reports/${encodeURIComponent(file)}/download`,
      });
      if (!silent) $("reader").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { silent || toast("读取周报失败"); }
  }

  // ---------------- 调度状态
  async function loadStatus() {
    try {
      const res = await fetch("/api/scheduler/status"); const s = await res.json();
      const nxt = s.next_run_time ? s.next_run_time.split(" ")[0] : s.fallback_next.slice(0, 10);
      const hm = s.next_run_time ? s.next_run_time.split(" ")[1].slice(0, 5) : "17:00";
      $("statusText").textContent = `定时任务已就绪 · 下次自动运行：${nxt} ${hm}（周五）`;
      $("logHint").textContent = s.last_run
        ? `最近一次：${s.last_run.generated_at} · ${s.last_run.trigger} · ${s.last_run.elapsed_s}s`
        : "本期尚未执行过自动任务";
    } catch { $("statusText").textContent = "定时任务状态读取失败"; }
  }

  // ---------------- SSE 消费
  let importId = null, epoch = 0;
  const sheet = $("sheetFile"), note = $("sheetNote"), fields = $("sheetMap");
  function invalidate() {
    epoch++; importId = null;
    if (sheet.files.length) note.textContent = "请重新核对映射并预览";
  }
  for (const id of ["startDate","endDate","sheetMap"]) $(id).addEventListener("change", invalidate);
  $("periodSeg").addEventListener("click", invalidate);
  $("sheetClear").onclick = () => {
    sheet.value = ""; invalidate(); fields.replaceChildren();
    note.textContent = "已使用原业务接口"; $("sheetCheck").hidden = true;
    $("sheetTitle").textContent = "导入 Excel / CSV（可选）";
  };
  async function previewSheet(check) {
    invalidate();
    const version = epoch;
    const file = sheet.files[0];
    if (!file) return $("sheetClear").click();
    if (!check) {
      fields.replaceChildren(); $("sheetCheck").hidden = true;
      $("sheetTitle").textContent = "表格待核对";
    }
    const data = new FormData();
    data.append("file",file); data.append("start",state.startDate); data.append("end",state.endDate);
    if (check) data.append("mapping",JSON.stringify(Object.fromEntries(
      [...fields.querySelectorAll("select")].filter(s=>s.value).map(s=>[s.name,s.value]))));
    note.textContent = "正在读取表格…";
    try {
      const res = await fetch("/api/import/preview",{method:"POST",body:data});
      const info = await res.json();
      if (epoch !== version) return;
      if (!res.ok) throw new Error(typeof info.detail === "string" ? info.detail : "请检查日期和文件格式");
      if (!check) {
        const more = document.createElement("details");
        const summary = document.createElement("summary"); summary.textContent = "其他字段映射"; more.append(summary);
        for (const [key,label] of Object.entries(info.fields)) {
          const item = document.createElement("label"), select = document.createElement("select");
          const required = info.required.includes(key);
          item.textContent = label + (required?" *":""); select.name = key;
          select.add(new Option(required?"请选择":"不导入",""));
          for (const h of info.headers) select.add(new Option(h,h));
          select.value = info.mapping[key] || "";
          item.append(select); (required?fields:more).append(item);
        }
        fields.append(more); $("sheetCheck").hidden = false;
        note.textContent = "已读取 "+info.count+" 行，请确认列名。";
      } else {
        importId = info.import_id;
        $("sheetTitle").textContent = "已选表格 · "+ info.count+" 个商品";
        note.textContent = info.sample.join("、")+" 等 "+info.count+" 个商品。本周 ¥"+info.current.toLocaleString("zh-CN")+"，上周 ¥"+info.previous.toLocaleString("zh-CN")+"。"+info.gaps+" 行缺转化率或退货率。点击手动生成使用此表，30 分钟内有效。";
      }
    } catch (e) { if (version===epoch) note.textContent=e.message; }
  }
  sheet.onchange = () => previewSheet(false);
  $("sheetCheck").onclick = () => previewSheet(true);

  async function runPipeline(mode) {
    if (mode === "manual" && sheet.files.length && !importId) {
      sheet.closest("details").open=true;
      return toast("请先确认表格映射并预览，或恢复业务接口");
    }
    if (state.busy) return toast("正在生成中，请稍候…");
    if (!state.startDate || !state.endDate) return toast("请先选择统计周期");
    const days = (new Date(state.endDate) - new Date(state.startDate)) / 86400000 + 1;
    if (days !== 7) return toast("统计周期需要是连续 7 天");

    state.busy = true; state.streamText = "";
    $("btnGenerate").disabled = true; $("btnSimulate").disabled = true;
    $("bannerAlert").classList.remove("show");
    resetSteps(); $("logs").innerHTML = "";
    clearReportArea();
    appendLog(`[UI] 触发模式=${mode === "cron_simulated" ? "一键模拟周五 17:00 定时" : "手动生成"} · 周期 ${state.startDate} ~ ${state.endDate}`);

    const body = mode === "cron_simulated"
      ? { trigger_mode: "cron_simulated" }
      : { start_date: state.startDate, end_date: state.endDate, channels: [...state.channels],
          import_id: importId, focus_note: $("focusNote").value.trim(), trigger_mode: "manual" };

    try {
      const res = await fetch("/api/reports/generate", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!res.ok || !res.body) throw new Error(`接口返回 ${res.status}`);

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
          const evLine = chunk.split("\n").find((l) => l.startsWith("event: "));
          const dataLine = chunk.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
          if (!evLine) continue;
          handleEvent(evLine.slice(7).trim(), dataLine ? JSON.parse(dataLine) : {});
        }
      }
    } catch (err) {
      appendLog(`[UI][Error] ${err.message}`);
      failCurrentStep(err.message);
      $("bannerAlert").textContent = `生成失败：${err.message}。可展开「查看后台调用日志」查看细节，或稍后重试。`;
      $("bannerAlert").classList.add("show");
      if (!state.current) {
        $("reader").innerHTML = `<div class="empty-state"><div class="glyph">⚠️</div><h3>本次生成没有完成</h3>
          <p>${err.message}。请稍后重试，或把后台日志截图反馈给技术同学。</p></div>`;
        $("currentFile").textContent = "当前未选择周报";
      }
    } finally {
      state.busy = false;
      $("btnGenerate").disabled = false; $("btnSimulate").disabled = false;
      loadStatus(); loadHistory();
    }
  }

  function handleEvent(name, data) {
    if (name === "start") {
      appendLog(`[UI] 流水线启动：${data.message}`);
    } else if (name === "log") {
      appendLog(data.text);
    } else if (name === "step") {
      stepStatus(data.key, data.status, data.message);
    } else if (name === "delta") {
      appendLive(data.text);
    } else if (name === "completed") {
      ORDER.forEach((k) => stepStatus(k, "done"));
      stepStatus("save_files", "done", "核心数字核对通过 · 已保存 .md / .html");
      appendLog(`[UI] 完成 · 耗时 ${data.elapsed_s}s · ${data.filename}`);
      showReport({
        filename: data.filename, markdown: data.markdown, brief: data.brief, trigger: data.trigger,
        preview_url: data.preview_url, download_url: data.download_url,
      });
      toast(`周报已生成（${data.elapsed_s}s），可直接复制发飞书`);
      loadHistory();
    } else if (name === "error") {
      $("currentFile").textContent = "未归档 · 生成失败";
      $("reader").textContent = data.message;
      appendLog(`[UI][Error] ${data.message}`);
      failCurrentStep(data.message);
      $("bannerAlert").textContent = `生成失败：${data.message}`;
      $("bannerAlert").classList.add("show");
    }
  }

  $("btnGenerate").addEventListener("click", () => runPipeline("manual"));
  $("btnSimulate").addEventListener("click", () => runPipeline("cron_simulated"));

  // ---------------- 启动
  computePeriod("this");
  loadStatus();
  loadHistory();
  setInterval(loadStatus, 60000);
})();
