'use strict';
const el = id => document.getElementById(id);
const form = el('form'), submit = el('generate'), quality = el('quality'), shape = el('shape');
const model = el('model'), board = el('layout-board'), paint = el('paint-layer'), preview = el('preview');
const detail = quality.querySelector('option[value="detail"]'), alternate = model.querySelector('option[value="flux"]');
const layout = [];
let displayedImage = null, editing = null, strokes = [], brushPointer = null, drag = null;
let renderBusy = false, renderUncertain = false, fluxReady = false;
const MAX_BOXES = 6, MAX_STROKES = 16, MAX_POINTS = 512, MIN_BOX = 10;
const pngName = /^dfi_[0-9a-f]{24}_[0-9]{5,}_\.png$/;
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
  if (!pngName.test(name || '')) return;
  if (editing && name !== editing) stopPaint();
  displayedImage = name;
  const path = '/images/' + name;
  el('empty').hidden = true;
  el('preview-frame').hidden = false;
  el('preview').hidden = false;
  el('preview').src = path;
  el('actions').hidden = false;
  el('download').href = path;
  el('seed-info').textContent = Number.isInteger(seed) ? 'Seed: ' + seed : 'Saved image';
  setControls();
}
function setControls() {
  if (editing && model.value !== 'sdxl') model.value = 'sdxl';
  model.disabled = !!editing;
  detail.disabled = model.value === 'flux' || !!editing;
  if (detail.disabled && quality.value === 'detail') quality.value = 'quality';
  const visibleLayout = model.value === 'sdxl' && !editing;
  el('layout-tools').hidden = !visibleLayout;
  el('layout-rows').querySelectorAll('input').forEach(input => { input.disabled = !visibleLayout; });
  el('paint-settings').hidden = !editing;
  el('paint-layer').hidden = !editing;
  el('paint-start').hidden = !!editing;
  el('paint-start').disabled = !displayedImage || renderBusy || renderUncertain || sending;
  shape.disabled = !!editing;
  quality.disabled = !!editing;
  el('sizes').hidden = !!editing;
  el('strength').disabled = !editing;
  submit.textContent = editing ? 'Redo painted area' : 'Generate image';
  el('model-hint').textContent = model.value === 'flux'
    ? 'Better prompt-following in our comparison; about 3× slower on Draco. Low memory is available.'
    : fluxReady ? 'Fast local drafts. Choose FLUX for harder prompts.'
      : 'Fast local drafts. For optional FLUX (about 12.5 GB), press Ctrl+C in the ImageGen launcher, run Install FLUX Model.cmd, then restart ImageGen.';
  dimensions();
}
function updateModels(models) {
  fluxReady = models?.flux === true;
  alternate.disabled = !fluxReady;
  if (!fluxReady && model.value === 'flux') model.value = 'sdxl';
  setControls();
}
function coordinates(event, surface) {
  const bounds = surface.getBoundingClientRect();
  const limit = n => Math.min(1000, Math.max(0, Math.round(n)));
  return [limit((event.clientX-bounds.left)*1000/Math.max(1,bounds.width)),
    limit((event.clientY-bounds.top)*1000/Math.max(1,bounds.height))];
}
function outline(box, index, live = false) {
  const div = document.createElement('div');
  div.className = 'layout-box' + (live ? ' dragging' : '');
  div.style.left = box.x/10 + '%';
  div.style.top = box.y/10 + '%';
  div.style.width = box.width/10 + '%';
  div.style.height = box.height/10 + '%';
  div.textContent = live ? '' : String(index+1);
  return div;
}
function drawBoard() {
  board.replaceChildren(...layout.map((box,index) => outline(box,index)));
  if (drag) board.append(outline(rectangle(drag.from,drag.to),0,true));
  el('layout-add').disabled = layout.length >= MAX_BOXES;
}
function rectangle(a,b) {
  return {x:Math.min(a[0],b[0]),y:Math.min(a[1],b[1]),
    width:Math.abs(a[0]-b[0]),height:Math.abs(a[1]-b[1])};
}
function editBoxes(focus = null) {
  el('layout-rows').replaceChildren(...layout.map((box,index) => {
    const fields = document.createElement('fieldset'), legend = document.createElement('legend');
    legend.textContent = 'Box ' + (index+1);
    fields.append(legend);
    const row = document.createElement('div');
    row.className = 'box-coordinates';
    for (const [key,labelText] of [['caption','What goes here?'],['x','Left'],['y','Top'],['width','Width'],['height','Height']]) {
      const label = document.createElement('label'), input = document.createElement('input');
      label.textContent = labelText;
      input.value = box[key];
      if (key === 'caption') {
        input.maxLength = 240; input.placeholder = 'e.g. a blue bicycle'; input.dataset.caption = index;
      } else {
        input.type = 'number'; input.min = ['width','height'].includes(key) ? MIN_BOX : 0;
        input.max = 1000; input.step = 1;
        label.title = 'Thousandths of the image size (0–1000)';
      }
      input.addEventListener('input', () => {
        box[key] = key === 'caption' ? input.value : input.valueAsNumber;
        input.setCustomValidity('');
        drawBoard();
      });
      label.append(input);
      (key === 'caption' ? fields : row).append(label);
    }
    fields.append(row);
    const remove = document.createElement('button');
    remove.className = 'quiet'; remove.type = 'button'; remove.textContent = 'Remove box ' + (index+1);
    remove.addEventListener('click', () => { layout.splice(index,1); editBoxes(); el('layout-add').focus(); });
    fields.append(remove);
    return fields;
  }));
  drawBoard();
  if (focus !== null) el('layout-rows').querySelector('[data-caption="'+focus+'"]')?.focus();
}
function addBox(box) {
  if (layout.length >= MAX_BOXES) return;
  layout.push({...box,caption:''});
  el('layout-feedback').textContent = 'Position values use 0–1000 across the image width and height.';
  editBoxes(layout.length-1);
}
el('layout-add').addEventListener('click', () => addBox({x:150,y:150,width:500,height:500}));
board.addEventListener('pointerdown', e => {
  if (e.button !== 0 || drag || layout.length >= MAX_BOXES) return;
  const start = coordinates(e,board);
  drag = {id:e.pointerId,from:start,to:start};
  board.setPointerCapture(e.pointerId); e.preventDefault();
});
board.addEventListener('pointermove', e => {
  if (!drag || e.pointerId !== drag.id) return;
  drag.to = coordinates(e,board); drawBoard();
});
board.addEventListener('pointerup', e => {
  if (!drag || e.pointerId !== drag.id) return;
  const box = rectangle(drag.from,coordinates(e,board));
  drag = null;
  if (box.width < MIN_BOX || box.height < MIN_BOX) {
    el('layout-feedback').textContent = 'Drag farther to make a box, or choose Add a box.';
    drawBoard(); return;
  }
  addBox(box);
});
board.addEventListener('pointercancel', e => { if (drag?.id === e.pointerId) { drag = null; drawBoard(); } });
function stopPaint() {
  editing = null; strokes = []; brushPointer = null;
  setControls();
}
function paintOverlay() {
  if (!editing) return;
  const w = Math.max(1,preview.clientWidth), h = Math.max(1,preview.clientHeight);
  const ratio = window.devicePixelRatio || 1;
  paint.width = Math.round(w*ratio); paint.height = Math.round(h*ratio);
  const ctx = paint.getContext('2d');
  if (!ctx) return;
  const radius = Number(el('brush').value)*Math.min(paint.width,paint.height)/2000;
  ctx.fillStyle = '#ffab76'; ctx.strokeStyle = '#ffab76'; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.lineWidth = radius*2;
  for (const stroke of strokes) {
    const [x,y] = stroke[0].map((n,i) => n*(i ? paint.height : paint.width)/1000);
    ctx.beginPath(); ctx.arc(x,y,radius,0,Math.PI*2); ctx.fill();
    if (stroke.length < 2) continue;
    ctx.beginPath(); ctx.moveTo(x,y);
    for (const [px,py] of stroke.slice(1)) ctx.lineTo(px*paint.width/1000,py*paint.height/1000);
    ctx.stroke();
  }
}
function changePaint() {
  el('brush-value').textContent = el('brush').value/10 + '%';
  el('paint-undo').disabled = !strokes.length;
  el('paint-clear').disabled = !strokes.length;
  el('paint-feedback').textContent = strokes.length ? strokes.length + ' painted stroke' + (strokes.length === 1 ? '' : 's') + '.'
    : 'Paint on the preview to choose an area.';
  paintOverlay();
}
el('paint-start').addEventListener('click', () => {
  if (!pngName.test(displayedImage || '')) return;
  editing = displayedImage; strokes = [];
  setControls(); changePaint();
  el('paint-settings').scrollIntoView({block:'nearest'}); el('brush').focus({preventScroll:true});
});
el('paint-cancel').addEventListener('click', () => { stopPaint(); el('paint-start').focus(); });
el('paint-clear').addEventListener('click', () => { strokes = []; brushPointer = null; changePaint(); });
el('paint-undo').addEventListener('click', () => { strokes.pop(); brushPointer = null; changePaint(); });
el('brush').addEventListener('input',changePaint);
function pointCount() { return strokes.reduce((total,stroke) => total+stroke.length,0); }
paint.addEventListener('pointerdown', e => {
  if (!editing || renderBusy || sending || e.button !== 0 || brushPointer !== null) return;
  if (strokes.length >= MAX_STROKES || pointCount() >= MAX_POINTS) {
    el('paint-feedback').textContent = 'Paint limit reached. Undo or clear to draw more.'; return;
  }
  strokes.push([coordinates(e,paint)]); brushPointer = e.pointerId;
  paint.setPointerCapture(e.pointerId); changePaint(); e.preventDefault();
});
paint.addEventListener('pointermove', e => {
  if (e.pointerId !== brushPointer) return;
  if (pointCount() >= MAX_POINTS) {
    el('paint-feedback').textContent = 'Paint limit reached. Undo or clear to draw more.'; return;
  }
  const stroke = strokes.at(-1), at = coordinates(e,paint), previous = stroke.at(-1);
  if (Math.hypot(previous[0]-at[0],previous[1]-at[1]) < 4) return;
  stroke.push(at); paintOverlay();
});
for (const type of ['pointerup','pointercancel','lostpointercapture']) {
  paint.addEventListener(type, e => { if (e.pointerId === brushPointer) brushPointer = null; });
}
if (typeof ResizeObserver === 'function') new ResizeObserver(paintOverlay).observe(preview);
preview.addEventListener('load',paintOverlay);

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
    renderBusy = job?.state === 'working';
    renderUncertain = job?.state === 'uncertain';
    updateModels(data.models);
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
  const payload = {prompt:el('prompt').value,negative:el('negative').value,
    shape:shape.value,quality:quality.value,model:model.value,seed:el('seed').value === '' ? null : el('seed').valueAsNumber};
  const option = id => el(id).value === '' ? undefined : el(id).valueAsNumber;
  if (option('steps') !== undefined) payload.steps = option('steps');
  if (option('guidance') !== undefined) payload.guidance = option('guidance');
  if (editing) {
    if (!strokes.length) { status('Paint the area to redo first.',true); return; }
    payload.edit = {image:editing,brush:Number(el('brush').value),strength:el('strength').valueAsNumber,strokes};
  } else if (model.value === 'sdxl' && layout.length) {
    if (layout.some(b => !b.caption.trim() || ![b.x,b.y,b.width,b.height].every(Number.isInteger) ||
        b.x < 0 || b.y < 0 || b.width < MIN_BOX || b.height < MIN_BOX || b.x+b.width > 1000 || b.y+b.height > 1000)) {
      el('layout-tools').open = true; status('Give every box a description and keep it within the canvas.',true); return;
    }
    payload.layout = layout.map(b => ({...b,caption:b.caption.trim()}));
  }
  sending = true; submit.disabled = true; setControls();
  status('Sending to your local renderer…');
  try {
    const r = await fetch('/api/generate', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, signal: AbortSignal.timeout(8000),
      body: JSON.stringify(payload)
    });
    const data = await r.json();
    if (!r.ok) {
      status(data.error || 'Could not start an image.', true);
      if (r.status === 400) {
        sending = false; setControls();
        submit.disabled = false;
        clearTimeout(timer);
        timer = setTimeout(getState, 5500);
        return;
      }
    }
  } catch {
    status('Checking whether the request reached the renderer…');
  }
  sending = false; setControls();
  getState();
});
el('example').addEventListener('click', () => {
  const input = el('prompt');
  if (input.value.trim() && !window.confirm('Replace your current description with the example?')) return;
  input.value = 'Realistic landscape photograph of a small white lighthouse with a red roof on a rocky Maine coast at dawn, warm amber window light, blue mist over the ocean, ocean spray, soft natural light, wide composition';
  input.focus();
});
el('reuse').addEventListener('click', () => { if (lastSeed !== null) el('seed').value = String(lastSeed); });
model.addEventListener('change',setControls);
shape.addEventListener('change',dimensions);
quality.addEventListener('change',dimensions);
setControls();
submit.disabled = true;
getState();
