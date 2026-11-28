"""In-house layer-loading backend for the frontface engine tools.

AirLLM's idea, built here instead of imported: load a big model one
layer at a time (llama.cpp memory-maps the GGUF and pages layers in)
and run it slowly on a small machine, instead of paying a hosted
model or pretending the machine is bigger than it is.

Useful first, not a demo: a call that finishes late and valid beats
a call that times out and dies. Calls run asynchronously in a job
queue; no client timeout kills a call that would have completed.

Model: Ryan's own Heretic, Qwen3-4B abliterated, the competence
baseline. File already on disk at
~/workspace/your_files/library-downloads/qwen3-4b-heretic-Q4_K_M.gguf
(sha256 2ff4f196...). No model is ever downloaded by this package.
"""

from .layerload import (
    HereticServer,
    LayerLoadBackend,
    JobQueue,
    Job,
    extract_json,
    strip_thinking,
    DEFAULT_PORT,
    HERETIC_GGUF,
)

__all__ = [
    "HereticServer",
    "LayerLoadBackend",
    "JobQueue",
    "Job",
    "extract_json",
    "strip_thinking",
    "DEFAULT_PORT",
    "HERETIC_GGUF",
]
