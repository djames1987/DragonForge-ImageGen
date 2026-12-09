# DragonForge ImageGen

A standalone local image studio for an **ASUS ROG Strix SCAR 17 (2022) G733 with 8 GB NVIDIA VRAM**. Describe a picture, choose its shape, and click **Generate image**. No ComfyUI node editing, cloud account, or paid API. This project is separate from DragonForge LivingWorld.

## Update an installed copy (no reinstall)

1. In the existing ImageGen launcher window, press **Ctrl+C** and wait for it to stop.
2. Download the new Windows ZIP from [Releases](https://github.com/djames1987/DragonForge-ImageGen/releases/latest). Extract its contents **into the existing ImageGen folder** (the one already containing `Start ImageGen.cmd`) and choose **Replace** for matching app files.
3. Keep the existing **runtime** and **Images** folders. Don't delete them, unzip into a new app folder, or rerun Setup if it already completed. Launch **Start ImageGen.cmd** as before.

The update ZIP contains app files only, not the renderer, model weights, images, or download cache. It does not replace or redownload any of those. If initial Setup was interrupted, run the updated **Setup ImageGen.cmd** in that same folder to continue with its existing verified downloads and partial files.

## Start here (new installations)

1. Use the **Windows setup ZIP** from [Releases](https://github.com/djames1987/DragonForge-ImageGen/releases/latest) and extract the ZIP to a regular folder, not OneDrive if you want all pictures to stay off cloud sync. No Git, separate Python install, or administrator window is required.
2. Plug the laptop in, make sure the NVIDIA GPU is enabled, and free **20 GB** for setup. Windows 10/11 x64 and a current NVIDIA driver are required; **16 GB system RAM** is a practical starting point, **32 GB** gives more room for offloading. These are recommendations, not qualification thresholds.
3. Double-click **Setup ImageGen.cmd**. The first run downloads **about 9 GB** from official sources and verifies each download's SHA-256 hash. A normal interrupted transfer can resume by running Setup again.
4. Double-click **Start ImageGen.cmd**. A local browser page opens. Click **Try an example**, then **Generate image**. Keep the launcher window open. Press **Ctrl+C** there when you're done.
5. Download the PNG in the app or find it in the **Images** folder. The gallery shows the 24 newest images; older images are not deleted.

Windows may ask you to confirm running downloaded scripts. Review the files and your organization's rules; don't change global execution policy. Setup uses a per-process PowerShell invocation only. No firewall changes or auto-start tasks.

## Quality without fiddling

| Mode | What it does | When to use it |
| --- | --- | --- |
| **Quality** | ~1 megapixel, 32 steps, one image | Start here. Good for realistic scenes, illustrations, and portraits. |
| **Low memory** | 768 square or similar, 20 steps | Use if the laptop runs low on GPU memory or for drafts. |
| **Extra detail** | Quality draft, then a 1.25× image upscale and a second 16-step pass | Use for a good composition, especially when you want finer texture. It uses more time and memory and can change details. |

**SDXL 1.0** is the fast default; no alternate model is downloaded automatically. The NVIDIA runtime uses low-memory offloading, generates one image at a time, and uses tiled decoding.

### Optional FLUX.2 Klein 4B

On Draco, FLUX followed scene details, portrait colors, and sign text more consistently than SDXL in our comparison, though it still missed some instructions. It took about 77–79 seconds per warm image versus 24–25 seconds for SDXL on Draco's 12 GB RTX 3060 with a 5 GiB memory reservation. These are desktop measurements, not a speed or memory guarantee for the target 8 GB laptop. See [the matched prompt checks](docs/quality-checks.md).

If you want FLUX, close ImageGen via **Ctrl+C** in its launcher, run **Install FLUX Model.cmd** once, then reopen ImageGen and pick **FLUX.2 Klein 4B**. The three optional files together are **12.47 GB** if none is present. The installer verifies and reuses any matching installed file, resumes compatible partials, and fetches only missing bytes. It never replaces a mismatched existing file or touches SDXL, the renderer, or the gallery. You can skip this installer and keep using SDXL and its controls offline.

### More control, without switching models

- **Layout boxes (SDXL):** Mark areas where particular objects or characters should appear and describe each one. Boxes guide composition; they do not force an exact position, count, or appearance.
- **Paint to redo (SDXL):** Select a saved image, paint over the part you want to change, then describe the revision. The result is saved as a new PNG, not over the original.
- **More options:** Choose an optional seed, step count and guidance strength and describe what to avoid. Leave the new settings blank to use the chosen model's defaults. A negative prompt guides the result, not guarantees it. Use the same model, seed and settings when comparing changes. Extra detail is an SDXL option, not a FLUX or masked-edit mode.

Output PNGs don't embed prompts or workflow metadata. The last generated seed is available while the launcher is open; write it down if you want to reproduce a result after closing.


## Troubleshooting

- **Windows access violation while loading SDXL:** Close ImageGen and use **Start ImageGen Compatibility.cmd**. It uses buffered file reads for the same installed model and may use more system RAM. It does not change the image settings or require new downloads. This targets model loading, not CUDA or general out-of-memory failures.
- **FLUX installation interrupted:** Close ImageGen and rerun **Install FLUX Model.cmd**. Keep partial files to resume; if a specific file repeatedly fails the integrity check, move only that indicated file aside before retrying. SDXL remains available.
- **NVIDIA not detected:** In Armoury Crate, exit Eco or iGPU-only mode, plug in, and update the NVIDIA driver. Don't install a separate CUDA toolkit for this package.
- **Image fails or runs out of memory:** Close games and other GPU-heavy apps. Choose **Low memory** and retry. The first render may take minutes. Open `runtime/render.log` if it still fails.
- **LZMA codec is not supported (v0.1.0):** Extract the latest Windows ZIP over the original ImageGen folder and replace the app files. Keep `runtime` and `Images`. Run Setup again; it reuses the verified renderer archive instead of downloading it again. v0.1.1 uses portable 7-Zip instead of the Windows archive tool.
- **Setup download stops:** Rerun Setup to resume. If the same failed-resume or integrity message persists, rename only the indicated `.partial` file, then restart the download.
- **No browser opened:** Copy the local address printed in the launcher into your browser. The port can change at each launch.
- **Render status is unknown:** Check Images, copy the current `runtime/render.log` if diagnosing a failure, then press **Ctrl+C in the launcher window** before reopening. Closing the browser tab alone does not stop ImageGen. The app will not silently resubmit a render.

## Dependencies and privacy

- [7-Zip 26.06 portable console extractor](https://github.com/ip7z/7zip/releases/tag/26.06) is downloaded and verified only if the renderer needs unpacking. It requires no system install.

- [ComfyUI Portable for Windows](https://docs.comfy.org/installation/comfyui_portable_windows), pinned to the official [v0.46.0 NVIDIA CUDA 12.6 release asset](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.46.0). The launcher uses its embedded Python and shuts down its own renderer when you stop it with Ctrl+C.
- [Stability AI SDXL 1.0 checkpoint and license](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0), distributed separately by the upstream author under CreativeML Open RAIL++-M. Review the model terms. Neither the model nor ComfyUI is bundled in this source repository.
- The optional FLUX pack contains separately downloaded [Black Forest Labs FLUX.2 Klein 4B Base FP8](https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4b-fp8) plus the [Comfy-Org text encoder and VAE](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B), pinned by repository revision and SHA-256.
- The studio and its renderer listen only on loopback. Prompts, output and generation stay on this PC, without a cloud provider. Custom nodes and partner nodes are disabled. Do not expose the ports on your home network or the internet. The gallery is not meant to isolate images from other users of the same Windows account.

## Development

Run `py -3.12 -m unittest discover -s tests -v`, then `node --check web/app.js`. These tests exercise the UI server, generation graph, and a fake renderer. An actual GPU test requires the pinned runtime and checkpoint. Use `py -3.12 studio.py --no-browser` for an HTTP smoke test without opening the browser. Nothing from runtime, models, or the Images folder is tracked in Git.

## Windows test results

The v0.1.0 Windows install downloaded and verified both pinned files on a clean project folder. The final workflow then rendered the same landscape prompt in Edge on an RTX 3060 desktop (12 GB physical VRAM, 32 GB RAM), with 5 GiB reserved by ComfyUI to approximate the laptop's working budget. The **whole device** peaked at **6,485 MiB** in once-per-second samples; that is not a hard limit, and the 8 GB laptop was not part of that benchmark.

| Mode | PNG dimensions | Click to preview on this test |
| --- | ---: | ---: |
| Quality | 1152 × 896 | 29 s, first render |
| Extra detail | 1440 × 1120 | 28 s, warm; reused the first pass and seed |
| Low memory | 896 × 672 | 11 s, warm |

Edge displayed and downloaded all three images, reopened the gallery on reload, threw no JavaScript errors, and made no external page requests during generation. Visual review caught a soft first version of the enlargement; the final pixel-space enlargement and refinement retained clean edges on the same test prompt. This is a smoke test, not a universal image quality comparison or a laptop speed estimate.

To reproduce on an idle Windows test PC after Setup, install Playwright in a separate development folder, set PLAYWRIGHT_MODULE to its installed module path, and run the bundled Python with tests/run_gpu_smoke.py. The smoke test uses test images and a temporary output directory, not the normal gallery.
