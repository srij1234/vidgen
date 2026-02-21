/* ======================================================
   SketchFrame AI — Frontend Logic
   ====================================================== */

const dropZone       = document.getElementById('dropZone');
const fileInput      = document.getElementById('fileInput');
const filePreview    = document.getElementById('filePreview');
const previewName    = document.getElementById('previewName');
const previewSize    = document.getElementById('previewSize');
const previewVideo   = document.getElementById('previewVideo');
const removeFile     = document.getElementById('removeFile');
const effectsPanel   = document.getElementById('effectsPanel');
const processBtn     = document.getElementById('processBtn');
const processingOverlay = document.getElementById('processingOverlay');
const procStatus     = document.getElementById('procStatus');
const procBar        = document.getElementById('procBar');
const procEta        = document.getElementById('procEta');
const resultSection  = document.getElementById('resultSection');
const resultVideo    = document.getElementById('resultVideo');
const downloadBtn    = document.getElementById('downloadBtn');
const retryBtn       = document.getElementById('retryBtn');
const intensitySlider = document.getElementById('intensitySlider');
const intensityValue  = document.getElementById('intensityValue');

let currentFile = null;

/* ===== Slider ===== */
intensitySlider.addEventListener('input', () => {
  const v = intensitySlider.value;
  intensityValue.textContent = v + '%';
  intensitySlider.style.background =
    `linear-gradient(to right, var(--purple) ${v}%, var(--border) ${v}%)`;
});

/* ===== Effect toggles ===== */
document.querySelectorAll('.effect-toggle').forEach(label => {
  label.addEventListener('click', () => {
    const cb = label.querySelector('input[type=checkbox]');
    cb.checked = !cb.checked;
    label.classList.toggle('active', cb.checked);
  });
});

/* ===== Drag & Drop ===== */
['dragenter','dragover'].forEach(evt =>
  dropZone.addEventListener(evt, e => {
    e.preventDefault();
    dropZone.classList.add('drag-over');
  })
);
['dragleave','drop'].forEach(evt =>
  dropZone.addEventListener(evt, e => {
    e.preventDefault();
    dropZone.classList.remove('drag-over');
    if (evt === 'drop') handleFile(e.dataTransfer.files[0]);
  })
);
dropZone.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', () => {
  if (fileInput.files[0]) handleFile(fileInput.files[0]);
});

function handleFile(file) {
  if (!file) return;
  if (!file.type.startsWith('video/')) {
    showToast('⚠ Please upload a video file.', 'error');
    return;
  }
  if (file.size > 500 * 1024 * 1024) {
    showToast('⚠ File is too large (max 500 MB).', 'error');
    return;
  }
  currentFile = file;
  previewName.textContent = file.name;
  previewSize.textContent = formatFileSize(file.size);
  const url = URL.createObjectURL(file);
  previewVideo.src = url;

  filePreview.classList.remove('hidden');
  processBtn.classList.remove('hidden');
  showToast('✓ Video loaded! Configure effects and click Generate.', 'success');
}

removeFile.addEventListener('click', resetUpload);

function resetUpload() {
  currentFile = null;
  fileInput.value = '';
  previewVideo.src = '';
  filePreview.classList.add('hidden');
  processBtn.classList.add('hidden');
  resultSection.classList.add('hidden');
}

/* ===== Process ===== */
processBtn.addEventListener('click', startProcessing);
retryBtn.addEventListener('click', () => {
  resultSection.classList.add('hidden');
  resetUpload();
  window.scrollTo({ top: 0, behavior: 'smooth' });
});

async function startProcessing() {
  if (!currentFile) return;

  const effects = {
    scribbles:  document.getElementById('cbScribble').checked,
    paper:      document.getElementById('cbPaper').checked,
    separator:  document.getElementById('cbSeparator').checked,
    intensity:  parseInt(intensitySlider.value),
  };

  // Show overlay
  processingOverlay.classList.remove('hidden');
  animateProgress();

  const formData = new FormData();
  formData.append('video', currentFile);
  formData.append('effects', JSON.stringify(effects));

  try {
    setStatus('Uploading video…', 10);
    const response = await fetch('/process', {
      method: 'POST',
      body: formData,
    });

    const data = await response.json().catch(() => ({ error: 'Server error' }));

    if (!response.ok) {
      throw new Error(data.error || `HTTP ${response.status}`);
    }

    const { job_id } = data;
    setStatus('Processing frames with AI…', 15);

    // Poll for completion
    while (true) {
      await delay(2000);
      const statusRes = await fetch(`/status/${job_id}`);
      const job = await statusRes.json();

      if (job.status === 'error') {
        throw new Error(job.error || 'Processing failed');
      }

      if (job.status === 'done') {
        break;
      }

      // Update progress based on frames processed
      if (job.total > 0) {
        const pct = 15 + Math.floor((job.progress / job.total) * 75);
        setStatus(`Processing frame ${job.progress}/${job.total}…`, pct);
        procEta.textContent = `Frame ${job.progress} of ${job.total}`;
      }
    }

    setStatus('Downloading result…', 92);
    const videoRes = await fetch(`/download/${job_id}`);
    const blob = await videoRes.blob();
    const outputUrl = URL.createObjectURL(blob);

    setStatus('Done!', 100);
    await delay(600);

    processingOverlay.classList.add('hidden');
    resultVideo.src = outputUrl;
    downloadBtn.href = outputUrl;
    resultSection.classList.remove('hidden');
    resultSection.scrollIntoView({ behavior: 'smooth', block: 'start' });

  } catch (err) {
    processingOverlay.classList.add('hidden');
    showToast(`✕ ${err.message}`, 'error');
    console.error(err);
  }
}

/* ===== Progress animation ===== */
let progressInterval = null;
let currentProgress = 0;

function animateProgress() {
  clearInterval(progressInterval);
  currentProgress = 0;
  procBar.style.width = '0%';

  const stages = [
    { pct: 15, label: 'Uploading video…',           ms: 800  },
    { pct: 30, label: 'Analysing frames with AI…',  ms: 2000 },
    { pct: 50, label: 'Generating scribble art…',   ms: 3000 },
    { pct: 65, label: 'Applying paper texture…',    ms: 2500 },
    { pct: 78, label: 'Adding frame separators…',   ms: 2000 },
    { pct: 88, label: 'Compositing final video…',   ms: 2000 },
    { pct: 95, label: 'Encoding & finalising…',     ms: 1500 },
  ];

  let stageIdx = 0;
  function advance() {
    if (stageIdx >= stages.length) return;
    const s = stages[stageIdx++];
    setStatus(s.label, s.pct);
    procEta.textContent = `Estimated time remaining: ~${Math.ceil((stages.length - stageIdx) * 2)}s`;
    progressInterval = setTimeout(advance, s.ms);
  }
  advance();
}

function setStatus(msg, pct) {
  procStatus.textContent = msg;
  procBar.style.width = pct + '%';
}

/* ===== Helpers ===== */
function formatFileSize(bytes) {
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function showToast(msg, type = '') {
  const existing = document.querySelector('.toast');
  if (existing) existing.remove();

  const t = document.createElement('div');
  t.className = `toast ${type}`;
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 4000);
}
