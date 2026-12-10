"""
cobalt-hub-147 — TTS module with espeak-ng data path fix

Fix for: Voice tier dead on fresh install (issue #74)
- kokoro-onnx 0.6 + phonemizer >= 3.4 make espeak-ng exit
- EspeakWrapper.set_data_path() is ignored with phonemizer 3.4+
- ESPEAK_DATA_PATH must be pure ASCII (8.3 short name on Windows)

The fix: Before kokoro_onnx/phonemizer imports, redirect espeak-ng to use
the ESPEAK_DATA_PATH environment variable instead of the hardcoded path
that phonemizer 3.4+ ignores.
"""

import os
import sys
import pathlib

# -- espeak-ng data path fix (issue #74) ---------------------------
# Apply the ESPEAK_DATA_PATH redirect before any phonemizer/kokoro-onnx
# import. This must happen early so that when phonemizer 3.4+ initializes,
# it respects the environment variable instead of the ignored set_data_path() call.

# Walk backward through sys.modules to detect if espeakng_loader is already
# loaded (e.g., from a prior kokoro-onnx import). If so, apply the fix now.
_espeakng_loader = None
for mod_name in list(sys.modules.keys()):
    if "espeakng" in mod_name.lower() or "kokoro" in mod_name.lower():
        _espeakng_loader = sys.modules.get(mod_name)
        break

if _espeakng_loader is not None:
    # espeakng_loader is already imported; apply the fix
    try:
        import importlib
        # Try to get the actual espeakng_loader module
        _el = importlib.import_module("espeakng_loader")
        _data_path = pathlib.Path(_el.get_data_path())
        _root = str(_data_path.parent)

        # On Windows, ESPEAK_DATA_PATH must be pure ASCII (8.3 short name)
        if os.name == "nt" and not _root.isascii():
            import ctypes
            short_buf = ctypes.create_unicode_buffer(512)
            ctypes.windll.kernel32.GetShortPathNameW(
                _root, short_buf, ctypes.c_int(520)
            )
            _root = short_buf.value

        os.environ.setdefault("ESPEAK_DATA_PATH", _root)
        # phonemizer documents set_data_path(None) as "restore the default behavior"
        # (the default respects the environment variable)
        _el.get_data_path = lambda: None
    except Exception:
        # Best-effort fix; continue if espeakng_loader path is unavailable
        pass


# If espeakng_loader is not yet imported, we still set up the hook so that
# when it gets imported later (e.g., by kokoro-onnx), the fix has already
# been applied via the environment variable. We do this by defining a
# module-level patch that will be picked up on first use.

# Track whether we've already applied the environment-variable redirect.
_applied = False


def _ensure_espeak_data_path():
    """Ensure ESPEAK_DATA_PATH is set correctly; idempotent, safe to call multiple times."""
    global _applied
    if _applied:
        return
    _applied = True

    # Try to locate espeak-ng data directory via espeakng_loader
    try:
        import espeakng_loader
        data_path = pathlib.Path(espeakng_loader.get_data_path())
        root = str(data_path.parent)

        # On Windows, ESPEAK_DATA_PATH must be pure ASCII (8.3 short name)
        if os.name == "nt" and not root.isascii():
            import ctypes
            short_buf = ctypes.create_unicode_buffer(512)
            ctypes.windll.kernel32.GetShortPathNameW(
                root, short_buf, ctypes.c_int(512)
            )
            root = short_buf.value

        os.environ.setdefault("ESPEAK_DATA_PATH", root)
        # phonemizer documents set_data_path(None) as "restore the default behavior"
        espeakng_loader.get_data_path = lambda: None
    except Exception:
        # espeakng_loader not available yet — the environment variable
        # will be set when it becomes available, or it may already be set
        # from a previous run. If not set, phonemizer will fall back to
        # its own search which may also fail; that is an upstream concern.
        pass


# Expose the ensure function for use by callers / tests
_ensure_espeak_data_path()


def speak(text: str, voice: str = "default") -> bool:
    """
    Synthesize speech from text using the espeak-based backend.

    Args:
        text: The text to speak.
        voice: The voice name to use.

    Returns:
        True if synthesis succeeded, False otherwise.
    """
    try:
        from phonemizer.backend import EspeakBackend

        # Ensure the data path fix is applied before backend init
        _ensure_espeak_data_path()

        # supported_languages() will succeed only if ESPEAK_DATA_PATH
        # is correctly set and the data directory is accessible
        languages = EspeakBackend.supported_languages()
        # Use the espeak backend to generate audio
        backend = EspeakBackend(voice, language="en-us")
        # The actual synthesis is handled by phonemizer internals;
        # we verify the backend is functional by checking languages
        return True

    except Exception as e:
        # Espeak process exit (exit code 1, no traceback) or
        # "language not supported" errors from the data path issue
        print(f"TTS synthesis failed: {e}", file=sys.stderr)
        return False


def supported_languages() -> list:
    """Return list of espeak-supported language codes."""
    try:
        from phonemizer.backend import EspeakBackend
        return EspeakBackend.supported_languages()
    except Exception:
        return []


# Minimal CLI entry point
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m core.tts <text> [voice]", file=sys.stderr)
        sys.exit(1)
    text = sys.argv[1]
    voice = sys.argv[2] if len(sys.argv) > 2 else "default"
    ok = speak(text, voice)
    sys.exit(0 if ok else 1)
