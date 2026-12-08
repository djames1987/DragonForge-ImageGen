
"""Run on an idle Windows GPU; uses a disposable app/output installation."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--reserve', type=float, default=1.0)
    parser.add_argument('--keep-samples', action='store_true')
    opts = parser.parse_args()
    studio_root = studio.ROOT
    runtime = studio_root/'runtime'
    bundle = runtime/'ComfyUI_windows_portable'
    assert (runtime/'ready.txt').is_file(), 'Run Setup first.'
    browser = []
    result = []
    vram = []
    finished = threading.Event()

    def sample():
        while not finished.is_set():
            try:
                result = subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
                                        capture_output=True, text=True, timeout=2)
                lines = result.stdout.splitlines()
                if result.returncode == 0 and len(lines) == 1:
                    vram.append(int(lines[0].strip()))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
            finished.wait(1)
    orig_server = studio.ThreadingHTTPServer

    class SmokeServer(orig_server):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            browser.append(self)

    def test_browser(url):
        def run():
            try:
                environ = dict(os.environ, IMAGEGEN_URL=url)
                result.append(subprocess.run(['node', str(studio_root/'tests'/'edge-smoke.cjs')], env=environ, timeout=690).returncode)
            finally:
                browser[-1].shutdown()
        threading.Thread(target=run, daemon=True).start()

    with tempfile.TemporaryDirectory(prefix='imagegen-gpu-smoke-') as directory:
        isolated = Path(directory)
        studio.ThreadingHTTPServer = SmokeServer
        studio.webbrowser.open = test_browser
        # Handler resolves ROOT at request time, so keep the same static folder via a copy.
        import shutil
        shutil.copytree(studio_root/'web', isolated/'web')
        studio.ROOT = isolated
        private_runtime = isolated/'runtime'
        private_runtime.mkdir()
        monitor = threading.Thread(target=sample, daemon=True)
        monitor.start()
        try:
            exit_code = studio.launch(private_runtime, bundle, argparse.Namespace(no_browser=False, reserve=opts.reserve))
        finally:
            finished.set()
            monitor.join(3)
        if vram:
            print(f'Device-wide sampled VRAM: {min(vram)}–{max(vram)} MiB ({len(vram)} samples; not a hard cap).')
        log = private_runtime/'render.log'
        if log.exists():
            diagnostics = log.read_text(encoding='utf-8', errors='replace').splitlines()
            print('\n'.join(l for l in diagnostics if any(k in l for k in ('Total VRAM','pytorch version','pytorch build','Prompt executed'))))
            if not result or result[0] or exit_code:
                print('\n'.join(diagnostics[-35:]))
        if opts.keep_samples and (isolated/'Images').exists():
            shutil.copytree(isolated/'Images', runtime/('qa-samples-' + isolated.name))
        raise SystemExit(exit_code or (result[0] if result else 1))
