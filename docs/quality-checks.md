# ImageGen quality checks

A two-seed, five-category comparison on Draco (Windows, 12 GB RTX 3060, 32 GB RAM, pinned CUDA 12.6 portable runtime, 5 GiB reserved) produced 20 valid PNGs. The models received matching sizes and prompts. SDXL used the default Quality workflow; FLUX.2 Klein 4B Base FP8 used 20 steps, CFG 5, Euler, Flux2Scheduler and tiled decoding. Seeds identify attempts, not identical starting noise between models.

| Check | Observation |
| --- | --- |
| Complex scene | FLUX included both activity areas twice. One image included a clearly identifiable foreground worker with plans. |
| Portrait attributes | FLUX retained the requested scarf and glasses colors more consistently. |
| Exact lettering | FLUX got the main sign wording twice; SDXL got it once. |
| Counting and placement | FLUX kept the mug and napkin in the requested arrangement but produced two apples instead of three both times. |
| Illustration | FLUX showed the central character in both attempts; SDXL did so in one. |

Warm renders on this setup took 77–79 seconds for FLUX and 24–25 seconds for SDXL. The samples are directional, not a model guarantee or a speed estimate for another PC. A physical 8 GB laptop is still the acceptance target for the optional FLUX mode. SDXL remains the default. Layout regions influence placement but are not object boundaries; Area redo composites the edited pixels over the painted spot, preserving the original as a separately saved image.
