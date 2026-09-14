from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, QUrl, Signal, Slot, Qt
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QSlider, QTabWidget, QVBoxLayout, QWidget,
)

from audio_engine import (
    PRESETS, AudioAnalysis, AudioEngineError, analyze_audio, check_environment,
    remaster_audio, save_analysis_report,
)
from comparison_ui import ComparisonPanel
from preview import prepare_preview, PreviewSession


class Worker(QObject):
    progress = Signal(int, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any):
        super().__init__()
        self.fn = fn
        self.args = args

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(*self.args, progress=lambda v, t: self.progress.emit(v, t))
            self.finished.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AI Audio Remaster v0.2")
        self.resize(980, 700)
        self.setAcceptDrops(True)
        self.input_path: str | None = None
        self.output_path: str | None = None
        self.analysis: AudioAnalysis | None = None
        self.thread: QThread | None = None
        self.worker: Worker | None = None
        self.closing = False

        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.75)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self._build_ui()
        self._check_environment()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        title = QLabel("AI 음원 리마스터링")
        title.setStyleSheet("font-size:26px;font-weight:800")
        layout.addWidget(title)
        layout.addWidget(QLabel("Suno 등 AI 생성 음원을 분석하고 자동으로 보정합니다."))

        file_row = QHBoxLayout()
        self.file_label = QLabel("음원 파일을 선택하거나 창에 드래그하세요.")
        choose = self.choose_button = QPushButton("파일 선택")
        choose.clicked.connect(self.choose_file)
        self.analyze_button = QPushButton("음질 분석")
        self.analyze_button.setEnabled(False)
        self.analyze_button.clicked.connect(self.start_analysis)
        file_row.addWidget(self.file_label, 1)
        file_row.addWidget(choose)
        file_row.addWidget(self.analyze_button)
        layout.addLayout(file_row)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        analysis_page = QWidget()
        analysis_layout = QVBoxLayout(analysis_page)
        self.summary = QLabel("분석 전")
        self.summary.setWordWrap(True)
        self.diagnosis = QPlainTextEdit()
        self.diagnosis.setReadOnly(True)
        analysis_layout.addWidget(self.summary)
        analysis_layout.addWidget(self.diagnosis, 1)
        self.tabs.addTab(analysis_page, "분석 결과")

        master_page = QWidget()
        master_layout = QVBoxLayout(master_page)
        options = QGroupBox("마스터링 설정")
        form = QFormLayout(options)
        self.preset = QComboBox()
        self.preset.addItems(PRESETS.keys())
        self.strength = QSlider()
        self.strength.setOrientation(Qt.Orientation.Horizontal)
        self.strength.setRange(0, 100)
        self.strength.setValue(60)
        form.addRow("프리셋", self.preset)
        form.addRow("보정 강도", self.strength)
        master_layout.addWidget(options)

        buttons = QHBoxLayout()
        self.master_button = QPushButton("리마스터링 실행")
        self.master_button.setEnabled(False)
        self.master_button.clicked.connect(self.start_mastering)
        original = QPushButton("원본 재생")
        original.clicked.connect(self.play_original)
        result = QPushButton("결과 재생")
        result.clicked.connect(self.play_result)
        stop = QPushButton("정지")
        stop.clicked.connect(self.player.stop)
        report = QPushButton("분석 JSON 저장")
        report.clicked.connect(self.save_report)
        for button in (self.master_button, original, result, stop, report):
            buttons.addWidget(button)
        master_layout.addLayout(buttons)
        self.master_log = QPlainTextEdit()
        self.master_log.setReadOnly(True)
        master_layout.addWidget(self.master_log, 1)
        self.tabs.addTab(master_page, "리마스터링")
        self.comparison = ComparisonPanel()
        self.comparison.prepare.clicked.connect(self.start_preview)
        for button in self.comparison.transport:
            button.clicked.connect(self.player.stop)
        self.tabs.addTab(self.comparison, "A/B · 파형 · 스펙트럼")

        progress_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress_text = QLabel("준비")
        progress_row.addWidget(self.progress, 1)
        progress_row.addWidget(self.progress_text)
        layout.addLayout(progress_row)
        self.env_label = QLabel()
        layout.addWidget(self.env_label)

    def _check_environment(self) -> None:
        self.env_label.setText("FFmpeg 환경 확인 중")
        self._start(Worker(check_environment), self.on_environment_finished)

    @Slot(object)
    def on_environment_finished(self, result: object) -> None:
        self.env_label.setText(result["version"])

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            self.set_input_file(urls[0].toLocalFile())

    @Slot()
    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "음원 선택", "", "Audio (*.wav *.flac *.mp3 *.m4a *.aac *.ogg)"
        )
        if path:
            self.set_input_file(path)

    def set_input_file(self, path: str) -> None:
        if self.thread is not None:
            return
        if Path(path).suffix.lower() not in {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg"}:
            QMessageBox.warning(self, "파일 형식", "지원되는 음원을 선택하세요.")
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.comparison.clear()
        self.comparison.prepare.setEnabled(False)
        self.summary.setText("분석 전")
        self.diagnosis.clear()
        self.master_log.clear()
        self.input_path = str(Path(path).resolve())
        self.output_path = None
        self.analysis = None
        self.file_label.setText(path)
        self.analyze_button.setEnabled(True)
        self.master_button.setEnabled(False)

    def _start(self, worker: Worker, finished: Callable[[object], None]) -> None:
        if self.thread is not None:
            return
        self.analyze_button.setEnabled(False)
        self.master_button.setEnabled(False)
        self.choose_button.setEnabled(False)
        self.comparison.prepare.setEnabled(False)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self.on_progress)
        worker.finished.connect(finished)
        worker.finished.connect(thread.quit)
        worker.failed.connect(self.on_failed)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._restore_buttons)
        self.thread = thread
        self.worker = worker
        thread.start()

    @Slot()
    def _restore_buttons(self) -> None:
        self.thread = None
        self.worker = None
        self.choose_button.setEnabled(True)
        self.analyze_button.setEnabled(bool(self.input_path))
        self.master_button.setEnabled(self.analysis is not None)
        self.comparison.prepare.setEnabled(bool(self.output_path))
        if self.closing:
            self.close()

    @Slot()
    def start_analysis(self) -> None:
        if self.input_path:
            self._start(Worker(analyze_audio, self.input_path), self.on_analysis_finished)

    @Slot(object)
    def on_analysis_finished(self, result: object) -> None:
        if not isinstance(result, AudioAnalysis):
            self.on_failed("분석 결과 형식 오류")
            return
        self.analysis = result
        self.summary.setText(
            f"LUFS {result.integrated_lufs} | True Peak {result.true_peak_dbtp} dBTP | "
            f"LRA {result.loudness_range_lu} LU | Crest {result.crest_factor_db:.1f} dB"
        )
        lines = ["[진단]", *[f"• {x}" for x in result.diagnosis], "", "[권장 보정]",
                 *[f"• {x}" for x in result.recommendations]]
        self.diagnosis.setPlainText("\n".join(lines))

    @Slot()
    def start_mastering(self) -> None:
        if not self.input_path or not self.analysis:
            return
        suggested = str(Path(self.input_path).with_name(Path(self.input_path).stem + "_remastered.wav"))
        path, selected = QFileDialog.getSaveFileName(
            self, "리마스터 음원 저장", suggested,
            "24-bit WAV (*.wav);;FLAC (*.flac);;320kbps MP3 (*.mp3)"
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".flac" if "FLAC" in selected else ".mp3" if "MP3" in selected else ".wav"
        self.player.stop()
        self.player.setSource(QUrl())
        self.comparison.clear()
        self.output_path = None
        self._start(
            Worker(remaster_audio, self.input_path, path, self.preset.currentText(), self.strength.value()),
            self.on_master_finished,
        )

    @Slot(object)
    def on_master_finished(self, result: object) -> None:
        if not isinstance(result, dict):
            self.on_failed("마스터링 결과 형식 오류")
            return
        self.output_path = str(result["output_path"])
        final = result.get("final_measurement", {})
        self.master_log.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))
        QMessageBox.information(
            self, "완료",
            f"저장 완료\n{self.output_path}\nLUFS: {final.get('input_i')} / TP: {final.get('input_tp')} dBTP"
        )

    @Slot(int, str)
    def on_progress(self, value: int, text: str) -> None:
        self.progress.setValue(value)
        self.progress_text.setText(text)

    @Slot(str)
    def on_failed(self, message: str) -> None:
        self.progress_text.setText("오류")
        QMessageBox.critical(self, "처리 오류", message)

    def play_original(self) -> None:
        self.comparison.stop()
        if self.input_path:
            self.player.setSource(QUrl.fromLocalFile(self.input_path))
            self.player.play()

    def play_result(self) -> None:
        self.comparison.stop()
        if self.output_path:
            self.player.setSource(QUrl.fromLocalFile(self.output_path))
            self.player.play()

    def start_preview(self) -> None:
        if self.input_path and self.output_path and self.thread is None:
            self.player.stop()
            self.comparison.clear()
            self._start(Worker(prepare_preview, self.input_path, self.output_path), self.on_preview_finished)

    @Slot(object)
    def on_preview_finished(self, result: object) -> None:
        if isinstance(result, PreviewSession):
            self.comparison.set_session(result)

    def closeEvent(self, event) -> None:
        if self.thread is not None:
            self.closing = True
            self.progress_text.setText("작업이 끝나면 자동으로 종료합니다.")
            event.ignore()
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.comparison.clear()
        event.accept()

    def save_report(self) -> None:
        if not self.analysis:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "분석 보고서 저장", str(Path(self.analysis.path).with_suffix(".analysis.json")), "JSON (*.json)"
        )
        if path:
            save_analysis_report(self.analysis, path)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
