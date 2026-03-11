/**
 * capture.js — Webcam 4-state flow, ROI selection, MediaRecorder, analysis SSE.
 */

'use strict';

// ── Estado global ─────────────────────────────────────────────────────────────
let currentStream    = null;   // MediaStream ativo
let mediaRecorder    = null;
let recordedChunks   = [];
let recordingTimer   = null;
let recordedFile     = null;   // File gravado pelo MediaRecorder
let roiData          = null;   // { x, y, radius } normalizados [0,1]
let roiAnimFrame     = null;   // requestAnimationFrame ID para animação ROI

const FPS_VALUES = [30, 60, 120, 240];

// ── Helpers de estado UI ──────────────────────────────────────────────────────

function showState(stateId) {
  ['state-camera-off', 'state-select-roi', 'state-recording', 'state-recording-done']
    .forEach(id => {
      const el = document.getElementById(id);
      if (el) el.style.display = id === stateId ? '' : 'none';
    });
}

function setStatus(msg, isError = false) {
  const el = document.getElementById('start-hint');
  if (el) { el.textContent = msg; el.style.color = isError ? '#ff2d2d' : ''; }
}

// ── Fonte de vídeo ────────────────────────────────────────────────────────────

function onSourceChange() {
  const src = document.getElementById('source-type').value;
  const isWebcam = src === 'webcam';

  document.getElementById('upload-zone').style.display      = isWebcam ? 'none' : '';
  document.getElementById('webcam-zone').style.display      = isWebcam ? ''     : 'none';
  document.getElementById('webcam-states').style.display    = isWebcam ? ''     : 'none';
  document.getElementById('preview-area').style.display     = isWebcam ? 'none' : '';
  document.getElementById('upload-submit-area').style.display = isWebcam ? 'none' : '';

  if (isWebcam) {
    showState('state-camera-off');
    if (currentStream) stopWebcam();
    roiData = null;
  }
  validateForm();
}

// ── Webcam ────────────────────────────────────────────────────────────────────

async function activateCamera() {
  const deviceId = document.getElementById('camera-select').value || undefined;
  const constraints = {
    video: deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } }
                    : { width: { ideal: 1280 }, height: { ideal: 720 } },
    audio: false,
  };

  try {
    const stream = await navigator.mediaDevices.getUserMedia(constraints);
    currentStream = stream;

    // Ligar vídeo no estado ROI
    const liveVid = document.getElementById('webcam-live');
    liveVid.srcObject = stream;
    await liveVid.play().catch(() => {});

    // Ligar vídeo no estado gravação (mesmo stream)
    const recVid = document.getElementById('webcam-live-rec');
    recVid.srcObject = stream;

    // Popular câmeras disponíveis
    await listCameras();

    showState('state-select-roi');
    initLiveROICanvas();

  } catch (err) {
    if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
      document.getElementById('camera-permission-modal').classList.add('open');
    } else if (err.name === 'NotFoundError') {
      setStatus('Câmera não encontrada. Verifique a conexão.', true);
    } else {
      setStatus(`Erro ao acessar câmera: ${err.message}`, true);
    }
  }
}

function stopWebcam() {
  if (currentStream) {
    currentStream.getTracks().forEach(t => t.stop());
    currentStream = null;
  }
}

async function listCameras() {
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const cameras = devices.filter(d => d.kind === 'videoinput');
    const sel = document.getElementById('camera-select');
    sel.innerHTML = cameras.map((d, i) =>
      `<option value="${d.deviceId}">${d.label || `Câmera ${i + 1}`}</option>`
    ).join('');
  } catch (_) {}
}

function closeCameraPermissionModal() {
  document.getElementById('camera-permission-modal').classList.remove('open');
}

// ── ROI ao vivo (canvas sobreposto ao vídeo) ──────────────────────────────────

function initLiveROICanvas() {
  const canvas = document.getElementById('live-roi-canvas');
  if (!canvas) return;

  canvas.removeEventListener('click', onLiveROIClick);
  canvas.addEventListener('click', onLiveROIClick);
}

function onLiveROIClick(e) {
  const canvas = document.getElementById('live-roi-canvas');
  const rect   = canvas.getBoundingClientRect();
  const x = (e.clientX - rect.left)  / rect.width;
  const y = (e.clientY - rect.top)   / rect.height;
  const radius = 0.15;

  roiData = { x, y, radius };

  // Animar círculo pulsante
  if (roiAnimFrame) cancelAnimationFrame(roiAnimFrame);
  canvas.width  = rect.width;
  canvas.height = rect.height;
  animateROICircle(canvas.getContext('2d'), x * rect.width, y * rect.height,
                   radius * rect.width);

  // Atualizar UI
  document.getElementById('roi-live-badge-waiting').style.display = 'none';
  document.getElementById('roi-live-badge-ok').style.display      = '';
  document.getElementById('btn-redo-live-roi').style.display      = '';
  document.getElementById('btn-start-recording').disabled         = false;
  document.getElementById('roi-live-instruction').style.display   = 'none';
}

function animateROICircle(ctx, cx, cy, radius) {
  let scale   = 1.0;
  let growing = false;
  function pulse() {
    ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
    scale += growing ? 0.015 : -0.015;
    if (scale >= 1.15) growing = false;
    if (scale <= 0.90) growing = true;

    ctx.save();
    ctx.strokeStyle  = '#e8ff00';
    ctx.lineWidth    = 2.5;
    ctx.globalAlpha  = 0.85;
    ctx.beginPath();
    ctx.arc(cx, cy, radius * scale, 0, Math.PI * 2);
    ctx.stroke();
    ctx.globalAlpha  = 0.2;
    ctx.fillStyle    = '#e8ff00';
    ctx.fill();
    ctx.restore();

    roiAnimFrame = requestAnimationFrame(pulse);
  }
  pulse();
}

function redoLiveROI() {
  roiData = null;
  const canvas = document.getElementById('live-roi-canvas');
  const ctx    = canvas.getContext('2d');
  if (roiAnimFrame) { cancelAnimationFrame(roiAnimFrame); roiAnimFrame = null; }
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  document.getElementById('roi-live-badge-waiting').style.display = '';
  document.getElementById('roi-live-badge-ok').style.display      = 'none';
  document.getElementById('btn-redo-live-roi').style.display      = 'none';
  document.getElementById('btn-start-recording').disabled         = true;
  document.getElementById('roi-live-instruction').style.display   = '';
}

function skipLiveROI() {
  roiData = null;
  if (roiAnimFrame) { cancelAnimationFrame(roiAnimFrame); roiAnimFrame = null; }
  document.getElementById('btn-start-recording').disabled = false;
  // Iniciar gravação directamente
  startRecording();
}

// ── MediaRecorder ─────────────────────────────────────────────────────────────

async function startRecording() {
  if (!currentStream) { setStatus('Câmera não ativa.', true); return; }

  recordedChunks = [];

  const mimeTypes = [
    'video/webm;codecs=h264',
    'video/webm;codecs=vp9',
    'video/webm;codecs=vp8',
    'video/webm',
    'video/mp4',
  ];
  const mimeType = mimeTypes.find(t => MediaRecorder.isTypeSupported(t)) || 'video/webm';

  try {
    mediaRecorder = new MediaRecorder(currentStream, { mimeType });
  } catch (err) {
    setStatus(`MediaRecorder não suportado: ${err.message}`, true);
    return;
  }

  mediaRecorder.ondataavailable = (e) => {
    if (e.data && e.data.size > 0) recordedChunks.push(e.data);
  };

  mediaRecorder.onstop = () => onRecordingComplete(mimeType);

  mediaRecorder.start(1000);  // chunk a cada 1s

  // Mostrar estado de gravação
  showState('state-recording');

  // Timer
  let seconds = 0;
  recordingTimer = setInterval(() => {
    seconds++;
    const mm = String(Math.floor(seconds / 60)).padStart(2, '0');
    const ss = String(seconds % 60).padStart(2, '0');
    const el = document.getElementById('recording-timer');
    if (el) el.textContent = `${mm}:${ss}`;
  }, 1000);
}

function stopRecording() {
  if (recordingTimer) { clearInterval(recordingTimer); recordingTimer = null; }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
}

function onRecordingComplete(mimeType) {
  const ext  = mimeType.includes('mp4') ? 'mp4' : 'webm';
  const blob = new Blob(recordedChunks, { type: mimeType });
  recordedFile = new File([blob], `webcam_recording.${ext}`, { type: mimeType });

  // Preview
  const previewUrl = URL.createObjectURL(blob);
  const previewEl  = document.getElementById('recording-preview');
  if (previewEl) {
    previewEl.src = previewUrl;
    previewEl.onloadedmetadata = () => {
      const dur = document.getElementById('recording-duration');
      if (dur) dur.textContent = `Duração: ${previewEl.duration.toFixed(1)}s · Formato: ${mimeType}`;
    };
  }

  showState('state-recording-done');
  validateForm();
}

function reRecord() {
  recordedFile   = null;
  recordedChunks = [];
  roiData        = null;
  showState('state-select-roi');
  // Reinstanciar canvas ROI
  const liveVid = document.getElementById('webcam-live');
  if (liveVid) initLiveROICanvas();
  redoLiveROI();
}

async function confirmRecordingAndAnalyze() {
  if (!recordedFile) { setStatus('Nenhuma gravação disponível.', true); return; }
  await submitCapture(recordedFile);
}

// ── ROI de arquivo (upload) ───────────────────────────────────────────────────

async function showFrameForROI(videoFile) {
  return new Promise((resolve) => {
    const url    = URL.createObjectURL(videoFile);
    const vidEl  = document.getElementById('video-thumb');
    const canvas = document.getElementById('roi-canvas');
    if (!canvas) { resolve(); return; }

    vidEl.src = url;
    vidEl.onloadeddata = () => {
      vidEl.currentTime = 0.5;
    };
    vidEl.onseeked = () => {
      const W = vidEl.videoWidth;
      const H = vidEl.videoHeight;
      const maxW = 640;
      const scale = W > maxW ? maxW / W : 1;
      canvas.width  = W * scale;
      canvas.height = H * scale;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(vidEl, 0, 0, canvas.width, canvas.height);
      document.getElementById('roi-section').style.display = '';

      canvas.style.cursor = 'crosshair';
      canvas.removeEventListener('click', onFileROIClick);
      canvas.addEventListener('click', onFileROIClick);
      resolve();
    };
  });
}

function onFileROIClick(e) {
  const canvas = document.getElementById('roi-canvas');
  const rect   = canvas.getBoundingClientRect();
  const x = (e.clientX - rect.left)  / rect.width;
  const y = (e.clientY - rect.top)   / rect.height;
  const radius = 0.15;

  roiData = { x, y, radius };

  // Redesenhar frame + círculo
  const vidEl = document.getElementById('video-thumb');
  const ctx   = canvas.getContext('2d');
  ctx.drawImage(vidEl, 0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = '#e8ff00';
  ctx.lineWidth   = 2.5;
  ctx.globalAlpha = 0.85;
  ctx.beginPath();
  ctx.arc(x * canvas.width, y * canvas.height, radius * canvas.width, 0, Math.PI * 2);
  ctx.stroke();
  ctx.globalAlpha = 0.2;
  ctx.fillStyle = '#e8ff00';
  ctx.fill();
  ctx.globalAlpha = 1.0;

  document.getElementById('btn-redo-roi').disabled    = false;
  document.getElementById('btn-confirm-roi').disabled = false;
  document.getElementById('roi-instruction').style.display = 'none';
}

function redoROI() {
  roiData = null;
  const canvas = document.getElementById('roi-canvas');
  const vidEl  = document.getElementById('video-thumb');
  const ctx    = canvas.getContext('2d');
  ctx.drawImage(vidEl, 0, 0, canvas.width, canvas.height);
  document.getElementById('btn-redo-roi').disabled    = true;
  document.getElementById('btn-confirm-roi').disabled = true;
  document.getElementById('roi-instruction').style.display = '';
}

function confirmROI() {
  document.getElementById('roi-instruction').textContent = '✓ ROI confirmado';
  document.getElementById('roi-instruction').style.display = '';
  document.getElementById('btn-confirm-roi').disabled = true;
  validateForm();
}

function skipROI() {
  roiData = null;
  document.getElementById('roi-section').style.display = 'none';
  validateForm();
}

// ── Upload de arquivo ─────────────────────────────────────────────────────────

async function onFileSelected(input) {
  const file = input.files[0];
  if (!file) return;

  document.getElementById('file-name-display').textContent = file.name;

  // Preview do vídeo
  const vidEl = document.getElementById('video-thumb');
  const url   = URL.createObjectURL(file);
  vidEl.src   = url;
  document.getElementById('preview-file').style.display  = '';
  document.getElementById('preview-empty').style.display = 'none';

  // Mostrar canvas de ROI com primeiro frame
  roiData = null;
  await showFrameForROI(file);
  validateForm();
}

// ── Configurações técnicas ────────────────────────────────────────────────────

function onFpsChange(idx) {
  const fps = FPS_VALUES[parseInt(idx)] || 60;
  document.getElementById('fps-display').textContent = `${fps} fps`;
  const hidden = document.querySelector('input[name="fps"]');
  if (hidden) hidden.value = fps;
  else {
    const h = document.createElement('input');
    h.type = 'hidden'; h.name = 'fps'; h.value = fps;
    document.getElementById('capture-form').appendChild(h);
  }
}

function onMovementChange() { validateForm(); }

function updateTotalWeight() {
  const barWeight = parseFloat(document.getElementById('bar-weight').value) || 0;
  let platesTotal = 0;
  document.querySelectorAll('.plate-toggle input:checked').forEach(cb => {
    platesTotal += parseFloat(cb.closest('.plate-toggle').dataset.kg) * 2;
  });
  const extra = parseFloat(document.getElementById('weight-input').value) || 0;
  document.getElementById('total-weight-display').textContent =
    (barWeight + platesTotal + extra).toFixed(1);
}

document.addEventListener('DOMContentLoaded', () => {
  // Inicializar FPS hidden field
  onFpsChange(1);

  // Inicializar toggles de placas
  document.querySelectorAll('.plate-toggle').forEach(label => {
    label.addEventListener('click', () => {
      const cb = label.querySelector('input');
      cb.checked = !cb.checked;
      label.classList.toggle('active', cb.checked);
      updateTotalWeight();
    });
  });

  // Drag & drop
  const dropZone = document.getElementById('drop-zone');
  if (dropZone) {
    dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
    dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
    dropZone.addEventListener('drop', e => {
      e.preventDefault();
      dropZone.classList.remove('drag-over');
      const file = e.dataTransfer.files[0];
      if (file) {
        const input = document.getElementById('video-file');
        const dt = new DataTransfer();
        dt.items.add(file);
        input.files = dt.files;
        onFileSelected(input);
      }
    });
  }

  // Submit form
  document.getElementById('capture-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const src = document.getElementById('source-type').value;
    if (src === 'file') {
      const fileInput = document.getElementById('video-file');
      await submitCapture(fileInput.files[0] || null);
    }
    // webcam flow usa confirmRecordingAndAnalyze() directamente
  });
});

// ── Validação ─────────────────────────────────────────────────────────────────

function validateForm() {
  const src      = document.getElementById('source-type').value;
  const movement = document.getElementById('movement-select').value;
  const weight   = parseFloat(document.getElementById('weight-input').value) || 0;
  const fileReady = src === 'file' && document.getElementById('video-file').files.length > 0;
  const webcamRecorded = src === 'webcam' && recordedFile !== null;
  const ready = (fileReady || webcamRecorded) && movement && weight > 0;

  const startBtn = document.getElementById('start-btn');
  if (startBtn) startBtn.disabled = !ready;

  const confirmBtn = document.getElementById('btn-confirm-recording');
  if (confirmBtn) confirmBtn.disabled = !(movement && weight > 0 && recordedFile);

  if (ready) setStatus('Pronto para iniciar a análise');
  else if (!movement) setStatus('Selecione o movimento');
  else if (weight <= 0) setStatus('Informe o peso total');
  else setStatus('Selecione ou grave um vídeo');
}

// ── Envio da análise ──────────────────────────────────────────────────────────

async function submitCapture(videoFile) {
  const movement = document.getElementById('movement-select').value;
  const weight   = parseFloat(document.getElementById('weight-input').value) || 0;

  if (!movement) { setStatus('Selecione o movimento.', true); return; }
  if (weight <= 0) { setStatus('Informe o peso total.', true); return; }

  const fd = new FormData(document.getElementById('capture-form'));

  // Garantir source_type correto
  fd.set('source_type', 'file');  // arquivo ou gravação webm tratados como file

  if (videoFile) fd.set('video_file', videoFile, videoFile.name);

  if (roiData) {
    fd.set('roi_x',      roiData.x.toFixed(6));
    fd.set('roi_y',      roiData.y.toFixed(6));
    fd.set('roi_radius', roiData.radius.toFixed(6));
  }

  // UI de progresso
  document.getElementById('progress-area').style.display = '';
  document.getElementById('start-btn') && (document.getElementById('start-btn').disabled = true);
  document.getElementById('btn-confirm-recording') &&
    (document.getElementById('btn-confirm-recording').disabled = true);
  appendLog('Enviando para análise...');

  try {
    const res = await fetch('/capture/api/start', { method: 'POST', body: fd });
    const { job_id, error } = await res.json();
    if (error) { appendLog(`ERRO: ${error}`, true); return; }
    listenSSE(job_id);
  } catch (err) {
    appendLog(`Erro de rede: ${err.message}`, true);
  }
}

// ── Realtime preview ─────────────────────────────────────────────────────────

let _rtPlotInitialized = false;
const _rtVelocities    = [];

function updateRealtimePreview(payload) {
  // Mostrar seção
  const section = document.getElementById('realtime-section');
  if (section) section.classList.remove('hidden');

  // Frame
  if (payload.frame_b64) {
    const img = document.getElementById('realtime-preview-img');
    if (img) img.src = `data:image/jpeg;base64,${payload.frame_b64}`;
  }

  // Barra de progresso realtime
  const pct = payload.progress || 0;
  const bar  = document.getElementById('realtime-progress-bar');
  const lbl  = document.getElementById('realtime-progress-label');
  if (bar) bar.style.width = `${pct}%`;
  if (lbl) lbl.textContent = `${pct}%`;

  // Contador de reps
  const rc = document.getElementById('rt-rep-count');
  if (rc) rc.textContent = payload.reps || 0;

  // Mini gráfico de velocidade
  const pts = payload.points || [];
  if (pts.length > 0 && pts[0].velocity > 0) {
    _rtVelocities.push(pts[0].velocity);
    _updateRealtimeChart(_rtVelocities);
  }
}

function _updateRealtimeChart(vels) {
  const el = document.getElementById('realtime-velocity-chart');
  if (!el || typeof Plotly === 'undefined') return;
  const x = vels.map((_, i) => i);
  if (!_rtPlotInitialized) {
    Plotly.newPlot(el, [{
      x, y: vels, type: 'scatter', mode: 'lines',
      line: { color: '#e8ff00', width: 2 },
      fill: 'tozeroy', fillcolor: 'rgba(232,255,0,0.1)',
    }], {
      paper_bgcolor: '#12121a', plot_bgcolor: '#12121a',
      font: { color: '#c8c8d8', size: 10 },
      xaxis: { visible: false },
      yaxis: { title: 'm/s', gridcolor: '#1e1e2e', range: [0, 1.8] },
      margin: { l: 40, r: 8, t: 8, b: 8 },
      height: 120,
    }, { displayModeBar: false, responsive: true });
    _rtPlotInitialized = true;
  } else {
    Plotly.update(el, { x: [x], y: [vels] });
  }
}

function listenSSE(jobId) {
  const es = new EventSource(`/capture/stream/${jobId}`);
  es.onmessage = (e) => {
    const msg = JSON.parse(e.data);

    // Payload de frame (preview em tempo real)
    if (msg.type === 'frame') {
      updateRealtimePreview(msg);
      updateProgress(msg.progress || 0, msg.msg || '');
      return;
    }

    updateProgress(msg.progress || 0, msg.msg || '');
    if (msg.error) {
      appendLog(`ERRO: ${msg.msg}`, true);
      if (msg.suggestion) appendLog(`Sugestão: ${msg.suggestion}`);
    }
    if (msg.done) {
      es.close();
      setTimeout(() => { window.location.href = msg.redirect || '/sessions'; }, 800);
    }
  };
  es.onerror = () => {
    appendLog('Conexão SSE interrompida.', true);
    es.close();
  };
}

function updateProgress(pct, msg) {
  document.getElementById('progress-bar').style.width = `${pct}%`;
  document.getElementById('progress-pct').textContent = `${pct}%`;
  if (msg) appendLog(msg);
}

function appendLog(text, isError = false) {
  const log = document.getElementById('terminal-log');
  if (!log) return;
  const line = document.createElement('div');
  line.className = 'log-line' + (isError ? ' log-error' : '');
  line.textContent = `> ${text}`;
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
}
