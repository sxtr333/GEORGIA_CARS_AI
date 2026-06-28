import logging
import os
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import lru_cache

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def cpu_worker_limit(pct: float = 70.0) -> int:
    total = os.cpu_count() or 8
    return max(1, int(total * pct / 100))


def apply_runtime_env(*, cuda_device_id: int = 0) -> None:
    """Pin ML inference to the NVIDIA GPU, not the AMD iGPU."""
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", str(cuda_device_id))
    os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
    os.environ.setdefault("OLLAMA_GPU", "1")
    os.environ.setdefault("OLLAMA_NUM_GPU", "999")
    os.environ.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
    os.environ.setdefault("OLLAMA_NUM_PARALLEL", "1")
    os.environ.setdefault("OLLAMA_FLASH_ATTENTION", "1")


def cpu_affinity_mask(pct: float = 70.0) -> list[int]:
    total = os.cpu_count() or 8
    allowed = cpu_worker_limit(pct)
    return list(range(allowed))


def apply_cpu_affinity(pct: float = 70.0) -> None:
    cpus = cpu_affinity_mask(pct)
    try:
        os.sched_setaffinity(0, cpus)
        logger.info("CPU affinity set to %s/%s threads (%.0f%% cap)", len(cpus), os.cpu_count(), pct)
    except OSError as exc:
        logger.warning("Could not set CPU affinity: %s", exc)

    try:
        os.nice(5)
    except OSError:
        pass


def build_subprocess_env(*, cuda_device_id: int = 0, cpu_pct: float = 70.0) -> dict[str, str]:
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = str(cuda_device_id)
    env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    env["CPU_LIMIT_PCT"] = str(cpu_pct)
    env["OMP_NUM_THREADS"] = str(cpu_worker_limit(cpu_pct))
    env["MKL_NUM_THREADS"] = str(cpu_worker_limit(cpu_pct))
    env["OPENBLAS_NUM_THREADS"] = str(cpu_worker_limit(cpu_pct))
    env["NUMEXPR_NUM_THREADS"] = str(cpu_worker_limit(cpu_pct))
    return env


class WorkerPools:
    def __init__(self, cpu_pct: float = 70.0) -> None:
        workers = cpu_worker_limit(cpu_pct)
        self.cpu_pct = cpu_pct
        self.thread_pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="bot-io")
        self.process_pool = ProcessPoolExecutor(max_workers=max(1, workers // 2))

    def shutdown(self) -> None:
        self.thread_pool.shutdown(wait=False, cancel_futures=True)
        self.process_pool.shutdown(wait=False, cancel_futures=True)
