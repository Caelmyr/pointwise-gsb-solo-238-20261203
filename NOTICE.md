# Source information

The KnifeField workbench, its native capture format, optical calculations, local library and interface were built in solo_241. The source_tools package reuses local image-workbench routines from EventLoom (solo_238), source commit af9b089dc282cf940f348c6aa45b0c3b74c0f891, for mask geometry, alignment checks, reference-image quality, contours, optical edge spread, scale checks and detector-response transects. The adapters operate directly on KnifeField's normalized linear native measurements. No other application or process is required to use those tools.

Python packages are installed from requirements.lock. Project source ZIPs contain tracked source only.
