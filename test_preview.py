from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest

from audio_engine import AudioEngineError, _binary, _run, measure_loudness, remaster_audio
from preview import matching_gains, prepare_preview
from comparison_ui import ComparisonPanel


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def wait_for(self, predicate, seconds: float = 10) -> None:
        end = time.monotonic() + seconds
        while not predicate() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertTrue(predicate())

    def test_invalid_and_peak_limited(self) -> None:
        with self.assertRaises(AudioEngineError):
            matching_gains([dict(input_i=-float('inf'), input_tp=-float('inf'))] * 2)
        target, gains = matching_gains([dict(input_i=-10, input_tp=10), dict(input_i=-20, input_tp=-2)])
        self.assertEqual(target, -22)
        self.assertEqual(gains, [-12, -2])

    def test_audio_playback_plots_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            a, b = [Path(folder) / name for name in ('원본 A.wav', '결과 B.wav')]
            _run([_binary('ffmpeg'), '-y', '-v', 'error', '-f', 'lavfi', '-i',
                  'sine=frequency=1000:duration=5:sample_rate=48000', '-ac', '2', str(a)])
            _run([_binary('ffmpeg'), '-y', '-v', 'error', '-i', str(a), '-af', 'volume=6dB', str(b)])
            before = a.read_bytes()
            with self.assertRaises(AudioEngineError):
                remaster_audio(str(a), str(a))
            session = prepare_preview(str(a), str(b))
            directory = session.paths[0].parent
            try:
                levels = [float(measure_loudness(str(p))['input_i']) for p in session.paths]
                self.assertLess(abs(levels[0] - levels[1]), 0.15)
                self.assertLess(abs(levels[0] - session.target), 0.15)
                self.assertEqual(a.read_bytes(), before)
                self.assertAlmostEqual(session.gains[1] - session.gains[0], -6, delta=.1)
                for plot in session.plots:
                    self.assertLessEqual(len(plot['low']), 1200)
                    self.assertAlmostEqual(plot['frequency'][np.argmax(plot['db'])], 1000, delta=10)
                    self.assertAlmostEqual(plot['duration'], 5, delta=.01)
                panel = ComparisonPanel()
                panel.set_session(session)
                self.wait_for(lambda: all(p.isSeekable() for p in panel.players))
                panel.seek_to(1800)
                panel.switch(1)
                self.assertAlmostEqual(panel.players[1].position(), 1800, delta=100)
                self.assertNotEqual(panel.players[1].playbackState(), QMediaPlayer.PlaybackState.PlayingState)
                panel.toggle()
                self.wait_for(lambda: panel.players[1].position() > 1900)
                position = panel.players[1].position()
                panel.switch(0)
                self.assertAlmostEqual(panel.players[0].position(), position, delta=150)
                self.assertEqual(panel.players[0].playbackState(), QMediaPlayer.PlaybackState.PlayingState)
                for _ in range(6):
                    panel.switch(1 - panel.active)
                panel.show()
                QTest.qWait(50)
                self.assertFalse(panel.grab().isNull())
                panel.clear()
                panel.close()
                self.assertFalse(directory.exists())
            finally:
                session.cleanup()

    def test_failure_cleans_partial_files(self) -> None:
        from preview import PreviewSession
        session = PreviewSession()
        directory = session.paths[0].parent
        with patch('preview.PreviewSession', return_value=session), patch('preview.measure_loudness', side_effect=AudioEngineError('bad')):
            with self.assertRaises(AudioEngineError):
                prepare_preview('bad', 'bad')
        self.assertFalse(directory.exists())

    def test_window_worker_lifetime_and_deferred_close(self) -> None:
        from main import MainWindow, Worker
        with patch.object(MainWindow, '_check_environment'):
            window = MainWindow()
        results = []
        def slow_job(progress=None):
            time.sleep(.15)
            return 'finished'
        window.show()
        window._start(Worker(slow_job), results.append)
        window.set_input_file('unexpected.wav')
        self.assertIsNone(window.input_path)
        self.assertFalse(window.choose_button.isEnabled())
        window.close()
        self.assertTrue(window.closing)
        self.assertTrue(window.isVisible())
        self.wait_for(lambda: window.thread is None)
        self.assertEqual(results, ['finished'])
        self.assertIsNone(window.worker)
        self.assertFalse(window.isVisible())


if __name__ == '__main__':
    unittest.main()
