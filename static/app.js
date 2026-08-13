/* ============================================================
   Data Analytics Automation Platform — app.js
   ============================================================ */
'use strict';

// ── State ─────────────────────────────────────────────────────────────────────
const State = {
  sessionId: null,
  googleCreds: null,      // persisted in sessionStorage
  charts: [],             // array of ChartData from server
  chartInstances: {},     // { chartId: Chart.js instance }
  filename: null,
  rowCount: 0,
  colCount: 0,
};

// ── API helpers ───────────────────────────────────────────────────────────────
const API_BASE = '';   // same-origin

async function apiFetch(path, options = {}) {
  const res = await fetch(API_BASE + path, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.action = data.action || 'Please try again.';
    err.status = res.status;
    throw err;
  }
  return data;
}

// ── Alerts ────────────────────────────────────────────────────────────────────
function showAlert(message, type = 'error', action = '', containerId = 'global-alerts') {
  const container = document.getElementById(containerId);
  if (!container) return;

  const icons = { error: '⚠️', success: '✅', info: 'ℹ️', warning: '⚡' };
  const el = document.createElement('div');
  el.className = `alert alert-${type}`;
  el.innerHTML = `
    <span class="alert-icon">${icons[type] || icons.info}</span>
    <div class="alert-body">
      <strong>${escHtml(message)}</strong>
      ${action ? `<span>${escHtml(action)}</span>` : ''}
    </div>
    <button class="alert-close" aria-label="Dismiss">✕</button>
  `;
  el.querySelector('.alert-close').addEventListener('click', () => el.remove());
  container.appendChild(el);

  // Auto-dismiss success/info after 6 s
  if (type === 'success' || type === 'info') {
    setTimeout(() => el.remove(), 6000);
  }
}

function clearAlerts(containerId = 'global-alerts') {
  const c = document.getElementById(containerId);
  if (c) c.innerHTML = '';
}

// ── Session management ────────────────────────────────────────────────────────
async function ensureSession() {
  // Try to restore from sessionStorage
  const stored = sessionStorage.getItem('daa_session_id');
  if (stored) {
    try {
      await apiFetch(`/api/session/${stored}`);
      State.sessionId = stored;
      return;
    } catch (_) {
      // Session expired on server — create fresh
      sessionStorage.removeItem('daa_session_id');
    }
  }
  const data = await apiFetch('/api/session/create', { method: 'POST' });
  State.sessionId = data.session_id;
  sessionStorage.setItem('daa_session_id', State.sessionId);
}

async function clearSession() {
  if (!State.sessionId) return;
  try {
    await apiFetch(`/api/session/${State.sessionId}`, { method: 'DELETE' });
  } catch (_) { /* ignore */ }
  sessionStorage.removeItem('daa_session_id');
  State.sessionId = null;
  State.charts = [];
  State.chartInstances = {};
  State.filename = null;
  State.rowCount = 0;
  State.colCount = 0;
  // Create a fresh session
  await ensureSession();
  showDashboardEmpty();
  updateStatsBar(null);
  showAlert('Session cleared. You can upload new data.', 'info');
}

// ── File Upload ───────────────────────────────────────────────────────────────
function initDropZone() {
  const zone    = document.getElementById('drop-zone');
  const input   = document.getElementById('file-input');
  const progress = document.getElementById('upload-progress');
  const bar     = document.getElementById('upload-bar');

  if (!zone || !input) return;

  zone.addEventListener('click', () => input.click());
  input.addEventListener('change', e => {
    if (e.target.files[0]) handleFileSelected(e.target.files[0]);
    input.value = '';
  });

  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('drag-over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('drag-over'));
  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('drag-over');
    const file = e.dataTransfer.files[0];
    if (file) handleFileSelected(file);
  });
}

async function handleFileSelected(file) {
  clearAlerts();
  const MAX_MB = 100;
  if (file.size > MAX_MB * 1024 * 1024) {
    showAlert(
      `File too large: ${(file.size / 1024 / 1024).toFixed(1)} MB`,
      'error',
      `Maximum allowed size is ${MAX_MB} MB. Please reduce the file size.`
    );
    return;
  }

  const ext = file.name.split('.').pop().toLowerCase();
  if (!['csv', 'xlsx', 'xls'].includes(ext)) {
    showAlert(
      `Unsupported file type: .${ext}`,
      'error',
      'Please upload a CSV (.csv), Excel 2007+ (.xlsx), or Excel 97-2003 (.xls) file.'
    );
    return;
  }

  // Show progress
  setUploadProgress(true);
  setDropZoneLoading(true);

  const formData = new FormData();
  formData.append('file', file);
  formData.append('session_id', State.sessionId);

  try {
    const res = await fetch('/api/upload/', {
      method: 'POST',
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw Object.assign(new Error(data.error || 'Upload failed'), { action: data.action || '' });
    }
    setUploadProgress(false);
    setDropZoneLoading(false);
    State.filename = data.filename || file.name;
    showPreviewModal(data, file.name);
  } catch (err) {
    setUploadProgress(false);
    setDropZoneLoading(false);
    showAlert(err.message, 'error', err.action || '');
  }
}

function setUploadProgress(show) {
  const el = document.getElementById('upload-progress');
  if (!el) return;
  el.classList.toggle('hidden', !show);
  if (show) animateProgressBar();
}

function setDropZoneLoading(loading) {
  const zone = document.getElementById('drop-zone');
  if (!zone) return;
  const text = zone.querySelector('.drop-text');
  if (text) text.textContent = loading ? 'Processing…' : 'Drop your file here, or click to browse';
}

function animateProgressBar() {
  const bar = document.getElementById('upload-bar');
  if (!bar) return;
  let w = 0;
  const id = setInterval(() => {
    w = Math.min(w + Math.random() * 12, 90);
    bar.style.width = w + '%';
    if (w >= 90) clearInterval(id);
  }, 150);
}

// ── Preview Modal ─────────────────────────────────────────────────────────────
function showPreviewModal(previewData, originalFilename) {
  const modal = document.getElementById('preview-modal');
  if (!modal) return;

  // Populate stats
  document.getElementById('preview-filename').textContent = originalFilename;
  document.getElementById('preview-row-count').textContent = previewData.total_rows.toLocaleString();
  document.getElementById('preview-col-count').textContent = previewData.columns.length;

  // Build table
  const thead = document.getElementById('preview-thead');
  const tbody = document.getElementById('preview-tbody');
  if (!thead || !tbody) return;

  // Header row with column type badges
  const colInfoMap = {};
  (previewData.column_info || []).forEach(ci => { colInfoMap[ci.name] = ci; });

  thead.innerHTML = '<tr>' + previewData.columns.map(col => {
    const info = colInfoMap[col];
    const badge = info ? `<span class="col-badge">${escHtml(info.dtype)}</span>` : '';
    return `<th>${escHtml(col)}${badge}</th>`;
  }).join('') + '</tr>';

  tbody.innerHTML = previewData.rows.map(row =>
    '<tr>' + row.map(v => `<td>${escHtml(v === null || v === undefined ? '' : String(v))}</td>`).join('') + '</tr>'
  ).join('');

  modal.classList.remove('hidden');

  // Store preview data for confirm
  modal._previewData = previewData;
}

function initPreviewModal() {
  const modal    = document.getElementById('preview-modal');
  const btnClose  = document.getElementById('preview-cancel');
  const btnConfirm = document.getElementById('preview-confirm');

  if (!modal) return;

  document.getElementById('preview-modal-close')?.addEventListener('click', () => modal.classList.add('hidden'));
  btnClose?.addEventListener('click', () => modal.classList.add('hidden'));

  btnConfirm?.addEventListener('click', async () => {
    modal.classList.add('hidden');
    await generateDashboard();
  });
}

// ── Dashboard ─────────────────────────────────────────────────────────────────
async function generateDashboard() {
  clearAlerts();
  showDashboardLoading(true);

  try {
    const data = await apiFetch(`/api/dashboard/${State.sessionId}`);
    State.charts = data.charts;
    State.rowCount = data.row_count;
    State.colCount = data.column_count;
    updateStatsBar(data);
    renderCharts(data.charts);
    switchTab('tab-dashboard');
    showAlert(`Dashboard generated with ${data.charts.length} chart(s) from ${data.row_count.toLocaleString()} rows.`, 'success');
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
    showDashboardEmpty();
  } finally {
    showDashboardLoading(false);
  }
}

function showDashboardLoading(show) {
  document.getElementById('dashboard-loading')?.classList.toggle('hidden', !show);
  document.getElementById('charts-grid')?.classList.toggle('hidden', show);
  document.getElementById('dashboard-empty')?.classList.add('hidden');
}

function showDashboardEmpty() {
  document.getElementById('dashboard-empty')?.classList.remove('hidden');
  document.getElementById('charts-grid')?.classList.add('hidden');
  document.getElementById('dashboard-loading')?.classList.add('hidden');
}

function updateStatsBar(data) {
  if (!data) {
    document.getElementById('stat-filename').textContent = '—';
    document.getElementById('stat-rows').textContent = '—';
    document.getElementById('stat-cols').textContent = '—';
    document.getElementById('stat-charts').textContent = '—';
    return;
  }
  document.getElementById('stat-filename').textContent = State.filename || '—';
  document.getElementById('stat-rows').textContent = data.row_count?.toLocaleString() || '—';
  document.getElementById('stat-cols').textContent = data.column_count ?? '—';
  document.getElementById('stat-charts').textContent = data.charts?.length ?? '—';
}

// ── Chart Rendering ───────────────────────────────────────────────────────────
function renderCharts(charts) {
  const grid = document.getElementById('charts-grid');
  if (!grid) return;

  // Destroy old Chart.js instances
  Object.values(State.chartInstances).forEach(c => c.destroy());
  State.chartInstances = {};

  grid.innerHTML = '';
  grid.classList.remove('hidden');
  document.getElementById('dashboard-empty')?.classList.add('hidden');

  charts.forEach(chart => {
    const card = buildChartCard(chart);
    grid.appendChild(card);
    renderSingleChart(chart);
  });
}

function buildChartCard(chart) {
  const card = document.createElement('div');
  card.className = 'chart-card';
  card.id = `card-${chart.chart_id}`;

  const types = ['bar', 'line', 'pie'];
  const controlsHtml = types.map(t => `
    <button class="chart-type-btn ${chart.chart_type === t ? 'active' : ''}"
            data-type="${t}" data-chart-id="${escAttr(chart.chart_id)}"
            aria-label="Switch to ${t} chart">
      ${chartTypeIcon(t)} ${t}
    </button>
  `).join('');

  card.innerHTML = `
    <div class="chart-header">
      <span class="chart-title" title="${escAttr(chart.title)}">${escHtml(chart.title)}</span>
      <div class="chart-controls">${controlsHtml}</div>
    </div>
    <div class="chart-canvas-wrap">
      <canvas id="canvas-${escAttr(chart.chart_id)}" aria-label="${escAttr(chart.title)} chart"></canvas>
    </div>
  `;

  // Attach toggle listeners
  card.querySelectorAll('.chart-type-btn').forEach(btn => {
    btn.addEventListener('click', () => handleChartTypeToggle(btn, chart));
  });

  return card;
}

function renderSingleChart(chart) {
  const canvas = document.getElementById(`canvas-${chart.chart_id}`);
  if (!canvas) return;

  // Destroy previous instance if it exists
  if (State.chartInstances[chart.chart_id]) {
    State.chartInstances[chart.chart_id].destroy();
  }

  const type = chart.chart_type;
  const isPie = type === 'pie' || type === 'doughnut';

  const datasets = chart.datasets.map(ds => ({
    label: ds.label,
    data: ds.data,
    backgroundColor: isPie ? ds.background_colors : (ds.background_colors?.[0] ?? '#4361EE99'),
    borderColor: ds.border_color ?? '#4361EE',
    borderWidth: isPie ? 1 : 2,
    fill: type === 'line' ? false : undefined,
    tension: type === 'line' ? 0.35 : undefined,
    pointRadius: type === 'line' ? 2 : undefined,
  }));

  const config = {
    type: type === 'pie' ? 'pie' : type,
    data: {
      labels: chart.labels,
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 400 },
      plugins: {
        legend: {
          display: isPie || datasets.length > 1,
          labels: { color: '#e0e4f4', font: { size: 11 } },
        },
        tooltip: {
          backgroundColor: '#1a1d2e',
          titleColor: '#4cc9f0',
          bodyColor: '#e0e4f4',
          borderColor: '#2e3250',
          borderWidth: 1,
        },
      },
      scales: isPie ? {} : {
        x: {
          ticks: { color: '#8a90b8', maxRotation: 45, font: { size: 10 } },
          grid: { color: 'rgba(255,255,255,.05)' },
        },
        y: {
          ticks: { color: '#8a90b8', font: { size: 10 } },
          grid: { color: 'rgba(255,255,255,.05)' },
        },
      },
    },
  };

  State.chartInstances[chart.chart_id] = new Chart(canvas, config);
}

async function handleChartTypeToggle(btn, chart) {
  const newType = btn.dataset.type;
  if (newType === chart.chart_type) return;

  try {
    await apiFetch('/api/dashboard/chart-type', {
      method: 'PATCH',
      body: JSON.stringify({
        session_id: State.sessionId,
        chart_id: chart.chart_id,
        chart_type: newType,
      }),
    });

    // Update local state and re-render
    chart.chart_type = newType;

    // Update active button styling
    const card = document.getElementById(`card-${chart.chart_id}`);
    card?.querySelectorAll('.chart-type-btn').forEach(b => {
      b.classList.toggle('active', b.dataset.type === newType);
    });

    renderSingleChart(chart);
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  }
}

function chartTypeIcon(type) {
  return { bar: '📊', line: '📈', pie: '🥧' }[type] || '';
}

// ── Tabs ──────────────────────────────────────────────────────────────────────
function initTabs() {
  document.querySelectorAll('.tab').forEach(tab => {
    tab.addEventListener('click', () => switchTab(tab.id));
  });
}

function switchTab(tabId) {
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.id === tabId));
  const panelId = tabId.replace('tab-', 'panel-');
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === panelId));
}

// ── Google Sheets Integration ─────────────────────────────────────────────────
function initGoogleSheets() {
  // Check if we returned from OAuth
  const params = new URLSearchParams(window.location.search);
  if (params.get('sheets_auth') === 'success') {
    State.sessionId = params.get('session_id') || State.sessionId;
    sessionStorage.setItem('daa_session_id', State.sessionId);
    sessionStorage.setItem('daa_sheets_connected', '1');
    showAlert('Google Sheets connected successfully.', 'success');
    // Clean up URL
    window.history.replaceState({}, '', '/');
    updateSheetsConnectButton(true);
  } else if (sessionStorage.getItem('daa_sheets_connected') === '1') {
    updateSheetsConnectButton(true);
  }

  document.getElementById('btn-sheets-connect')?.addEventListener('click', startGoogleAuth);
  document.getElementById('btn-sheets-import')?.addEventListener('click', importFromSheets);
  document.getElementById('btn-sheets-export')?.addEventListener('click', exportToSheets);
}

function updateSheetsConnectButton(connected) {
  const btn = document.getElementById('btn-sheets-connect');
  if (!btn) return;
  if (connected) {
    btn.textContent = '✅ Connected to Google';
    btn.classList.remove('btn-primary');
    btn.classList.add('btn-success');
  } else {
    btn.textContent = '🔑 Connect Google Sheets';
    btn.classList.remove('btn-success');
    btn.classList.add('btn-primary');
  }
}

async function startGoogleAuth() {
  try {
    const data = await apiFetch(`/api/sheets/oauth/start?session_id=${State.sessionId}`);
    window.location.href = data.auth_url;
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  }
}

async function importFromSheets() {
  const rawId = document.getElementById('sheets-import-id')?.value.trim();
  const range = document.getElementById('sheets-import-range')?.value.trim() || 'A1:ZZZ100001';
  if (!rawId) {
    showAlert('Please enter a Spreadsheet ID or URL.', 'warning', 'Paste the spreadsheet URL or ID from Google Sheets.');
    return;
  }

  clearAlerts();
  const btn = document.getElementById('btn-sheets-import');
  setButtonLoading(btn, true);

  try {
    const data = await apiFetch('/api/sheets/import', {
      method: 'POST',
      body: JSON.stringify({ spreadsheet_id: rawId, range_notation: range, session_id: State.sessionId }),
    });
    State.filename = `sheets:${rawId}`;
    showPreviewModal(data, `Google Sheet: ${rawId}`);
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  } finally {
    setButtonLoading(btn, false);
  }
}

async function exportToSheets() {
  const rawId   = document.getElementById('sheets-export-id')?.value.trim();
  const sheetName = document.getElementById('sheets-export-name')?.value.trim() || 'Dashboard Export';
  if (!rawId) {
    showAlert('Please enter the destination Spreadsheet ID or URL.', 'warning');
    return;
  }
  if (!State.charts.length) {
    showAlert('No dashboard data to export.', 'warning', 'Generate a dashboard first.');
    return;
  }

  clearAlerts();
  const btn = document.getElementById('btn-sheets-export');
  setButtonLoading(btn, true);

  try {
    const data = await apiFetch('/api/sheets/export', {
      method: 'POST',
      body: JSON.stringify({ spreadsheet_id: rawId, sheet_name: sheetName, session_id: State.sessionId }),
    });
    showAlert(data.message, 'success');
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  } finally {
    setButtonLoading(btn, false);
  }
}

// ── AWS S3 Integration ────────────────────────────────────────────────────────
function initS3() {
  document.getElementById('btn-s3-import')?.addEventListener('click', importFromS3);
  document.getElementById('btn-s3-export')?.addEventListener('click', exportToS3);
}

async function importFromS3() {
  const payload = gatherS3ImportForm();
  if (!payload) return;

  clearAlerts();
  const btn = document.getElementById('btn-s3-import');
  setButtonLoading(btn, true);

  try {
    const data = await apiFetch(`/api/s3/import?session_id=${State.sessionId}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    State.filename = `s3://${payload.bucket_name}/${payload.object_key}`;
    showPreviewModal(data, `S3: ${payload.bucket_name}/${payload.object_key}`);
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  } finally {
    setButtonLoading(btn, false);
  }
}

async function exportToS3() {
  if (!State.charts.length) {
    showAlert('No dashboard data to export.', 'warning', 'Generate a dashboard first.');
    return;
  }

  const access  = document.getElementById('s3-access-key')?.value.trim();
  const secret  = document.getElementById('s3-secret-key')?.value.trim();
  const bucket  = document.getElementById('s3-export-bucket')?.value.trim();
  const key     = document.getElementById('s3-export-key')?.value.trim();
  const region  = document.getElementById('s3-export-region')?.value.trim() || 'us-east-1';

  if (!access || !secret || !bucket || !key) {
    showAlert('All export fields are required.', 'warning', 'Fill in all S3 export fields.');
    return;
  }

  clearAlerts();
  const btn = document.getElementById('btn-s3-export');
  setButtonLoading(btn, true);

  try {
    const data = await apiFetch('/api/s3/export', {
      method: 'POST',
      body: JSON.stringify({
        access_key_id: access,
        secret_access_key: secret,
        bucket_name: bucket,
        object_key: key,
        region,
        session_id: State.sessionId,
      }),
    });
    showAlert(data.message, 'success');
  } catch (err) {
    showAlert(err.message, 'error', err.action || '');
  } finally {
    setButtonLoading(btn, false);
  }
}

function gatherS3ImportForm() {
  const access  = document.getElementById('s3-access-key')?.value.trim();
  const secret  = document.getElementById('s3-secret-key')?.value.trim();
  const bucket  = document.getElementById('s3-bucket')?.value.trim();
  const key     = document.getElementById('s3-object-key')?.value.trim();
  const region  = document.getElementById('s3-region')?.value.trim() || 'us-east-1';

  if (!access || !secret || !bucket || !key) {
    showAlert('All S3 import fields are required.', 'warning', 'Fill in Access Key, Secret Key, Bucket, and Object Key.');
    return null;
  }
  return { access_key_id: access, secret_access_key: secret, bucket_name: bucket, object_key: key, region };
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function escAttr(str) { return escHtml(str); }

function setButtonLoading(btn, loading) {
  if (!btn) return;
  if (loading) {
    btn._origText = btn.innerHTML;
    btn.innerHTML = `<span class="spinner"></span> Working…`;
    btn.disabled = true;
  } else {
    btn.innerHTML = btn._origText || btn.innerHTML;
    btn.disabled = false;
  }
}

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  try {
    await ensureSession();
  } catch (err) {
    showAlert('Could not connect to the server. Make sure the API is running.', 'error',
      'Start the server with: uvicorn main:app --reload');
    return;
  }

  initTabs();
  initDropZone();
  initPreviewModal();
  initGoogleSheets();
  initS3();

  // Clear session button
  document.getElementById('btn-clear-session')?.addEventListener('click', async () => {
    if (confirm('Clear your session? All uploaded data and charts will be removed.')) {
      await clearSession();
    }
  });
});
