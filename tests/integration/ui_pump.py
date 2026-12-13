"""Run the real Tk loop while waiting for the UI to settle."""

import time


def pump(window, predicate, timeout=3.0):
    """Run the real Tk main loop until predicate is true.

    The app schedules callbacks with `after()` from worker threads, which only
    works while the main thread is inside `mainloop()`; `update()` in a loop
    makes Tk drop them with "main thread is not in main loop".
    """
    root = window._root
    deadline = time.monotonic() + timeout
    state = {"settled": False}

    def check():
        try:
            settled = bool(predicate())
        except BaseException as exc:  # noqa: BLE001 - a broken predicate must not hang the loop
            state["error"] = exc
            root.quit()
            return
        if settled or time.monotonic() > deadline:
            state["settled"] = settled
            root.quit()
        else:
            root.after(10, check)

    root.after(10, check)
    root.mainloop()
    if "error" in state:
        raise state["error"]
    if not state["settled"]:
        raise AssertionError("timed out waiting for the UI to settle")
