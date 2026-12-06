"""Tests for plugin contracts, registration, and lifecycle."""

from threading import Event, Thread

import pytest

from app.plugins import (
    BasePlugin,
    PLUGIN_API_VERSION,
    PluginMetadata,
    PluginRegistry,
    PluginState,
)
from app.plugins.errors import (
    DuplicatePluginError,
    PluginCompatibilityError,
    PluginLifecycleError,
    PluginNotFoundError,
)


class SamplePlugin(BasePlugin):
    def __init__(self, plugin_id="sample.plugin", api_version=None):
        self._metadata = PluginMetadata(
            plugin_id=plugin_id,
            name="Sample Plugin",
            version="1.0.0",
            api_version=api_version or PLUGIN_API_VERSION,
        )
        self.initialize_count = 0
        self.shutdown_count = 0

    @property
    def metadata(self):
        return self._metadata

    def initialize(self):
        self.initialize_count += 1

    def shutdown(self):
        self.shutdown_count += 1


def test_metadata_normalizes_plugin_id():
    metadata = PluginMetadata(
        plugin_id=" SAMPLE.PLUGIN ",
        name=" Sample ",
        version="1.0.0",
        api_version=PLUGIN_API_VERSION,
    )

    assert metadata.plugin_id == "sample.plugin"
    assert metadata.name == "Sample"


def test_metadata_rejects_invalid_plugin_id():
    with pytest.raises(ValueError):
        PluginMetadata(
            plugin_id="../unsafe",
            name="Unsafe",
            version="1.0",
            api_version=PLUGIN_API_VERSION,
        )


def test_metadata_is_immutable():
    metadata = PluginMetadata(
        plugin_id="sample.plugin",
        name="Sample",
        version="1.0",
        api_version=PLUGIN_API_VERSION,
    )

    with pytest.raises(AttributeError):
        metadata.name = "Changed"


def test_register_does_not_initialize_plugin():
    registry = PluginRegistry()
    plugin = SamplePlugin()

    registry.register(plugin)

    assert plugin.initialize_count == 0
    assert registry.state("sample.plugin") is PluginState.REGISTERED


def test_register_rejects_duplicate_plugin_id():
    registry = PluginRegistry()
    registry.register(SamplePlugin())

    with pytest.raises(DuplicatePluginError):
        registry.register(SamplePlugin())


def test_register_rejects_incompatible_api():
    registry = PluginRegistry()
    plugin = SamplePlugin(api_version="99.0")

    with pytest.raises(PluginCompatibilityError):
        registry.register(plugin)

    assert registry.all() == ()


def test_register_rejects_non_plugin_object():
    registry = PluginRegistry()

    with pytest.raises(TypeError):
        registry.register(object())


def test_get_and_all_return_registered_plugins():
    registry = PluginRegistry()
    plugin = SamplePlugin()
    registry.register(plugin)

    assert registry.get("sample.plugin") is plugin
    assert registry.all() == (plugin,)


def test_activate_and_deactivate_lifecycle():
    registry = PluginRegistry()
    plugin = SamplePlugin()
    registry.register(plugin)

    registry.activate("sample.plugin")

    assert plugin.initialize_count == 1
    assert registry.state("sample.plugin") is PluginState.ACTIVE

    registry.deactivate("sample.plugin")

    assert plugin.shutdown_count == 1
    assert registry.state("sample.plugin") is PluginState.REGISTERED


def test_double_activation_is_rejected():
    registry = PluginRegistry()
    registry.register(SamplePlugin())
    registry.activate("sample.plugin")

    with pytest.raises(PluginLifecycleError):
        registry.activate("sample.plugin")


def test_deactivate_inactive_plugin_is_rejected():
    registry = PluginRegistry()
    registry.register(SamplePlugin())

    with pytest.raises(PluginLifecycleError):
        registry.deactivate("sample.plugin")


def test_unregister_requires_inactive_plugin():
    registry = PluginRegistry()
    registry.register(SamplePlugin())
    registry.activate("sample.plugin")

    with pytest.raises(PluginLifecycleError):
        registry.unregister("sample.plugin")

    registry.deactivate("sample.plugin")
    registry.unregister("sample.plugin")

    assert registry.all() == ()


def test_unknown_plugin_raises_not_found():
    registry = PluginRegistry()

    with pytest.raises(PluginNotFoundError):
        registry.get("missing.plugin")


def test_failed_initialization_does_not_activate_plugin():
    class FailingPlugin(SamplePlugin):
        def initialize(self):
            raise RuntimeError("Initialization failure")

    registry = PluginRegistry()
    registry.register(FailingPlugin())

    with pytest.raises(PluginLifecycleError):
        registry.activate("sample.plugin")

    assert registry.state("sample.plugin") is PluginState.REGISTERED


def test_failed_shutdown_keeps_plugin_active():
    class FailingShutdownPlugin(SamplePlugin):
        def shutdown(self):
            raise RuntimeError("Shutdown failure")

    registry = PluginRegistry()
    registry.register(FailingShutdownPlugin())
    registry.activate("sample.plugin")

    with pytest.raises(PluginLifecycleError):
        registry.deactivate("sample.plugin")

    assert registry.state("sample.plugin") is PluginState.ACTIVE


def test_concurrent_activation_is_rejected():
    entered = Event()
    release = Event()

    class BlockingPlugin(SamplePlugin):
        def initialize(self):
            self.initialize_count += 1
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("Test initialization timed out")

    registry = PluginRegistry()
    plugin = BlockingPlugin()
    registry.register(plugin)
    worker_errors = []

    def activate_in_worker():
        try:
            registry.activate("sample.plugin")
        except BaseException as exc:
            worker_errors.append(exc)

    worker = Thread(target=activate_in_worker, daemon=True)
    worker.start()

    try:
        assert entered.wait(timeout=2)
        assert registry.state("sample.plugin") is PluginState.INITIALIZING

        with pytest.raises(PluginLifecycleError):
            registry.activate("sample.plugin")

        with pytest.raises(PluginLifecycleError):
            registry.unregister("sample.plugin")
    finally:
        release.set()
        worker.join(timeout=5)

    assert not worker.is_alive()
    assert worker_errors == []
    assert plugin.initialize_count == 1
    assert registry.state("sample.plugin") is PluginState.ACTIVE


def test_concurrent_deactivation_is_rejected():
    entered = Event()
    release = Event()

    class BlockingShutdownPlugin(SamplePlugin):
        def shutdown(self):
            self.shutdown_count += 1
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("Test shutdown timed out")

    registry = PluginRegistry()
    plugin = BlockingShutdownPlugin()
    registry.register(plugin)
    registry.activate("sample.plugin")
    worker_errors = []

    def deactivate_in_worker():
        try:
            registry.deactivate("sample.plugin")
        except BaseException as exc:
            worker_errors.append(exc)

    worker = Thread(target=deactivate_in_worker, daemon=True)
    worker.start()

    try:
        assert entered.wait(timeout=2)
        assert registry.state("sample.plugin") is PluginState.SHUTTING_DOWN

        with pytest.raises(PluginLifecycleError):
            registry.deactivate("sample.plugin")

        with pytest.raises(PluginLifecycleError):
            registry.activate("sample.plugin")
    finally:
        release.set()
        worker.join(timeout=5)

    assert not worker.is_alive()
    assert worker_errors == []
    assert plugin.shutdown_count == 1
    assert registry.state("sample.plugin") is PluginState.REGISTERED
