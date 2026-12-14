"""mlx_vlm.server with MLX's buffer-pool cap set first.

MLX keeps freed GPU buffers in a pool for reuse, and mlx_vlm sets no cap on it. During a long
prefill that pool grows by several GiB beyond what the model is actually using, which limits how
much context fits. MLX_CACHE_LIMIT_GB (default 2) caps the pool; the server's arguments pass through.
Run with the venv's python: .venv-vlm/bin/python scripts/mlx_vlm_server.py --model ... --port ...
"""
import os
import sys

import mlx.core as mx

mx.set_cache_limit(int(float(os.environ.get("MLX_CACHE_LIMIT_GB", "2")) * 1024**3))

from mlx_vlm.server import main  # noqa: E402

sys.argv[0] = "mlx_vlm.server"
sys.exit(main())
