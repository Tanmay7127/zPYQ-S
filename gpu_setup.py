"""Install the optional Windows OCR worker without modifying the app's Python."""
import json
import os
from pathlib import Path
import subprocess
import sys
from time import time_ns

ROOT = Path(__file__).resolve().parent
GPU = ROOT / ".gpu"
TOOLS = ROOT / ".gpu-tools"
INDEX = "https://www.paddlepaddle.org.cn/packages/stable/cu126/"
CDN = "https://paddle-whl.cdn.bcebos.com/stable/cu126/paddlepaddle-gpu/"
VERSION = "3.2.2"
# The whole OCR stack must work, including the native PaddleX dependencies.
VERSIONS = ("3.12", "3.11", "3.10")
PROBE = """
import json, sys, sysconfig
print(json.dumps(dict(version='%d.%d' % sys.version_info[:2],
    platform=sysconfig.get_platform(), implementation=sys.implementation.name,
    threaded=bool(sysconfig.get_config_var('Py_GIL_DISABLED')),
    executable=sys.executable, prefix=sys.prefix, venv=sys.prefix != sys.base_prefix)))
"""


def probe(*command):
    try:
        run = subprocess.run([*command, "-I", "-c", PROBE], check=True,
                             capture_output=True, timeout=15)
        info = json.loads(run.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    print(f"Detected {info['implementation']} {info['version']} "
          f"({info['platform']}) at {info['executable']}")
    return info


def compatible(info):
    return bool(info and info["implementation"] == "cpython"
                and info["version"] in VERSIONS and info["platform"] == "win-amd64"
                and not info["threaded"])


def local_python():
    for version in VERSIONS:
        info = probe("py", "-" + version)
        if compatible(info):
            return info["executable"]
    for exe in (sys.executable, "python"):
        info = probe(exe)
        if compatible(info):
            return info["executable"]
    return None


def install(python, *packages):
    subprocess.run([python, "-I", "-m", "pip", "--isolated", "install",
                    "--timeout", "90", *packages], check=True)


def private_python():
    print("Preparing a private Python 3.12 using uv. Your default Python stays unchanged.")
    if TOOLS.exists() and not (TOOLS / "pyvenv.cfg").is_file():
        raise RuntimeError("Unexpected .gpu-tools folder. Extract zPYQ into a fresh folder.")
    subprocess.run([sys.executable, "-I", "-m", "venv", TOOLS], check=True)
    scripts = TOOLS / "Scripts"
    install(scripts / "python.exe", "--upgrade", "uv")
    target = TOOLS / "python"
    subprocess.run([scripts / "uv.exe", "python", "install", "--no-bin",
                    "--no-registry", "--install-dir", target, "3.12"], check=True)
    for exe in target.glob("cpython-3.12*/python.exe"):
        if compatible(probe(exe)):
            return exe
    raise RuntimeError("No compatible Windows x64 Python found.")


def gpu_python():
    exe = GPU / "Scripts" / "python.exe"
    if GPU.exists():
        if not (GPU / "pyvenv.cfg").is_file() or GPU.is_symlink():
            raise RuntimeError("Unexpected .gpu folder. Extract zPYQ into a fresh folder.")
        info = probe(exe)
        if compatible(info) and info["venv"] and Path(info["prefix"]) == GPU:
            return exe, info["version"]
        print("The existing GPU environment needs a different Python.")
    try:
        base = local_python() or private_python()
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        raise RuntimeError(f"{error}\nInstall 64-bit Python 3.12 and retry setup_gpu.bat.") from error
    if GPU.exists():
        backup = GPU.with_name(f".gpu-backup-{time_ns()}")
        GPU.rename(backup)
        print("Previous environment saved as", backup.name)
    subprocess.run([base, "-I", "-m", "venv", GPU], check=True)
    info = probe(exe)
    if not compatible(info) or not info["venv"] or Path(info["prefix"]) != GPU:
        raise RuntimeError("Could not verify the new Windows x64 Python environment.")
    return exe, info["version"]


def setup():
    python, version = gpu_python()
    marker = GPU / "verified"
    marker.unlink(missing_ok=True)
    tag = "cp" + version.replace(".", "")
    print(f"Installing PaddlePaddle {VERSION} for {tag} win_amd64, CUDA 12.6...")
    try:
        subprocess.run([python, "-I", "-m", "ensurepip", "--upgrade"], check=True)
        try:
            install(python, f"paddlepaddle-gpu=={VERSION}", "--index-url", INDEX)
        except subprocess.CalledProcessError:
            print("Package index failed. Trying the official Windows wheel directly...")
            install(python, f"{CDN}paddlepaddle_gpu-{VERSION}-{tag}-{tag}-win_amd64.whl")
        install(python, "paddleocr>=3.2,<3.3", "paddlex[ocr]>=3.2,<3.3")
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"Package installation failed for Python {version} x64. "
                           "GPU hardware has not been tested. Check the pip error above.") from error
    print("Downloading OCR models and testing NVIDIA recognition...")
    try:
        subprocess.run([python, ROOT / "organizer" / "gpu_worker.py", "--check"], check=True)
    except subprocess.CalledProcessError as error:
        raise RuntimeError("GPU test failed. Check the model download and CUDA error above.") from error
    marker.write_text("verified\n", encoding="ascii")
    print("Ready. Start run.bat and enable OCR in Settings.")


if __name__ == "__main__":
    try:
        setup()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"GPU setup failed: {error}")
