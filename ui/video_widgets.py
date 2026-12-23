from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtWidgets import (
    QWidget, QSizePolicy, QVBoxLayout, QSlider, QStyle, QStyleOptionSlider,
)
from PySide6.QtMultimediaWidgets import QVideoWidget


class VideoPositionSlider(QSlider):
    clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            style = self.style()
            handle = style.subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, self)
            point = event.position().toPoint()
            if not handle.contains(point):
                groove = style.subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderGroove, self)
                slider_min = groove.x()
                slider_max = groove.right() - handle.width() + 1
                position = point.x() - handle.width() // 2 - slider_min
                value = QStyle.sliderValueFromPosition(
                    self.minimum(), self.maximum(), position,
                    slider_max - slider_min, option.upsideDown,
                )
                self.setValue(value)
                super().mousePressEvent(event)
                self.clicked.emit(value)
                return
        super().mousePressEvent(event)


class ClickableVideoWidget(QVideoWidget):
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

class Keep169RatioWidget(QWidget):
    def __init__(self, video_widget, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.video_widget = video_widget
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.video_widget)

    def sizeHint(self):
        return QSize(160, 90)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.video_widget:
            return
        width = self.width()
        height = int(width * 9 / 16)
        if height > self.height():
            height = self.height()
            width = int(height * 16 / 9)
        x = (self.width() - width) // 2
        y = (self.height() - height) // 2
        self.video_widget.setGeometry(x, y, width, height)
