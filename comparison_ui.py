from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QLabel, QPushButton, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from preview import PreviewSession


class ComparisonPlot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.session: PreviewSession | None = None
        self.setMinimumHeight(240)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#141c28'))
        painter.setPen(QColor('white'))
        painter.drawText(12, 20, 'A 원본: 청록 / B 결과: 주황 · 음량 보정 후 비교')
        if not self.session:
            painter.drawText(12, 50, '리마스터링 후 비교 준비를 누르세요.')
            return
        w, h = self.width() - 70, (self.height() - 95) / 2
        painter.drawText(12, 40, '파형 ±1 (좌우 채널 최솟값/최댓값)')
        painter.drawText(12, int(h + 70), '평균 스펙트럼 · -120~0 dBFS · 20 Hz~20 kHz (로그 축)')
        for index, plot in enumerate(self.session.plots):
            color = QColor('#45c6cf' if index == 0 else '#ffab59')
            color.setAlpha(175)
            painter.setPen(QPen(color, 1))
            for j, (low, high) in enumerate(zip(plot['low'], plot['high'])):
                duration_scale = plot['duration'] / max(p['duration'] for p in self.session.plots)
                x = 45 + j * w * duration_scale / max(1, len(plot['low']) - 1)
                painter.drawLine(QPointF(x, 45 + h * (1 - high) / 2),
                                 QPointF(x, 45 + h * (1 - low) / 2))
            previous = None
            for frequency, db in zip(plot['frequency'], plot['db']):
                point = QPointF(45 + math.log(frequency / 20) / math.log(1000) * w,
                                h + 75 + min(120, max(0, -db)) / 120 * h)
                if previous is not None:
                    painter.drawLine(previous, point)
                previous = point
        painter.setPen(QColor('white'))
        painter.drawText(45, int(h + 58), f"0 s → {max(p['duration'] for p in self.session.plots):.1f} s")


class ComparisonPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.session: PreviewSession | None = None
        self.active = 0
        self.players = [QMediaPlayer(self), QMediaPlayer(self)]
        self.outputs = [QAudioOutput(self), QAudioOutput(self)]
        layout = QVBoxLayout(self)
        self.info = QLabel('비교 준비 전')
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.prepare = QPushButton('음량 맞춤 A/B 비교 준비')
        self.prepare.setEnabled(False)
        row.addWidget(self.prepare)
        self.transport = []
        for text, action in [('A 원본', lambda: self.switch(0)), ('B 결과', lambda: self.switch(1)),
                             ('재생 / 일시정지', self.toggle), ('처음으로', self.stop)]:
            button = QPushButton(text)
            button.clicked.connect(action)
            button.setEnabled(False)
            self.transport.append(button)
            row.addWidget(button)
        layout.addLayout(row)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.sliderMoved.connect(self.seek_to)
        layout.addWidget(self.seek)
        self.plot = ComparisonPlot()
        layout.addWidget(self.plot)
        for index, (player, output) in enumerate(zip(self.players, self.outputs)):
            output.setVolume(0.75)
            player.setAudioOutput(output)
            player.positionChanged.connect(lambda value, i=index: self.position_changed(i, value))
            player.mediaStatusChanged.connect(self.update_ready)
            player.seekableChanged.connect(self.update_ready)
            player.errorOccurred.connect(lambda error, message: self.info.setText(f'재생 오류: {message}'))

    def update_ready(self, *args) -> None:
        ready = self.session is not None and all(p.isSeekable() for p in self.players)
        for button in self.transport:
            button.setEnabled(ready)
        self.seek.setEnabled(ready)

    def set_session(self, session: PreviewSession) -> None:
        self.clear()
        self.session = session
        self.active = 0
        self.plot.session = session
        self.plot.update()
        self.info.setText(f'A 선택 · 기준 {session.target:.2f} LUFS · '
                          f'A {session.gains[0]:+.2f} dB / B {session.gains[1]:+.2f} dB')
        self.seek.setRange(0, int(min(p['duration'] for p in session.plots) * 1000))
        for player, path in zip(self.players, session.paths):
            player.setSource(QUrl.fromLocalFile(str(path)))

    def position_changed(self, index: int, value: int) -> None:
        if index == self.active and not self.seek.isSliderDown():
            self.seek.setValue(value)

    def switch(self, index: int) -> None:
        if not self.session or index == self.active:
            return
        old = self.players[self.active]
        position = old.position()
        playing = old.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        old.pause()
        self.active = index
        new = self.players[index]
        new.setPosition(min(position, self.seek.maximum()))
        if playing:
            new.play()
        self.info.setText(f'{"A" if index == 0 else "B"} 선택 · 기준 {self.session.target:.2f} LUFS · '
                          f'A {self.session.gains[0]:+.2f} dB / B {self.session.gains[1]:+.2f} dB')

    def toggle(self) -> None:
        player = self.players[self.active]
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            player.pause()
        elif self.session:
            player.play()

    def seek_to(self, position: int) -> None:
        self.players[self.active].setPosition(position)

    def stop(self) -> None:
        for player in self.players:
            player.stop()
        self.seek.setValue(0)

    def clear(self) -> None:
        self.stop()
        for player in self.players:
            player.setSource(QUrl())
        if self.session:
            self.session.cleanup()
        self.session = None
        self.plot.session = None
        self.plot.update()
        self.info.setText('비교 준비 전')
        self.update_ready()
