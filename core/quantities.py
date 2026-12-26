"""Read Kubernetes quantities such as '128Mi' or '50m' as plain integers."""
import re

MEMORY_UNITS = {
    "": 1,
    "k": 1000,
    "M": 1000**2,
    "G": 1000**3,
    "Ki": 1024,
    "Mi": 1024**2,
    "Gi": 1024**3,
}
MEMORY_PATTERN = re.compile(r"([0-9]{1,15})(Ki|Mi|Gi|k|M|G)?")
CPU_PATTERN = re.compile(r"([0-9]{1,6})m|([0-9]{1,4}(?:\.[0-9]{1,3})?)")


def memory_bytes(text: str) -> int:
    match = MEMORY_PATTERN.fullmatch(text)
    if not match:
        raise ValueError(f"not a memory quantity: {text!r}")
    return int(match[1]) * MEMORY_UNITS[match[2] or ""]


def cpu_millis(text: str) -> int:
    """Return thousandths of a CPU core: '50m' is 50 and '0.5' is 500."""
    match = CPU_PATTERN.fullmatch(text)
    if not match:
        raise ValueError(f"not a CPU quantity: {text!r}")
    return int(match[1]) if match[1] else round(float(match[2]) * 1000)
