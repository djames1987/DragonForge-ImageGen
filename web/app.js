'use strict';
const el = id => document.getElementById(id);
const form = el('form'), submit = el('generate'), quality = el('quality'), shape = el('shape');
let lastSeed = null, seen = null, listing = '', timer = null, sending = false;
function status(text, bad = false) {
  el('status').textContent = text;
  el('status').dataset.error = String(bad);
}
function dimensions() {
  const sizes = quality.value === 'compact' ? [[768,768],[672,896],[896,672]] : [[1024,1024],[896,1152],[1152,896]];
  const scale = quality.value === 'detail' ? 1.25 : 1;
  el('sizes').textContent = sizes[shape.selectedIndex].map(n => n*scale).join(' × ') + ' px · one image at a time';
}
function show(name, seed) {
  if (!/^dfi_[0-9a-f]{24}_[0-9]{5,}_\.png$/.test(name || '')) return;
  const path = '/images/' + name;
  el('empty').hidden = true;
  el('preview').hidden = false;
  el('preview').src = path;
  el('actions').hidden = false;
  el('download').href = path;
  el('seed-info').textContent = Number.isInteger(seed) ? 'Seed: ' + seed : 'Saved image';
}
function gallery(images) {
  const tag = images.join('|');
  if (tag === listing) return;
  listing = tag;
  el('gallery').replaceChildren(...images.map((name, index) => {
    const btn = document.createElement('button'), img = document.createElement('img');
    btn.type = 'button';
    btn.className = 'tile';
    btn.setAttribute('aria-label', 'Open saved image ' + (index + 1));
    img.alt = '';
    img.loading = 'lazy';
    img.src = '/images/' + encodeURIComponent(name);
    btn.append(img);
    btn.addEventListener('click', () => show(name, null));
    return btn;
  }));
}
async function getState() {
  clearTimeout(timer);
  try {
    const r = await fetch('/api/state', {signal: AbortSignal.timeout(6000)});
    if (!r.ok) throw new Error('Studio unavailable.');
    const data = await r.json(), job = data.job;
    gallery(data.images);
    if (!sending) {
      submit.disabled = !!job && ['uncertain', 'working'].includes(job.state);
      if (!job) status('Ready.');
      else if (job.state === 'working') status('Generating… The first image may take a few minutes.');
      else if (job.state === 'failed' || job.state === 'uncertain') status(job.error, true);
      else if (job.state === 'done') {
        status('Image saved to the Images folder.');
        lastSeed = job.seed;
        el('reuse').hidden = false;
        if (seen !== job.id) {
          show(job.image, job.seed);
          seen = job.id;
        }
      }
    }
  } catch {
    if (!sending) {
      status('The studio is not responding. Keep the ImageGen window open.', true);
      submit.disabled = true;
    }
  } finally { timer = setTimeout(getState, 1600); }
}
form.addEventListener('submit', async e => {
  e.preventDefault();
  if (submit.disabled || sending) return;
  sending = true; submit.disabled = true;
  status('Sending to your local renderer…');
  try {
    const r = await fetch('/api/generate', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, signal: AbortSignal.timeout(8000),
      body: JSON.stringify({prompt: el('prompt').value, negative: el('negative').value,
        shape: shape.value, quality: quality.value, seed: el('seed').value === '' ? null : el('seed').valueAsNumber})
    });
    const data = await r.json();
    if (!r.ok) {
      status(data.error || 'Could not start an image.', true);
      if (r.status === 400) {
        sending = false;
        submit.disabled = false;
        clearTimeout(timer);
        timer = setTimeout(getState, 5500);
        return;
      }
    }
  } catch {
    status('Checking whether the request reached the renderer…');
  }
  sending = false;
  getState();
});
el('example').addEventListener('click', () => {
  const input = el('prompt');
  if (input.value.trim() && !window.confirm('Replace your current description with the example?')) return;
  input.value = 'Realistic landscape photograph of a small white lighthouse with a red roof on a rocky Maine coast at dawn, warm amber window light, blue mist over the ocean, ocean spray, soft natural light, wide composition';
  input.focus();
});
el('reuse').addEventListener('click', () => { if (lastSeed !== null) el('seed').value = String(lastSeed); });
shape.addEventListener('change',dimensions);
quality.addEventListener('change',dimensions);
dimensions();
submit.disabled = true;
getState();
