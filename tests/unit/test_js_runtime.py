"""The yt-dlp JavaScript runtime detection."""

from youmudow.adapters import js_runtime


def test_no_runtime_returns_none(monkeypatch):
    monkeypatch.setattr(js_runtime.shutil, "which", lambda _name: None)
    assert js_runtime.detect_js_runtime() is None
    assert js_runtime.js_runtimes_flag() == []


def test_deno_needs_no_explicit_flag(monkeypatch):
    monkeypatch.setattr(
        js_runtime.shutil, "which", lambda name: "/bin/deno" if name == "deno" else None
    )
    assert js_runtime.detect_js_runtime() == "deno"
    assert js_runtime.js_runtimes_flag() == []


def test_node_is_forwarded_explicitly(monkeypatch):
    monkeypatch.setattr(
        js_runtime.shutil, "which", lambda name: "/bin/node" if name == "node" else None
    )
    assert js_runtime.js_runtimes_flag() == ["--js-runtimes", "node"]


def test_the_qjs_binary_maps_to_the_quickjs_runtime(monkeypatch):
    monkeypatch.setattr(
        js_runtime.shutil, "which", lambda name: "/bin/qjs" if name == "qjs" else None
    )
    assert js_runtime.detect_js_runtime() == "quickjs"
    assert js_runtime.js_runtimes_flag() == ["--js-runtimes", "quickjs"]
