from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from ..detection import DEFAULTS, Settings
from ..media import Video
from ..report import save_report
from ..review import save_review
from .widgets import button, label, row


class Preferences(QDialog):
    def __init__(self, parent, settings: Settings):
        super().__init__(parent)
        self.setWindowTitle("Настройки анализа")
        self.setMinimumWidth(460)
        base = QVBoxLayout(self)
        base.setContentsMargins(24, 22, 24, 24)
        base.setSpacing(18)
        base.addWidget(label("Пороги обнаружения", "panelTitle"))
        base.addWidget(
            label(
                "Изменения применяются сразу ко всей записи.\nОни действуют до закрытия программы.",
                "secondary",
            )
        )
        form = QFormLayout()
        form.setSpacing(14)
        self.fields = {}
        for name, title, top, step, unit in [
            ("min_duration", "События длительностью от", 60, 0.125, " с"),
            ("dark", "Тёмный кадр: яркость до", 254, 1, ""),
            ("bright", "Пересвет: яркость от", 255, 1, ""),
            ("sharpness", "Размытие: резкость ниже", 5000, 1.0, ""),
            ("change", "Зависание: изменилось до", 100, 0.01, "%"),
        ]:
            spin = QSpinBox() if isinstance(step, int) else QDoubleSpinBox()
            if isinstance(spin, QDoubleSpinBox):
                spin.setDecimals(3 if name == "min_duration" else 2)
            spin.setRange(step if name == "min_duration" else 0, top)
            spin.setSuffix(unit)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setSingleStep(step)
            spin.setValue(getattr(settings, name))
            spin.setAccessibleName(title)
            self.fields[name] = spin
            controls = row(5)
            controls.addWidget(spin, 1)
            for sign, action, tip in [
                ("−", spin.stepDown, "Уменьшить"),
                ("+", spin.stepUp, "Увеличить"),
            ]:
                change = button("", sign, action, style="step", tip=tip)
                change.setAccessibleName(f"{tip}: {title}")
                change.setFixedSize(32, 32)
                change.setAutoRepeat(True)
                controls.addWidget(change)
            form.addRow(title, controls)
        base.addLayout(form)
        self.hint = label(
            "Чем выше порог резкости, тем больше сцен будут\nотмечены как размытые.", "secondary"
        )
        base.addWidget(self.hint)
        actions = row()
        actions.addWidget(button("reset", "Сбросить", self.reset, style="ghost"))
        actions.addStretch()
        actions.addWidget(button("", "Отмена", self.reject))
        actions.addWidget(button("", "Применить", self.validate, style="primary"))
        base.addLayout(actions)

    def reset(self):
        for name, spin in self.fields.items():
            spin.setValue(getattr(DEFAULTS, name))

    def validate(self):
        if self.fields["dark"].value() >= self.fields["bright"].value():
            self.hint.setText("Порог тёмного кадра должен быть ниже порога пересвета.")
            self.hint.setStyleSheet("color: #ff797b;")
            return
        self.settings = Settings(**{key: spin.value() for key, spin in self.fields.items()})
        self.accept()


def export_dialog(parent, video: Video, settings: Settings):
    review = "Интерактивный разбор (*.html)"
    filters = f"Отчёт HTML (*.html);;{review};;Таблица CSV (*.csv);;Данные JSON (*.json)"
    filename, choice = QFileDialog.getSaveFileName(
        parent,
        "Сохранить отчёт без кадров и имени видео",
        "framewatch-report",
        filters,
        options=QFileDialog.Option.DontConfirmOverwrite,
    )
    if not filename:
        return
    path = Path(filename)
    if not path.suffix:
        path = path.with_suffix(choice.split("*")[-1].rstrip(")"))
    try:
        if choice == review:
            save_review(path, video, settings)
        else:
            save_report(path, video, settings)
    except FileExistsError:
        QMessageBox.warning(parent, "Файл уже существует", "Укажите новое имя для отчёта.")
    except (OSError, ValueError) as exc:
        QMessageBox.warning(parent, "Отчёт не сохранён", str(exc))
    else:
        message = QMessageBox(parent)
        message.setWindowTitle("Отчёт сохранён")
        message.setText("Отчёт готов")
        text = str(path)
        if choice == review:
            text += "\n\nОткройте HTML в браузере. Для сравнения кадров подключите исходную запись."
        message.setInformativeText(text)
        reveal = message.addButton("Открыть папку", QMessageBox.ButtonRole.ActionRole)
        message.addButton("Готово", QMessageBox.ButtonRole.AcceptRole)
        message.exec()
        if message.clickedButton() == reveal:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def instructions(parent) -> bool:
    dialog = QDialog(parent)
    dialog.setWindowTitle("FrameWatch · Справка")
    dialog.setFixedWidth(520)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(25, 22, 25, 24)
    layout.setSpacing(16)
    layout.addWidget(label("Как проверить запись", "panelTitle"))
    text = label(
        "Откройте локальный файл или перетащите в окно. Программа анализирует до восьми кадров в секунду. "
        "Звуковая дорожка не воспроизводится.\n\n"
        "Нажмите на событие, чтобы перейти в середину фрагмента. «Сравнить» покажет слева кадр за полсекунды до события. "
        "Перетащите границу мышью. Для события с нулевой отметки сравнение недоступно.\n\n"
        "На графике можно выбрать яркость (0–255), резкость (дисперсию лапласиана) или долю пикселей, "
        "изменившихся более чем на 5 уровней яркости. Пики графиков движения и резкости ограничены для читаемости. "
        "Числа показывают измеренные значения.\n\n"
        "События требуют проверки: неподвижная сцена может выглядеть как зависание, а однотонная стена как размытие. "
        "Фильтр меняет только список. Отчёт включает все события без имени файла, пути и кадров.\n\n"
        "Пробел: пауза или просмотр. Стрелки: по одному кадру.\n"
        "C: сравнение. L: повтор события. F: полный экран.\n"
        "Ctrl+O: открыть. Ctrl+E: отчёт. Esc: выйти из режима.",
    )
    text.setWordWrap(True)
    layout.addWidget(text)
    credit = label(
        "Демо: Roundabout 14 61, Wikideas1, CC0. Сбои добавлены для проверки.", "secondary"
    )
    credit.setWordWrap(True)
    layout.addWidget(credit)
    actions = row()
    actions.addWidget(button("movie", "Открыть демо", dialog.accept))
    actions.addStretch()
    actions.addWidget(button("", "Понятно", dialog.reject, style="primary"))
    layout.addLayout(actions)
    return bool(dialog.exec())
