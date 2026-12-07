"""Keyboard-first searchable command palette for the desktop workspace."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True, slots=True)
class PaletteCommand:
    """One safe, already-authorized desktop action."""

    title: str
    description: str
    shortcut: str
    callback: Callable[[], None]
    category: str = "General"


class CommandPalette(QDialog):
    """Filter and launch workspace commands without leaving the keyboard."""

    def __init__(
        self,
        commands: Sequence[PaletteCommand],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._commands = tuple(commands)
        self._selected_command: PaletteCommand | None = None
        self.setWindowTitle("Command Palette")
        self.setAccessibleName("Infinity Universal Converter command palette")
        self.setModal(True)
        self.setMinimumSize(480, 320)
        self.resize(620, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(10)

        title = QLabel("Command Palette")
        title.setObjectName("commandPaletteTitle")
        root.addWidget(title)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("commandPaletteSearch")
        self.search_edit.setAccessibleName("Search commands")
        self.search_edit.setPlaceholderText("Search actions, tools, or shortcuts…")
        self.search_edit.setClearButtonEnabled(True)
        root.addWidget(self.search_edit)

        self.command_list = QListWidget()
        self.command_list.setObjectName("commandPaletteList")
        self.command_list.setAccessibleName("Available commands")
        self.command_list.setSelectionMode(
            QListWidget.SelectionMode.SingleSelection
        )
        self.command_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        root.addWidget(self.command_list, 1)

        footer = QHBoxLayout()
        self.result_count_label = QLabel()
        self.result_count_label.setObjectName("commandPaletteCount")
        footer.addWidget(self.result_count_label, 1)
        self.keyboard_hint_label = QLabel(
            "↑ ↓ Navigate   ·   Enter Run   ·   Esc Close"
        )
        self.keyboard_hint_label.setObjectName("commandPaletteHints")
        footer.addWidget(self.keyboard_hint_label)
        root.addLayout(footer)

        for index, command in enumerate(self._commands):
            shortcut_text = f"  ·  {command.shortcut}" if command.shortcut else ""
            item = QListWidgetItem(
                f"{command.title}{shortcut_text}\n{command.description}"
            )
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setToolTip(
                f"{command.category} · {command.description}"
            )
            item.setAccessibleText(
                f"{command.title}. {command.description}. {command.shortcut}"
            )
            self.command_list.addItem(item)

        self.search_edit.textChanged.connect(self._filter_commands)
        self.search_edit.returnPressed.connect(self._execute_current)
        self.command_list.itemActivated.connect(
            lambda _item: self._execute_current()
        )
        self._filter_commands("")
        self.search_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    @property
    def selected_command(self) -> PaletteCommand | None:
        """Return the accepted command; callers decide when to execute it."""
        return self._selected_command

    def _filter_commands(self, query: str) -> None:
        normalized = query.strip().casefold()
        first_visible = -1
        visible_count = 0
        for row in range(self.command_list.count()):
            item = self.command_list.item(row)
            command_index = item.data(Qt.ItemDataRole.UserRole)
            command = self._commands[int(command_index)]
            searchable = " ".join(
                (
                    command.title,
                    command.description,
                    command.shortcut,
                    command.category,
                )
            ).casefold()
            visible = not normalized or normalized in searchable
            item.setHidden(not visible)
            if visible:
                visible_count += 1
                if first_visible < 0:
                    first_visible = row
        self.result_count_label.setText(
            f"{visible_count} commands" if visible_count != 1 else "1 command"
        )
        self.command_list.setCurrentRow(first_visible)

    def _execute_current(self) -> None:
        item = self.command_list.currentItem()
        if item is None or item.isHidden():
            return
        index = int(item.data(Qt.ItemDataRole.UserRole))
        if not 0 <= index < len(self._commands):
            return
        self._selected_command = self._commands[index]
        self.accept()
