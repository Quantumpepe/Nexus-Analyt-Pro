"""Offline tests; no app import, RPC calls or real trades.
Run: python tests/worker_supervisor.py
"""
import importlib.util
import os
from pathlib import Path
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('nexus_gunicorn_config', Path(__file__).resolve().parents[1] / 'gunicorn.conf.py')
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)

class SupervisorTests(unittest.TestCase):
    def test_default_disabled(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(config._autonomous_enabled())

    def test_enabled_values(self):
        for value in ('1', ' TRUE ', 'yes', 'on'):
            with self.subTest(value=value), patch.dict(os.environ, {'NEXUS_AUTONOMOUS_WORKERS': value}):
                self.assertTrue(config._autonomous_enabled())

    def test_disabled_values(self):
        for value in ('0', 'false', '', 'invalid'):
            with self.subTest(value=value), patch.dict(os.environ, {'NEXUS_AUTONOMOUS_WORKERS': value}):
                self.assertFalse(config._autonomous_enabled())

    def test_disabled_hook_never_imports_app(self):
        with patch.object(config, '_autonomous_enabled', return_value=False), patch.object(config.importlib, 'import_module') as importer:
            config.post_worker_init(SimpleNamespace())
            importer.assert_not_called()

    def test_already_running_hook_no_duplicate(self):
        worker = SimpleNamespace(_nexus_worker_supervisor=Mock())
        worker._nexus_worker_supervisor.is_alive.return_value = True
        with patch.object(config, '_autonomous_enabled', return_value=True), patch.object(config.importlib, 'import_module') as importer:
            config.post_worker_init(worker)
            importer.assert_not_called()

    def test_hook_starts_and_stops_thread(self):
        started = threading.Event()
        grid_started = threading.Event()
        app = SimpleNamespace(_ensure_nkr_live_worker_started=Mock(side_effect=started.set),
                              _restore_persisted_grid_autoruns=Mock(side_effect=grid_started.set))
        worker = SimpleNamespace(log=Mock())
        with patch.object(config, '_autonomous_enabled', return_value=True), patch.object(config.importlib, 'import_module', return_value=app) as importer:
            try:
                config.post_worker_init(worker)
                self.assertTrue(started.wait(2))
                self.assertTrue(grid_started.wait(2))
                original = worker._nexus_worker_supervisor
                config.post_worker_init(worker)
                self.assertIs(original, worker._nexus_worker_supervisor)
                importer.assert_called_once_with('app')
            finally:
                config.worker_exit(None, worker)
                worker._nexus_worker_supervisor.join(2)
            self.assertFalse(original.is_alive())

    def test_grid_restores_even_if_nkr_start_fails(self):
        grid_started = threading.Event()
        app = SimpleNamespace(_ensure_nkr_live_worker_started=Mock(side_effect=RuntimeError("failed")),
                              _restore_persisted_grid_autoruns=Mock(side_effect=grid_started.set))
        worker = SimpleNamespace(log=Mock())
        with patch.object(config, '_autonomous_enabled', return_value=True), patch.object(config.importlib, 'import_module', return_value=app):
            try:
                config.post_worker_init(worker)
                self.assertTrue(grid_started.wait(2))
            finally:
                config.worker_exit(None, worker)
                worker._nexus_worker_supervisor.join(2)

    def test_retry_after_failure(self):
        stop = threading.Event()
        log = Mock()
        calls = []
        def ensure():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError('private data')
            stop.set()
        config._supervise_nkr_trader(stop, log, ensure, interval=0)
        self.assertEqual(len(calls), 2)
        log.warning.assert_called_once_with('Nexus worker startup retry: %s', 'RuntimeError')

    def test_pre_stopped_loop_never_executes(self):
        stop = threading.Event()
        stop.set()
        ensure = Mock()
        config._supervise_nkr_trader(stop, Mock(), ensure, interval=0)
        ensure.assert_not_called()

    def test_exit_when_not_started(self):
        config.worker_exit(None, SimpleNamespace())

if __name__ == '__main__':
    unittest.main(verbosity=2)
