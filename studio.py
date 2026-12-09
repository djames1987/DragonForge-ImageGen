
"""A local-only image studio backed by a dedicated ComfyUI child process."""
from __future__ import annotations

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
# Portable Python is isolated and may omit the script directory.
sys.path.insert(0, str(ROOT))
import controls as generation
CHECKPOINT = 'sd_xl_base_1.0.safetensors'
SEED_LIMIT = 2**32 - 1
IMAGE = generation.IMAGE_NAME
SIZES = {
    'compact': {'square': (768, 768), 'portrait': (672, 896), 'landscape': (896, 672)},
    'quality': {'square': (1024, 1024), 'portrait': (896, 1152), 'landscape': (1152, 896)},
    'detail': {'square': (1024, 1024), 'portrait': (896, 1152), 'landscape': (1152, 896)},
}
IMAGE_LIMIT = 32_000_000
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
STATIC = {'/': ('index.html', 'text/html; charset=utf-8'),
          '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
          '/app.js': ('app.js', 'text/javascript; charset=utf-8')}


def generation_options(data):
    if not isinstance(data, dict) or set(data) - {'prompt', 'negative', 'shape', 'quality', 'seed', 'model', 'steps', 'guidance', 'layout', 'edit'}:
        raise ValueError('Invalid generation settings.')
    prompt, negative = data.get('prompt', ''), data.get('negative', '')
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1800:
        raise ValueError('Describe your image in 1 to 1,800 characters.')
    if not isinstance(negative, str) or len(negative) > 600:
        raise ValueError('Keep the avoid list under 600 characters.')
    shape, quality = data.get('shape', 'square'), data.get('quality', 'quality')
    if not isinstance(quality, str) or quality not in SIZES or not isinstance(shape, str) or shape not in SIZES[quality]:
        raise ValueError('Choose one of the listed shapes and detail levels.')
    seed = data.get('seed')
    if seed is None:
        seed = secrets.randbelow(SEED_LIMIT + 1)
    if type(seed) is not int or not 0 <= seed <= SEED_LIMIT:
        raise ValueError('Seed must be a whole number from 0 to 4,294,967,295.')
    return prompt.strip(), negative.strip(), shape, quality, seed


def workflow(options, stem, controls=('sdxl', None, None, [], None), edit_assets=None):
    prompt, negative, shape, quality, seed = options
    w, h = SIZES[quality][shape]
    model, steps, guidance, layout, edit = controls
    if model == 'flux':
        return generation.flux_workflow(prompt, negative, (w,h), seed, stem, steps, guidance, quality == 'compact')

    def node(kind, **inputs):
        return {'class_type': kind, 'inputs': inputs}

    graph = {
        '1': node('CheckpointLoaderSimple', ckpt_name=CHECKPOINT),
        '2': node('CLIPTextEncode', clip=['1', 1], text=prompt),
        '3': node('CLIPTextEncode', clip=['1', 1], text=negative),
        '4': node('EmptyLatentImage', width=w, height=h, batch_size=1),
        '5': node('KSampler', model=['1', 0], positive=['2', 0], negative=['3', 0],
                  latent_image=['4', 0], seed=seed, steps=steps if steps is not None else {'compact': 20, 'quality': 32, 'detail': 32}[quality],
                  cfg=guidance if guidance is not None else 6.0, sampler_name='dpmpp_2m', scheduler='karras', denoise=1.0),
    }
    def tiled(kind, **inputs):
        return node(kind, vae=['1', 2], tile_size=512, overlap=64,
                    temporal_size=64, temporal_overlap=8, **inputs)

    latent = ['5', 0]
    if quality == 'detail':
        # Pixel-space resize avoids the softness introduced by interpolating latent channels.
        graph['10'] = tiled('VAEDecodeTiled', samples=latent)
        graph['6'] = node('ImageScale', image=['10', 0], upscale_method='lanczos',
                          width=w*5//4, height=h*5//4, crop='disabled')
        graph['11'] = tiled('VAEEncodeTiled', pixels=['6', 0])
        graph['7'] = node('KSampler', model=['1', 0], positive=['2', 0], negative=['3', 0],
                          latent_image=['11', 0], seed=seed, steps=16, cfg=5.0,
                          sampler_name='dpmpp_2m', scheduler='karras', denoise=0.30)
        latent = ['7', 0]
    graph['8'] = tiled('VAEDecodeTiled', samples=latent)
    graph['9'] = node('SaveImage', images=['8', 0], filename_prefix=stem)
    if layout:
        generation.sdxl_layout(graph, layout)
    if edit is not None:
        generation.sdxl_edit(graph, *edit_assets, edit['strength'])
    return graph


class Studio:
    def __init__(self, output, backend, input_dir=None, models_dir=None):
        self.output, self.backend = output, backend
        self.input_dir, self.models_dir = input_dir, models_dir
        self.lock = threading.Lock()
        self.job = None

    def available_models(self):
        return {'sdxl': True, 'flux': self.models_dir is not None and generation.flux_available(self.models_dir)}

    def get_job(self):
        with self.lock:
            return self.job.copy() if self.job else None

    def start(self, data):
        options = generation_options(data)
        controls = generation.controls(data)
        model, _, _, _, edit = controls
        if not self.available_models()[model]:
            raise ValueError('FLUX is not installed. Close ImageGen, run Install FLUX Model.cmd, then restart.')
        if edit is not None:
            source = self.image_path(edit['image'])
            if source is None or self.input_dir is None:
                raise ValueError('Choose an available image from the local gallery.')
            generation.image_dimensions(source)
        with self.lock:
            if self.job and self.job['state'] in {'working', 'uncertain'}:
                return None
            ident = secrets.token_hex(12)
            job = {'id': ident, 'state': 'working', 'seed': options[-1], 'model': model}
            self.job = job.copy()
            threading.Thread(target=self.render, args=(ident, options, controls), daemon=True).start()
            return job

    def set_result(self, ident, **values):
        with self.lock:
            if self.job and self.job['id'] == ident:
                self.job.update(values)

    def render(self, ident, options, controls):
        prefix = 'dfi_' + ident
        temporary = []
        retain = False
        try:
            edit_assets = None
            edit = controls[-1]
            if edit is not None:
                source = self.image_path(edit['image'])
                if source is None:
                    raise ValueError('The original is no longer in the gallery.')
                w,h = generation.image_dimensions(source)
                original = self.input_dir/(prefix+'_source.png')
                mask = self.input_dir/(prefix+'_mask.png')
                with original.open('xb') as dest:
                    temporary.append(original)
                    with source.open('rb') as src:
                        shutil.copyfileobj(src,dest)
                with mask.open('xb') as dest:
                    temporary.append(mask)
                    dest.write(generation.mask_bytes(w,h,edit['brush'],edit['strokes']))
                edit_assets = original.name,mask.name
            image = self.backend(workflow(options, prefix, controls, edit_assets))
            if (not isinstance(image, str) or not IMAGE.fullmatch(image)
                    or not image.startswith(prefix + '_') or not self.image_path(image)):
                raise ValueError('The renderer did not return a saved PNG.')
        except Uncertain:
            retain = True  # The renderer might not yet have opened those files.
            self.set_result(ident, state='uncertain', error='The renderer stopped reporting status. Check Images and save runtime/render.log. Press Ctrl+C in the black ImageGen launcher before restarting; closing the browser tab does not stop it.')
        except Exception as err:
            self.set_result(ident, state='failed', error=str(err)[:360] if isinstance(err, ValueError) else
                            'Rendering failed. Try Low memory, close other GPU apps, and check the renderer log.')
        else:
            self.set_result(ident, state='done', image=image)
        finally:
            if not retain:
                for path in temporary:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def image_path(self, name):
        if not IMAGE.fullmatch(name):
            return None
        result = self.output / name
        if result.is_symlink() or result.resolve().parent != self.output.resolve():
            return None
        return result if result.is_file() and result.stat().st_size <= IMAGE_LIMIT else None

    def gallery(self):
        files = [(f.stat().st_mtime_ns, f.name) for f in self.output.glob('dfi_*.png')
                 if self.image_path(f.name)]
        return [name for _, name in sorted(files, reverse=True)[:24]]


class Uncertain(Exception):
    pass


class Comfy:
    def __init__(self, port):
        self.url = f'http://127.0.0.1:{port}'

    def call(self, path, data=None, timeout=5):
        r = urllib.request.Request(self.url + path, data=None if data is None else json.dumps(data).encode(),
                                   headers={'Content-Type': 'application/json'})
        with OPENER.open(r, timeout=timeout) as response:
            return json.loads(response.read(4_000_000))

    def __call__(self, graph):
        try:
            job = self.call('/prompt', {'prompt': graph}, timeout=12)
            ident = job['prompt_id']
            if not re.fullmatch(r'[0-9a-f-]{36}', ident):
                raise ValueError('Unexpected prompt identifier.')
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code in (400, 422):
                raise ValueError('The renderer rejected the workflow. Run Setup again and check runtime/render.log.') from exc
            raise Uncertain() from exc
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Uncertain() from exc
        consecutive = 0
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            time.sleep(1)
            try:
                record = self.call('/history/' + ident).get(ident)
                consecutive = 0
            except (OSError, ValueError, AttributeError):
                consecutive += 1
                if consecutive >= 6:
                    raise Uncertain()
                continue
            if record is None:
                continue
            if record.get('status', {}).get('status_str') != 'success':
                raise ValueError('The renderer reported a failure. Try Low memory and close games or other GPU apps. See runtime/render.log for details.')
            images = record.get('outputs', {}).get('9', {}).get('images', [])
            if len(images) == 1 and images[0].get('type') == 'output' and not images[0].get('subfolder'):
                return images[0].get('filename')
            raise ValueError('Rendering finished, but the saved image could not be found.')
        raise Uncertain()


def handler(studio):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, code, data, mime='application/json; charset=utf-8'):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
            self.send_response(code)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        @property
        def local_host(self):
            return f'127.0.0.1:{self.server.server_port}'

        def do_GET(self):
            if self.headers.get('Host') != self.local_host:
                self.reply(403, {'error': 'Open ImageGen with Start ImageGen.cmd.'})
                return
            if self.path in STATIC:
                name, mime = STATIC[self.path]
                self.reply(200, (ROOT/'web'/name).read_bytes(), mime)
            elif self.path == '/api/state':
                self.reply(200, {'job': studio.get_job(), 'images': studio.gallery(), 'models': studio.available_models()})
            elif self.path.startswith('/images/'):
                file = studio.image_path(self.path[len('/images/'):])
                if file:
                    png = file.read_bytes()
                    if png.startswith(b'\x89PNG\r\n\x1a\n'):
                        self.reply(200, png, 'image/png')
                        return
                self.reply(404, {'error': 'Image not found.'})
            else:
                self.reply(404, {'error': 'Page not found.'})

        def do_POST(self):
            if self.headers.get('Host') != self.local_host or self.headers.get('Origin') != 'http://' + self.local_host:
                self.reply(403, {'error': 'Start generations from the local ImageGen page.'})
                return
            if self.path != '/api/generate':
                self.reply(404, {'error': 'Page not found.'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if self.headers.get_content_type() != 'application/json' or not 0 < length <= 24_000:
                    raise ValueError('Invalid request.')
                data = json.loads(self.rfile.read(length))
                job = studio.start(data)
            except (json.JSONDecodeError, UnicodeDecodeError):
                self.reply(400, {'error': 'Invalid generation request.'})
            except ValueError as exc:
                self.reply(400, {'error': str(exc)})
            else:
                self.reply(202 if job else 409, job or {'error': 'An image is already in progress. Wait or restart if its status is unknown.'})

    return Handler


def model_read_override(original, checkpoint):
    """Use buffered reads only for the bundled SDXL checkpoint."""
    checkpoint = checkpoint.resolve()

    def safe_open(filename, framework, *args, **kwargs):
        if framework == 'pt' and Path(filename).resolve() == checkpoint:
            kwargs['backend'] = 'pread'
        return original(filename, framework, *args, **kwargs)

    return safe_open


def compatibility_renderer(args):
    # Run the unchanged pinned ComfyUI in its own process; do not patch its files.
    main_file, *flags = args
    entry = Path(main_file).resolve()
    if entry.name != 'main.py' or entry.parent.name != 'ComfyUI':
        raise ValueError('Expected the bundled ComfyUI entry point.')
    import safetensors
    checkpoint = entry.parent/'models'/'checkpoints'/CHECKPOINT
    safetensors.safe_open = model_read_override(safetensors.safe_open, checkpoint)
    print('Compatibility mode: buffered reads for the SDXL model.', flush=True)
    sys.path.insert(0, str(entry.parent))
    sys.argv = [str(entry), *flags]
    runpy.run_path(str(entry), run_name='__main__')


def comfy_command(bundle, session, output, port, reserve, safe_model_load=False):
    entry = str(bundle/'ComfyUI'/'main.py')
    command = [str(bundle/'python_embeded'/'python.exe'), '-s']
    if safe_model_load:
        command += [str(Path(__file__).resolve()), '--renderer-safe-read']
    return command + [entry,
            '--windows-standalone-build', '--listen', '127.0.0.1', '--port', str(port),
            '--disable-auto-launch', '--offline', '--disable-all-custom-nodes', '--disable-metadata',
            '--disable-dynamic-vram', '--lowvram', '--reserve-vram', str(reserve),
            '--user-directory', str(session/'user'), '--input-directory', str(session/'input'),
            '--temp-directory', str(session/'temp'), '--output-directory', str(output)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--safe-model-load', action='store_true', help='Use buffered reads for the SDXL checkpoint.')
    parser.add_argument('--reserve', type=float, default=1.0, help='VRAM in GiB reserved for Windows and other apps.')
    args = parser.parse_args()
    if not 0.5 <= args.reserve <= 8.0:
        parser.error('Reserve must be 0.5 to 8 GiB.')
    runtime = ROOT/'runtime'
    bundle = runtime/'ComfyUI_windows_portable'
    checkpoint = bundle/'ComfyUI'/'models'/'checkpoints'/CHECKPOINT
    if not checkpoint.is_file() or not (bundle/'ComfyUI'/'main.py').is_file():
        print('First run Setup ImageGen.cmd.')
        return 1
    import msvcrt
    with (runtime/'.app.lock').open('a+b') as lock:
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print('ImageGen is already open. Use its existing browser tab.')
            return 1
        return launch(runtime, bundle, args)


def launch(runtime, bundle, args):
    output = ROOT/'Images'
    session = runtime/'studio-data'
    for directory in (output, session/'user', session/'input', session/'temp'):
        directory.mkdir(parents=True, exist_ok=True)
    for old in (session/'input').glob('dfi_*.png'):
        if re.fullmatch(r'dfi_[0-9a-f]{24}_(source|mask)\.png',old.name) and old.is_file() and not old.is_symlink():
            old.unlink()
    with closing(socket.socket()) as temp:
        temp.bind(('127.0.0.1', 0))
        port = temp.getsockname()[1]
    provider = Comfy(port)
    log = runtime/'render.log'
    print('Starting the local renderer. Keep this window open.', flush=True)
    with log.open('wb') as handle:
        process = subprocess.Popen(comfy_command(bundle, session, output, port, args.reserve,
                                                    getattr(args, 'safe_model_load', False)),
                                   cwd=bundle, stdout=handle, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    stats = provider.call('/system_stats', timeout=2)
                    if not any(d.get('type') == 'cuda' for d in stats.get('devices', [])):
                        raise RuntimeError('NVIDIA CUDA is not available. Enable the laptop’s NVIDIA GPU and update its driver.')
                    break
                except (OSError, ValueError):
                    time.sleep(0.8)
            else:
                raise RuntimeError('The renderer did not start. Update the NVIDIA driver and see runtime/render.log.')
            studio = Studio(output, provider, session/'input',bundle/'ComfyUI'/'models')
            with ThreadingHTTPServer(('127.0.0.1', 0), handler(studio)) as server:
                url = f'http://127.0.0.1:{server.server_port}/'
                print(f'ImageGen is ready: {url}\nPress Ctrl+C to stop. Images are in {output}.', flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
                server.serve_forever(poll_interval=0.3)
        except KeyboardInterrupt:
            return 0
        except RuntimeError as exc:
            print(exc)
            return 1
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
    return 0


if __name__ == '__main__':
    if sys.argv[1:2] == ['--renderer-safe-read']:
        compatibility_renderer(sys.argv[2:])
    else:
        raise SystemExit(main())
