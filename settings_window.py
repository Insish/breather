import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QDialog,
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QToolButton,
)

from config import limits, load_settings, save_settings


def step_button(symbol, description, step, size):
    button = QToolButton()
    button.setText(symbol)
    button.setAccessibleName(description)
    button.setAutoRepeat(True)
    button.setFixedSize(size, size)
    button.clicked.connect(step)
    return button


class SettingsWindow(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("breather settings")
        font = self.font()
        font.setPointSizeF(max(10, font.pointSizeF()))
        self.setFont(font)

        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(24, 24, 24, 24)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(12)
        self.grid.setColumnStretch(0, 1)

        settings = load_settings()
        self.fields = {}
        self.add_field(0, "Work interval", "work_seconds", settings, "sec")
        self.add_field(1, "Break duration", "break_seconds", settings, "sec")
        self.add_field(2, "Idle time", "idle_seconds", settings, "sec")
        self.add_field(3, "Screen dimming", "dim_percent", settings, "%")

        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.save)
        self.save_button.setMinimumWidth(88)
        self.grid.setRowMinimumHeight(4, 8)
        self.grid.addWidget(self.save_button, 5, 0, 1, 5, Qt.AlignmentFlag.AlignRight)

    def add_field(self, row, name, key, settings, unit):
        minimum, maximum = limits[key]
        value = settings[key]
        size = max(32, self.fontMetrics().height() + 12)
        field = QSpinBox(self)
        field.setRange(minimum, maximum)
        field.setValue(value)
        field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        digits = max(3, len(str(maximum)))
        field.setFixedSize(self.fontMetrics().horizontalAdvance("0" * digits) + 22, size)
        field.setAccessibleName(f"{name} ({unit})")

        minus = step_button("−", f"Decrease {name.lower()}", field.stepDown, size)
        plus = step_button("+", f"Increase {name.lower()}", field.stepUp, size)

        def update_buttons(number):
            minus.setEnabled(number > minimum)
            plus.setEnabled(number < maximum)

        field.valueChanged.connect(update_buttons)
        update_buttons(value)

        label = QLabel(name)
        label.setContentsMargins(0, 0, 18, 0)
        self.grid.addWidget(label, row, 0)
        self.grid.addWidget(minus, row, 1)
        self.grid.addWidget(field, row, 2)
        self.grid.addWidget(plus, row, 3)
        self.grid.addWidget(QLabel(unit), row, 4)
        self.fields[key] = field

    def values(self):
        return {key: field.value() for key, field in self.fields.items()}

    def save(self):
        try:
            save_settings(self.values())
        except OSError as error:
            QMessageBox.warning(self, "Cannot save settings", str(error))
            return
        self.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("breather")
    app.setDesktopFileName("breather")
    window = SettingsWindow()
    window.show()
    sys.exit(app.exec())
