"""Detection of the external JavaScript runtime yt-dlp needs.

YouTube requires an external JS runtime to solve its challenges; without one
yt-dlp fails with ``HTTP Error 403: Forbidden``. This lives in ``adapters``
because it is a property of the yt-dlp invocation, not of environment repair:
the argument builder must not import the services layer to ask.
"""

import shutil

# Ordered by preference, as ``(binary on PATH, yt-dlp runtime name)`` pairs.
# ``deno`` is enabled by yt-dlp by default, so only node/quickjs need an explicit
# ``--js-runtimes`` flag. QuickJS ships a binary named ``qjs`` but yt-dlp only
# accepts the runtime key ``quickjs``, so the two names must not be conflated.
JS_RUNTIMES: tuple[tuple[str, str], ...] = (
    ("deno", "deno"),
    ("node", "node"),
    ("quickjs", "quickjs"),
    ("qjs", "quickjs"),
    ("bun", "bun"),
)


def detect_js_runtime() -> str | None:
    """Return the yt-dlp runtime name of the first supported JS runtime on PATH."""
    for binary, runtime in JS_RUNTIMES:
        if shutil.which(binary):
            return runtime
    return None


def js_runtimes_flag() -> list[str]:
    """Return the ``--js-runtimes`` args for the detected runtime.

    Empty when no runtime is found or when the runtime is deno (already enabled
    by yt-dlp by default).
    """
    runtime = detect_js_runtime()
    if runtime and runtime != "deno":
        return ["--js-runtimes", runtime]
    return []
