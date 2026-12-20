'use strict';

const $ = (id) => document.getElementById(id);
const statusNames = { pending: '待确认', confirmed: '确认需修改', ignored: '已忽略' };
const modeNames = { rules: '规则核对', ai: '规则＋本地 AI', ai_partial: 'AI 部分完成', ai_error: 'AI 未完成 · 规则结果', cancelled: '已停止 · 规则结果' };
const state = { token: '', projects: [], config: {}, project: null, selected: null, job: null, timer: null,
  uploading: false, busy: false, loading: false, finalizing: null, nameMode: 'create', document: null, highlight: '', noteDirty: false,
  epoch: 0, detectEpoch: 0, connectionEpoch: 0, filters: { search: '', status: 'all', origin: 'all' } };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function safeStorage(action, key, value) {
  try { return action === 'get' ? localStorage.getItem(key) : action === 'remove' ? localStorage.removeItem(key) : localStorage.setItem(key, value); }
  catch { return null; }
}

async function api(path, body) {
  const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 45000);
  try {
    const options = body === undefined ? { cache: 'no-store' } : {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-App-Token': state.token }, body: JSON.stringify(body),
    };
    const response = await fetch(path, { ...options, signal: controller.signal });
    const text = await response.text();
    let result;
    try { result = JSON.parse(text); }
    catch { throw new Error('服务没有返回有效结果，请确认工作台仍在运行。'); }
    if (!response.ok) { const error = new Error(result.error || `请求失败（${response.status}）`); error.status = response.status; throw error; }
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('连接超时，请确认工作台仍在运行。操作可能已保存，请重新载入材料组确认结果。');
    throw error;
  } finally { clearTimeout(timeout); }
}

function notify(message, kind = 'success', timeout = 6000) {
  const node = document.createElement('div');
  node.className = `toast ${kind}`;
  if (kind === 'error') node.setAttribute('role', 'alert');
  const text = document.createElement('span'); text.textContent = message;
  const close = document.createElement('button'); close.type = 'button'; close.textContent = '×'; close.setAttribute('aria-label', '关闭提示');
  close.addEventListener('click', () => node.remove()); node.append(text, close); $('toast-region').append(node);
  setTimeout(() => node.remove(), timeout);
}

async function action(fn, button) {
  if (button) button.disabled = true;
  try { return await fn(); }
  catch (error) { notify(error.message || '操作失败，请重试。', 'error', 10000); }
  finally { if (button && button.isConnected) button.disabled = false; updateControls(); }
}

async function exclusive(fn) {
  if (state.busy || state.uploading || state.loading || state.finalizing) return;
  state.busy = true; updateControls();
  try { return await fn(); }
  finally { state.busy = false; updateControls(); }
}

function humanSize(bytes) { return bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`; }
function dateLabel(iso) { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' }); }
function mayLeave() { return !state.noteDirty || confirm('这条复核备注尚未保存。继续切换会放弃未保存的内容，是否继续？'); }
function running() { return state.job?.status === 'running'; }

async function refreshProjects() {
  const data = await api('/api/state'); state.token = data.token; state.projects = data.projects; state.config = data.config;
  $('version').textContent = `v${data.version}`; renderProjects();
}

async function boot() {
  $('boot-error').hidden = true;
  try {
    await refreshProjects();
    const previous = safeStorage('get', 'tongju.selectedProject');
    const id = state.projects.find((p) => p.id === previous)?.id || state.projects[0]?.id;
    if (id) await loadProject(id, true); else renderWorkspace();
    detectConnection(false).catch(() => {});
  } catch (error) {
    $('welcome').hidden = true; $('project-workspace').hidden = true; $('boot-error').hidden = false;
    $('boot-error-text').textContent = `${error.message} 请运行“启动同据”脚本后重新连接。`;
  }
}

function renderProjects() {
  $('project-count').textContent = state.projects.length;
  const list = $('project-list'); list.replaceChildren();
  if (!state.projects.length) { const p = document.createElement('p'); p.className = 'nav-empty'; p.textContent = '还没有材料组。新建一组，或打开示例开始体验。'; list.append(p); return; }
  for (const p of state.projects) {
    const button = document.createElement('button'); button.type = 'button';
    button.className = `project-nav-item${p.id === state.project?.id ? ' active' : ''}`;
    if (p.id === state.project?.id) button.setAttribute('aria-current', 'page');
    button.title = p.name; button.setAttribute('aria-label', p.name);
    button.innerHTML = `<svg class="project-nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h10l4 4v12H5zM14 4v5h5M8 13h8M8 16h5"/></svg><span class="project-nav-copy"><span class="project-nav-title">${esc(p.name)}</span><span class="project-nav-meta"><span>${p.count} 份材料</span><span>${p.pending ? `<i class="pending-dot"></i>${p.pending} 待确认` : esc(dateLabel(p.updated))}</span></span></span>`;
    button.disabled = state.uploading || state.busy || state.loading || !!state.finalizing;
    button.addEventListener('click', () => action(() => loadProject(p.id)));
    list.append(button);
  }
}

function stopPolling() { clearTimeout(state.timer); state.timer = null; }

async function loadProject(id, force = false) {
  if (!force && !mayLeave()) return;
  const epoch = ++state.epoch;
  state.loading = true; updateControls();
  try {
    const p = await api(`/api/project?id=${encodeURIComponent(id)}`);
    if (epoch !== state.epoch) return;
    stopPolling(); state.project = p; state.selected = null; state.noteDirty = false;
    state.job = p.active_job || null;
    safeStorage('set', 'tongju.selectedProject', id);
    $('search-findings').value = ''; $('status-filter').value = 'all'; $('origin-filter').value = 'all';
    state.filters = { search: '', status: 'all', origin: 'all' };
    renderWorkspace(); renderProjects();
    if (running()) schedulePoll();
  } finally {
    if (epoch === state.epoch) { state.loading = false; updateControls(); }
  }
}

function renderWorkspace() {
  const p = state.project;
  $('welcome').hidden = !!p; $('project-workspace').hidden = !p;
  $('breadcrumb-project').textContent = p?.name || '材料核对';
  if (!p) return;
  $('project-title').textContent = p.name;
  $('project-subtitle').textContent = `${p.documents.length} 份材料 · 更新于 ${new Date(p.updated).toLocaleString('zh-CN', { hour12: false })}`;
  $('document-count').textContent = `${p.documents.length} 份`;
  const materials = $('materials-panel');
  if (materials.dataset.project !== p.id) { materials.open = !p.analysis; materials.dataset.project = p.id; }
  materials.classList.toggle('has-documents', p.documents.length > 0);
  renderDocuments(); renderAnalysisSummary(); renderResults(); renderJob(); updateControls();
  for (const fmt of ['html', 'csv', 'json']) $('export-' + fmt).href = `/api/export?id=${encodeURIComponent(p.id)}&format=${fmt}`;
}

function updateControls() {
  const switching = state.uploading || state.busy || state.loading || !!state.finalizing;
  const unavailable = running() || switching;
  $('project-workspace').setAttribute('aria-busy', String(switching));
  const enough = state.project?.documents.length >= 2;
  $('run-rules').disabled = unavailable || !enough;
  $('run-ai').disabled = unavailable || !enough;
  $('add-files').disabled = unavailable || (state.project?.documents.length ?? 0) >= 12;
  $('rename-project').disabled = unavailable;
  $('new-project').disabled = switching;
  $('load-demo').disabled = switching;
  $('welcome-new').disabled = switching;
  $('welcome-demo').disabled = switching;
  $('drop-zone').setAttribute('aria-disabled', String(unavailable || (state.project?.documents.length ?? 0) >= 12));
  const exportDisabled = !state.project?.analysis || unavailable;
  $('export-menu').dataset.disabled = String(exportDisabled);
  $('export-menu').querySelector('summary').setAttribute('aria-disabled', String(exportDisabled));
  $('export-menu').querySelector('summary').tabIndex = exportDisabled ? -1 : 0;
  if (exportDisabled) $('export-menu').open = false;
  $('export-menu').querySelectorAll('a').forEach((link) => { link.tabIndex = exportDisabled ? -1 : 0; });
  document.querySelectorAll('.remove-document').forEach((button) => { button.disabled = unavailable; });
  document.querySelectorAll('#finding-detail button, #review-note').forEach((node) => { node.disabled = unavailable; });
  document.querySelectorAll('.project-nav-item, .finding-item').forEach((button) => { button.disabled = switching; });
  for (const id of ['search-findings', 'status-filter', 'origin-filter']) $(id).disabled = switching;
  const deleteButton = $('delete-project'); if (deleteButton) deleteButton.disabled = unavailable;
}

function renderDocuments() {
  const list = $('documents'); list.replaceChildren();
  for (const doc of state.project.documents) {
    const card = document.createElement('div'); card.className = 'document-card';
    card.innerHTML = `<span class="document-type ${esc(doc.format.toLowerCase())}" aria-hidden="true">${esc(doc.format)}</span><button class="document-card-main" type="button" title="${esc(doc.name)} · 查看解析原文"><span class="document-name">${esc(doc.name)}</span><span class="document-meta">${humanSize(doc.size)} · ${doc.blocks.length} 段文字${doc.warnings?.length ? ' · 有读取说明' : ''}</span></button><button class="icon-button remove-document" type="button" aria-label="移除 ${esc(doc.name)}" title="移除文件">×</button>`;
    card.querySelector('.document-card-main').addEventListener('click', () => openDocument(doc.id));
    card.querySelector('.remove-document').addEventListener('click', () => action(() => exclusive(async () => {
      if (!confirm(`从这组材料中移除“${doc.name}”？本组核对结果将清空，原文件不受影响。`)) return;
      if (!mayLeave()) return;
      state.project = await api('/api/remove', { id: state.project.id, document_id: doc.id });
      state.selected = null; state.noteDirty = false; renderWorkspace(); await refreshProjects();
    })));
    list.append(card);
  }
}

function renderAnalysisSummary() {
  const p = state.project, a = p.analysis, panel = $('analysis-summary');
  panel.hidden = !a;
  $('analysis-prompt').textContent = p.documents.length < 2 ? '添加至少两份材料后开始' : a ? '已核对，可重新运行' : '材料已就绪';
  $('analysis-description').textContent = 'AI在本机提取自然语言事实，所有线索均需人工复核。';
  if (!a) return;
  const parserWarnings = p.documents.flatMap((d) => (d.warnings || []).map((w) => `${d.name}：${w}`));
  const warnings = [...(a.warnings || []), ...parserWarnings];
  const metrics = a.metrics;
  const failedBatches = (metrics?.batches || []).map((b, i) => ({ ...b, number: i + 1 })).filter((b) => b.status !== 'parsed');
  const batchDetails = failedBatches.map((b) => {
    const ids = new Set(b.block_ids || []), locations = p.documents.flatMap((d) => d.blocks.filter((block) => ids.has(block.id)).map((block) => `${d.name} · ${block.location}`));
    const reason = b.status === 'invalid_json' ? '返回内容无法解析为有效事实列表' : '模型返回结构无效';
    return `<li>第 ${b.number} 组未完成：${esc(reason)}。涉及 ${esc(locations.slice(0, 3).join('；'))}${locations.length > 3 ? `等 ${locations.length} 段` : ''}。</li>`;
  }).join('');
  panel.innerHTML = `<div class="summary-line"><span class="summary-mode ${['ai_error', 'ai_partial', 'cancelled'].includes(a.mode) ? 'partial' : ''}">${esc(modeNames[a.mode] || a.mode)}</span><span class="summary-facts">${p.facts.length} 条事实 · 规则 ${a.rule_facts ?? 0} / AI ${a.ai_facts ?? 0} · ${esc(a.seconds)} 秒</span><details><summary class="summary-link">检查范围${warnings.length ? ` · ${warnings.length} 条说明` : ''}</summary><div><p>${esc(a.coverage || '只核对已提取字段，不能代替全文审阅。')}</p><p>规则提取 ${a.rule_facts ?? 0} 条事实，AI 新增 ${a.ai_facts ?? 0} 条。</p>${metrics ? `<p>AI 完成 ${esc(metrics.calls)} 次请求，处理 ${esc(metrics.processed_blocks ?? '—')} 段，跳过 ${esc(metrics.skipped_blocks ?? 0)} 段，失败 ${esc(metrics.failed_batches ?? 0)} 组，丢弃 ${esc(metrics.rejected ?? 0)} 条无效输出。</p>` : ''}${warnings.length ? `<ul class="summary-warnings">${warnings.map((w) => `<li>${esc(w)}</li>`).join('')}</ul>` : ''}${batchDetails ? `<ul class="summary-warnings">${batchDetails}</ul>` : ''}</div></details>${a.model ? `<span class="summary-model">${esc(a.model)}</span>` : ''}</div>`;
}

function filteredFindings() {
  const q = $('search-findings').value.trim().toLocaleLowerCase();
  return (state.project?.findings || []).filter((f) => {
    if ($('status-filter').value !== 'all' && f.status !== $('status-filter').value) return false;
    if ($('origin-filter').value !== 'all' && f.origin !== $('origin-filter').value) return false;
    return !q || [f.key, f.title, f.note, ...f.evidence.flatMap((e) => [e.document_name, e.quote, e.value])].join(' ').toLocaleLowerCase().includes(q);
  });
}

function renderResults() {
  const p = state.project, list = $('findings-list'), findings = filteredFindings();
  const total = p.findings.length, reviewed = p.findings.filter((f) => f.status !== 'pending').length;
  $('result-count').textContent = p.analysis ? `${total} 项差异` : '尚未核对';
  $('review-progress').textContent = total ? `已复核 ${reviewed} / ${total}` : '';
  $('result-empty').hidden = findings.length > 0;
  $('result-workbench').hidden = findings.length === 0;
  if (!findings.length) {
    if (!p.analysis) {
      $('result-empty-title').textContent = '还没有核对结果';
      $('result-empty-copy').textContent = '导入至少两份材料，选择一种核对方式。';
    } else if (total) {
      $('result-empty-title').textContent = '没有符合筛选条件的差异';
      $('result-empty-copy').textContent = '尝试更换状态、来源，或清空搜索文字。';
    } else {
      $('result-empty-title').textContent = '已提取字段中，未发现不同取值';
      $('result-empty-copy').textContent = '这不代表所有内容均一致。请查看检查范围；规则未覆盖的自然语言可使用本地 AI 补充。';
    }
    list.replaceChildren(); return;
  }
  if (!findings.some((f) => f.id === state.selected)) state.selected = findings[0].id;
  list.replaceChildren();
  for (const finding of findings) {
    const button = document.createElement('button'); button.type = 'button';
    button.className = `finding-item${finding.id === state.selected ? ' selected' : ''}`;
    button.setAttribute('aria-pressed', String(finding.id === state.selected));
    const equivalentGroups = new Map();
    for (const e of finding.evidence) {
      const identity = e.normalized ? JSON.stringify([e.normalized.kind, e.normalized.value]) : JSON.stringify(['raw', e.value]);
      if (!equivalentGroups.has(identity)) equivalentGroups.set(identity, new Set());
      equivalentGroups.get(identity).add(e.value);
    }
    const values = [...equivalentGroups.values()].map((forms) => [...forms].join(' / '));
    button.innerHTML = `<div class="finding-item-top"><span class="finding-item-title">${esc(finding.key)}</span><span class="review-status ${esc(finding.status)}">${esc(statusNames[finding.status])}</span></div><div class="finding-values">${values.slice(0, 3).map((v) => `<span title="${esc(v)}">${esc(v)}</span>`).join('<i>≠</i>')}${values.length > 3 ? '<i>…</i>' : ''}</div><div class="finding-item-meta"><span>${new Set(finding.evidence.map((e) => e.document_id)).size} 份材料 · ${finding.evidence.length} 处证据</span><span class="${finding.origin === 'spark' ? 'origin-ai' : ''}">${finding.origin === 'spark' ? 'AI 提取' : '规则提取'}</span></div>`;
    button.addEventListener('click', () => {
      if (finding.id === state.selected) return;
      if (!mayLeave()) return;
      state.selected = finding.id; state.noteDirty = false; renderResults();
    }); list.append(button);
  }
  renderDetail();
  keepSelectedFindingVisible();
}

function keepSelectedFindingVisible() {
  const list = $('findings-list'), selected = list.querySelector('.selected');
  if (!selected || !list.offsetParent || list.scrollHeight <= list.clientHeight) return;
  const bounds = list.getBoundingClientRect(), item = selected.getBoundingClientRect();
  if (item.top < bounds.top) list.scrollTop -= bounds.top - item.top;
  else if (item.bottom > bounds.bottom) list.scrollTop += item.bottom - bounds.bottom;
}

function highlight(text, part) {
  const index = part ? text.indexOf(part) : -1;
  return index < 0 ? esc(text) : esc(text.slice(0, index)) + '<mark>' + esc(part) + '</mark>' + esc(text.slice(index + part.length));
}

function renderDetail() {
  const finding = state.project.findings.find((f) => f.id === state.selected);
  const detail = $('finding-detail');
  if (!finding) { detail.replaceChildren(); return; }
  const origin = finding.origin === 'spark' ? 'AI 参与事实提取 · 程序比较' : '规则提取 · 程序比较';
  detail.innerHTML = `<div class="detail-header"><h3>${esc(finding.title)}</h3><span class="review-status ${esc(finding.status)}">${esc(statusNames[finding.status])}</span></div><p class="detail-origin">${esc(origin)}</p><p class="detail-explanation">${esc(finding.explanation)}</p><div class="evidence-title"><span>核对以下原文证据</span><span>原文件未修改</span></div><div class="evidence-stack">${finding.evidence.map((e, i) => `<section class="evidence-card"><div class="evidence-meta"><div><span class="evidence-file">${esc(e.document_name)}</span><span class="evidence-location">${esc(e.location)}</span></div><span class="evidence-value">${esc(e.value)}</span></div><blockquote class="evidence-quote">${highlight(e.quote, e.value)}</blockquote><div class="evidence-source"><span>${e.origin === 'spark' ? 'AI 提取 · 引用已校验' : '明确字段提取'}</span><button class="text-button open-source" type="button" data-evidence="${i}">查看原文</button></div></section>`).join('')}</div><section class="review-panel"><label for="review-note">复核备注</label><textarea id="review-note" maxlength="2000" placeholder="例如：通知为修订版，需将方案日期统一到11月16日。">${esc(finding.note || '')}</textarea><div class="review-actions"><button class="button primary" id="confirm-finding" type="button">确认需修改</button><button class="button" id="ignore-finding" type="button">忽略这项差异</button><button class="button" id="save-note" type="button">保存备注</button><button class="text-button reset-review" id="reset-finding" type="button">恢复待确认</button></div><div class="save-state" id="review-save-state" role="status">${finding.reviewed_at ? '复核结果已保存在本机' : ''}</div></section>`;
  if (detail.dataset.findingId !== finding.id && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    detail.getAnimations().forEach(animation => animation.cancel());
    detail.animate([{ opacity: 0.75 }, { opacity: 1 }], { duration: 140, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' });
  }
  detail.dataset.findingId = finding.id;
  detail.querySelectorAll('.open-source').forEach((button) => button.addEventListener('click', () => {
    const e = finding.evidence[Number(button.dataset.evidence)]; openDocument(e.document_id, e.block_id, e.value);
  }));
  $('review-note').addEventListener('input', () => { state.noteDirty = $('review-note').value !== (finding.note || ''); $('review-save-state').textContent = state.noteDirty ? '有未保存的备注' : ''; });
  $('confirm-finding').addEventListener('click', () => saveReview('confirmed'));
  $('ignore-finding').addEventListener('click', () => saveReview('ignored'));
  $('reset-finding').addEventListener('click', () => saveReview('pending'));
  $('save-note').addEventListener('click', () => saveReview(finding.status));
  updateControls();
}

async function saveReview(status) {
  const finding = state.project.findings.find((f) => f.id === state.selected);
  if (!finding || running() || state.busy || state.uploading || state.loading || state.finalizing) return;
  const note = $('review-note').value;
  state.busy = true; updateControls();
  await action(async () => {
    state.project = await api('/api/review', { id: state.project.id, finding_id: finding.id, status, note });
    state.noteDirty = false; renderWorkspace(); await refreshProjects(); notify('复核结果已保存。');
  });
  state.busy = false; updateControls();
}

function openDocument(documentId, blockId = '', value = '') {
  const doc = state.project?.documents.find((d) => d.id === documentId);
  if (!doc) { notify('原文已不在当前材料组中，请重新核对。', 'error'); return; }
  state.document = doc; state.highlight = blockId; state.highlightValue = value;
  $('document-dialog-title').textContent = doc.name;
  $('document-dialog-description').textContent = `${doc.blocks.length} 段解析文字 · ${humanSize(doc.size)} · SHA-256 ${doc.sha256.slice(0, 16)}…`;
  $('document-warnings').replaceChildren(...(doc.warnings || []).map((w) => { const p = document.createElement('p'); p.textContent = w; return p; }));
  if (doc.coverage) {
    const coverage = document.createElement('p');
    coverage.textContent = `解析覆盖：${doc.coverage.parsed_blocks ?? doc.blocks.length} 段、${doc.coverage.parsed_chars ?? '—'} 字。跳过修订 ${doc.coverage.skipped_revision_blocks ?? 0} 处、文本框 ${doc.coverage.skipped_textboxes ?? 0} 个、公式 ${doc.coverage.skipped_formula_cells ?? 0} 格、错误值 ${doc.coverage.skipped_error_cells ?? 0} 格。`;
    $('document-warnings').prepend(coverage);
  }
  $('search-blocks').value = ''; renderBlocks(); $('document-dialog').showModal();
  if (blockId) requestAnimationFrame(() => $('document-blocks').querySelector('.highlighted')?.scrollIntoView({ block: 'center' }));
}

function renderBlocks() {
  const target = $('document-blocks'), q = $('search-blocks').value.trim().toLocaleLowerCase();
  target.replaceChildren();
  const blocks = (state.document?.blocks || []).filter((b) => !q || b.text.toLocaleLowerCase().includes(q));
  for (const block of blocks) {
    const node = document.createElement('div'); node.className = `source-block${state.highlight === block.id ? ' highlighted' : ''}`;
    node.innerHTML = `<span class="source-location">${esc(block.location)}</span><div class="source-text">${highlight(block.text, state.highlight === block.id ? state.highlightValue : '')}</div>`;
    target.append(node);
  }
  if (!blocks.length) { const div = document.createElement('div'); div.className = 'source-empty'; div.textContent = '没有找到匹配文字。'; target.append(div); }
}

function chooseFiles() {
  if (!state.project || running() || state.uploading || state.busy || state.loading || state.finalizing || state.project.documents.length >= 12) return;
  $('file-input').click();
}

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader(); reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(new Error('无法读取文件，请确认文件仍可访问。')); reader.readAsDataURL(file);
  });
}

async function uploadFiles(fileList) {
  if (!state.project || running() || state.uploading || state.busy || state.loading || state.finalizing) return;
  const files = [...fileList]; if (!files.length || !mayLeave()) return;
  state.uploading = true; state.noteDirty = false; updateControls();
  $('upload-status').hidden = false;
  const pid = state.project.id, failed = []; let success = 0;
  for (let i = 0; i < files.length; i++) {
    const file = files[i]; $('upload-status').textContent = `正在导入 ${i + 1}/${files.length}：${file.name}`;
    try {
      if (!/\.(docx|xlsx|txt|md)$/i.test(file.name)) throw new Error('格式不支持，请使用 DOCX、XLSX、TXT 或 MD');
      if (file.size === 0) throw new Error('文件为空');
      if (file.size > 12 * 1024 * 1024) throw new Error('超过单文件12 MB限制');
      if (state.project.documents.length >= 12) throw new Error('每组最多12份材料');
      state.project = await api('/api/upload', { id: pid, name: file.name, data: await readBase64(file) });
      state.selected = null; success++; renderWorkspace();
    } catch (error) { failed.push(`${file.name}：${error.message}`); }
  }
  state.uploading = false; $('file-input').value = ''; $('upload-status').hidden = true;
  renderWorkspace(); await action(refreshProjects); updateControls();
  if (success) notify(`已导入 ${success} 份材料。${state.project.documents.length >= 2 ? '现在可以开始核对。' : '再添加一份材料即可核对。'}`);
  if (failed.length) notify(`有 ${failed.length} 份未导入：${failed.join('；')}`, 'error', 16000);
}

function showNameDialog(mode) {
  if (state.busy || state.uploading || state.loading || state.finalizing || !mayLeave()) return;
  state.nameMode = mode;
  $('name-dialog-title').textContent = mode === 'rename' ? '重命名材料组' : '新建材料组';
  $('save-name').textContent = mode === 'rename' ? '保存名称' : '创建材料组';
  $('project-name-input').value = mode === 'rename' ? state.project.name : '';
  $('name-dialog').showModal(); requestAnimationFrame(() => $('project-name-input').focus());
}

async function createDemo() {
  if (state.busy || state.uploading || state.loading || state.finalizing || !mayLeave()) return;
  state.busy = true; updateControls();
  await action(async () => {
    const p = await api('/api/demo', {}); await refreshProjects(); await loadProject(p.id, true);
    notify('已载入自建示例材料。点击“规则核对”体验完整流程。');
  }); state.busy = false; updateControls();
}

async function startAnalysis(useAi) {
  if (running() || state.busy || state.uploading || state.loading || state.finalizing || !mayLeave()) return;
  state.busy = true; updateControls();
  await action(async () => {
    const job = await api('/api/analyze', { id: state.project.id, use_ai: useAi });
    state.job = job; state.noteDirty = false; renderJob(); schedulePoll();
  }); state.busy = false; updateControls();
}

function renderJob() {
  const job = state.job; $('job-panel').hidden = !running();
  if (!job) return;
  $('job-message').textContent = job.message;
  $('job-progress').value = job.progress || 0;
  $('cancel-job').disabled = !!job.cancelRequested;
  $('cancel-job').textContent = job.cancelRequested ? '正在停止…' : '停止核对';
  $('job-explanation').textContent = job.cancelRequested ? '停止请求已发出。正在执行的本地推理返回后结束；已完成的规则结果会保留。' : '材料仅发送到你配置的本机模型服务。请保持工作台服务运行。';
  updateControls();
}

function schedulePoll(delay = 700) { stopPolling(); state.timer = setTimeout(pollJob, delay); }
async function pollJob() {
  const job = state.job; if (!job || job.status !== 'running') return;
  try {
    const next = await api(`/api/job?id=${encodeURIComponent(job.id)}`);
    if (state.job?.id !== job.id) return;
    state.job = { ...next, cancelRequested: job.cancelRequested };
    if (next.status !== 'running') state.finalizing = job.id;
    renderJob();
    if (next.status === 'running') schedulePoll();
    else {
      const currentId = state.project?.id;
      if (currentId === next.project_id) {
        const p = await api(`/api/project?id=${encodeURIComponent(currentId)}`);
        if (state.project?.id === currentId) { state.project = p; state.noteDirty = false; renderWorkspace(); }
      }
      await refreshProjects(); notify(next.message, next.status === 'failed' ? 'error' : next.status === 'partial' || next.status === 'cancelled' ? 'warning' : 'success');
    }
  } catch (error) {
    if (state.job?.id !== job.id) return;
    if (error.status === 400) {
      try {
        const p = await api(`/api/project?id=${encodeURIComponent(job.project_id)}`);
        if (state.job?.id !== job.id) return;
        state.job = p.active_job || null;
        if (state.project?.id === p.id) { state.project = p; state.noteDirty = false; renderWorkspace(); }
        if (running()) { schedulePoll(); return; }
        notify('上次任务已不在运行，可能因工作台服务重启而中断。已保留保存的结果，请重新核对。', 'warning', 10000);
        return;
      } catch { /* Retry when the server is still reconnecting. */ }
    }
    $('job-message').textContent = '连接暂时中断，正在重试';
    $('job-explanation').textContent = '请确认工作台服务仍在运行。任务状态恢复后会自动更新。';
    schedulePoll(3500);
  } finally {
    if (state.finalizing === job.id) { state.finalizing = null; updateControls(); }
  }
}

async function detectConnection(dialog = true) {
  const endpoint = dialog ? $('model-endpoint').value.trim() : state.config.endpoint;
  if (!endpoint) return;
  const epoch = dialog ? ++state.detectEpoch : ++state.connectionEpoch;
  const current = () => dialog ? epoch === state.detectEpoch && endpoint === $('model-endpoint').value.trim()
    : epoch === state.connectionEpoch && endpoint === state.config.endpoint;
  if (dialog) { $('detect-model').disabled = true; $('model-detect-status').textContent = '正在检测…'; }
  else { $('model-dot').classList.remove('connected'); $('model-brief').textContent = '正在检测模型连接…'; }
  try {
    const data = await api('/api/model-status', { endpoint });
    if (!current()) return data;
    if (endpoint === state.config.endpoint) {
      $('model-dot').classList.toggle('connected', data.available);
      $('model-brief').textContent = data.available ? '本地模型已连接' : '本地模型未连接';
    }
    if (dialog) {
      $('model-detect-status').textContent = data.message;
      $('available-models').replaceChildren(...data.models.map((model) => { const o = document.createElement('option'); o.value = model; return o; }));
      if (data.models.length && !data.models.includes($('model-name').value)) $('model-name').value = data.models[0];
    }
    return data;
  } catch (error) {
    if (!current()) return;
    if (dialog) $('model-detect-status').textContent = error.message;
    if (endpoint === state.config.endpoint) { $('model-dot').classList.remove('connected'); $('model-brief').textContent = '模型连接未检测'; }
  } finally { if (dialog && epoch === state.detectEpoch) $('detect-model').disabled = false; }
}

function bind() {
  window.addEventListener('resize', keepSelectedFindingVisible);
  const appearance = { dark: safeStorage('get', 'tongju.theme') === 'dark',
    collapsed: safeStorage('get', 'tongju.sidebarCollapsed') === 'true' };
  function applyAppearance() {
    const { dark, collapsed } = appearance;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    $('theme-label').textContent = dark ? '浅色外观' : '深色外观';
    $('toggle-theme').setAttribute('aria-label', dark ? '切换浅色外观' : '切换深色外观');
    $('toggle-theme').title = dark ? '切换浅色外观' : '切换深色外观';
    $('app-shell').classList.toggle('collapsed', collapsed);
    $('collapse-sidebar').setAttribute('aria-expanded', String(!collapsed));
    $('collapse-sidebar').setAttribute('aria-label', collapsed ? '展开侧边栏' : '收起侧边栏');
    $('collapse-sidebar').title = collapsed ? '展开侧边栏' : '收起侧边栏';
  }
  applyAppearance();
  $('collapse-sidebar').addEventListener('click', () => {
    appearance.collapsed = !appearance.collapsed;
    safeStorage('set', 'tongju.sidebarCollapsed', String(appearance.collapsed));
    applyAppearance();
  });
  $('toggle-theme').addEventListener('click', () => {
    appearance.dark = !appearance.dark;
    safeStorage('set', 'tongju.theme', appearance.dark ? 'dark' : 'light');
    applyAppearance();
  });
  $('new-project').addEventListener('click', () => showNameDialog('create'));
  $('welcome-new').addEventListener('click', () => showNameDialog('create'));
  $('rename-project').addEventListener('click', () => showNameDialog('rename'));
  $('load-demo').addEventListener('click', createDemo); $('welcome-demo').addEventListener('click', createDemo);
  $('retry-boot').addEventListener('click', boot);
  $('name-form').addEventListener('submit', (event) => {
    event.preventDefault(); action(() => exclusive(async () => {
      const body = { name: $('project-name-input').value.trim() };
      if (!body.name) return;
      if (state.nameMode === 'rename') body.id = state.project.id;
      const p = await api(state.nameMode === 'rename' ? '/api/rename' : '/api/create', body);
      $('name-dialog').close(); await refreshProjects(); await loadProject(p.id, true);
    }), $('save-name'));
  });
  $('add-files').addEventListener('click', () => { $('materials-panel').open = true; chooseFiles(); }); $('drop-zone').addEventListener('click', chooseFiles);
  $('drop-zone').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); chooseFiles(); } });
  $('file-input').addEventListener('change', (event) => uploadFiles(event.target.files));
  const zone = $('drop-zone');
  ['dragenter', 'dragover'].forEach((event) => zone.addEventListener(event, (e) => { e.preventDefault(); if (zone.getAttribute('aria-disabled') !== 'true') zone.classList.add('dragging'); }));
  ['dragleave', 'drop'].forEach((event) => zone.addEventListener(event, (e) => { e.preventDefault(); zone.classList.remove('dragging'); }));
  zone.addEventListener('drop', (event) => uploadFiles(event.dataTransfer.files));
  window.addEventListener('dragover', (event) => event.preventDefault());
  window.addEventListener('drop', (event) => event.preventDefault());
  $('run-rules').addEventListener('click', () => startAnalysis(false)); $('run-ai').addEventListener('click', () => startAnalysis(true));
  $('cancel-job').addEventListener('click', () => action(async () => {
    const job = state.job;
    if (!job || job.status !== 'running') return;
    await api('/api/cancel', { job_id: job.id });
    if (state.job?.id === job.id) { state.job.cancelRequested = true; renderJob(); }
  }));
  for (const id of ['search-findings', 'status-filter', 'origin-filter']) $(id).addEventListener(id === 'search-findings' ? 'input' : 'change', () => {
    if (!mayLeave()) {
      $('search-findings').value = state.filters.search; $('status-filter').value = state.filters.status; $('origin-filter').value = state.filters.origin;
      return;
    }
    state.filters = { search: $('search-findings').value, status: $('status-filter').value, origin: $('origin-filter').value };
    state.noteDirty = false; renderResults();
  });
  $('search-blocks').addEventListener('input', renderBlocks);
  $('open-settings').addEventListener('click', () => {
    state.detectEpoch++;
    $('model-endpoint').value = state.config.endpoint || 'http://127.0.0.1:8088/v1';
    $('model-name').value = state.config.model || 'Spark-X2.5-4B';
    $('available-models').replaceChildren(); $('detect-model').disabled = false;
    $('model-detect-status').textContent = '点击检测连接，读取已加载模型。'; $('settings-dialog').showModal();
  });
  $('model-endpoint').addEventListener('input', () => {
    state.detectEpoch++; $('detect-model').disabled = false; $('available-models').replaceChildren();
    $('model-detect-status').textContent = '地址已修改，请重新检测。';
  });
  $('detect-model').addEventListener('click', () => detectConnection(true));
  $('settings-form').addEventListener('submit', (event) => {
    event.preventDefault(); action(async () => {
      state.config = await api('/api/config', { endpoint: $('model-endpoint').value.trim(), model: $('model-name').value.trim() });
      $('settings-dialog').close(); notify('本地模型设置已保存。'); await detectConnection(false);
    }, $('save-settings'));
  });
  document.querySelectorAll('.close-dialog').forEach((button) => button.addEventListener('click', () => button.closest('dialog').close()));
  document.querySelectorAll('dialog').forEach((dialog) => dialog.addEventListener('click', (event) => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close(); } }));
  document.addEventListener('click', (event) => { if (!$('export-menu').contains(event.target)) $('export-menu').open = false; });
  $('export-menu').querySelector('summary').addEventListener('click', (event) => { if ($('export-menu').dataset.disabled === 'true') event.preventDefault(); });
  $('export-menu').querySelectorAll('a').forEach((link) => link.addEventListener('click', (event) => {
    if ($('export-menu').dataset.disabled === 'true' || state.noteDirty && !confirm('备注尚未保存，导出报告只包含已保存的内容。是否继续导出？')) event.preventDefault();
  }));
  window.addEventListener('beforeunload', (event) => { if (state.noteDirty || state.uploading) { event.preventDefault(); event.returnValue = ''; } });
  const deletion = document.createElement('button'); deletion.id = 'delete-project'; deletion.className = 'text-button danger-text'; deletion.type = 'button'; deletion.textContent = '删除这组材料';
  // Deletion is intentionally placed away from import and review actions.
  $('project-workspace').querySelector('.workspace-footer').append(document.createElement('br'), deletion);
  deletion.addEventListener('click', () => action(() => exclusive(async () => {
    if (!state.project || running() || !mayLeave()) return;
    if (!confirm(`删除“${state.project.name}”及其保存在同据中的正文、核对结果和备注？电脑上的原文件不会删除。`)) return;
    await api('/api/delete', { id: state.project.id }); stopPolling(); state.project = null; state.job = null; state.noteDirty = false;
    safeStorage('remove', 'tongju.selectedProject'); await refreshProjects();
    if (state.projects.length) await loadProject(state.projects[0].id, true); else renderWorkspace();
    notify('这组材料已删除，原文件不受影响。');
  })));
}

bind(); boot();
