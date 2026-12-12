"""Rendered report preview, notes and opening existing result folders."""
from __future__ import annotations
import base64
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QImage, QDesktopServices, QTextDocument, QTextCursor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QLineEdit, QFileDialog, QTabWidget, QPlainTextEdit, QTextBrowser, QDialogButtonBox,
    QMessageBox, QInputDialog, QGroupBox)
from . import reporting
from .report_html import render_html, export_html
from .report_sources import report_folders, load_context


class ReportPreview(QTextBrowser):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(self.open_link)
        self.folder = None
        self.status = {}

    def open_link(self, url):
        if url.isRelative() and self.folder:
            url = QUrl.fromLocalFile(str(self.folder) + '/').resolved(url)
        QDesktopServices.openUrl(url)

    def loadResource(self, kind, url):
        if kind == QTextDocument.ResourceType.ImageResource and url.scheme() == 'data':
            try:
                return QImage.fromData(base64.b64decode(url.toString().split(',', 1)[1]))
            except (ValueError, IndexError):
                return QImage()
        if url.scheme() in ('http', 'https'):
            return None
        return super().loadResource(kind, url)

    def show_report(self, report):
        report = Path(report)
        self.folder = report.parent
        html, self.status = render_html(report.read_text(encoding='utf-8-sig'), report.parent)
        self.document().setBaseUrl(QUrl.fromLocalFile(str(report.parent) + '/'))
        self.setHtml(html)
        self.fit_images()
        self.moveCursor(QTextCursor.MoveOperation.Start)
        return self.status

    def fit_images(self):
        width = max(120, self.viewport().width() - 40)
        block = self.document().begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    fmt = fragment.charFormat().toImageFormat()
                    image = self.document().resource(QTextDocument.ResourceType.ImageResource, QUrl(fmt.name()))
                    if isinstance(image, QImage) and not image.isNull():
                        scaled = min(width, image.width())
                        fmt.setWidth(scaled)
                        fmt.setHeight(image.height() * scaled / image.width())
                        cursor = QTextCursor(self.document())
                        cursor.setPosition(fragment.position())
                        cursor.setPosition(fragment.position()+fragment.length(), QTextCursor.MoveMode.KeepAnchor)
                        cursor.setCharFormat(fmt)
                iterator += 1
            block = block.next()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_images()


class ReportDialog(QDialog):
    saved = Signal(dict)
    NOTE_LABELS = [('hypothesis','Предварительный вывод'), ('observations','Наблюдения'),
                   ('conditions','Условия опыта'), ('conclusions','Выводы'),
                   ('answers','Вопросы и ответы'), ('sources','Источники')]

    def __init__(self, lab, folder=None, defaults=None, parent=None):
        super().__init__(parent)
        self.lab = str(lab); self.defaults = defaults or {}; self.folder = None
        self.config = {}; self.context = {}; self.report = None; self.group_files = []
        self.setWindowTitle('LabSuite · Отчёт')
        screen=self.screen().availableGeometry()
        self.resize(min(1200,screen.width()-40), min(850,screen.height()-65))
        layout = QVBoxLayout(self)
        row = QHBoxLayout(); layout.addLayout(row)
        row.addWidget(QLabel('Результаты'))
        self.folder_input = QLineEdit(); self.folder_input.setReadOnly(True); row.addWidget(self.folder_input, 1)
        btn = QPushButton('Выбрать папку…'); btn.clicked.connect(self.choose_folder); row.addWidget(btn)
        btn = QPushButton('Файл отчёта…'); btn.clicked.connect(self.choose_report); row.addWidget(btn)
        self.status_label = QLabel('Выберите сохранённую папку полного отчёта. Шаблон оформления задаётся в основном окне.')
        self.status_label.setWordWrap(True); layout.addWidget(self.status_label)
        self.tabs = QTabWidget(); layout.addWidget(self.tabs, 1)
        self.preview = ReportPreview(); self.tabs.addTab(self.preview, 'Предпросмотр отчёта')
        self.notes_tabs = QTabWidget(); self.tabs.addTab(self.notes_tabs, 'Текст и выводы')
        self.editors = {}
        for key, title in self.NOTE_LABELS:
            editor = QPlainTextEdit(); self.notes_tabs.addTab(editor, title); self.editors[key] = editor
        self.group_box = QGroupBox('Сравнение с другими студентами — необязательно')
        self.group_box.setCheckable(True); self.group_box.setChecked(False)
        self.group_box.setVisible(self.lab == 'FFmpeg')
        group_layout = QVBoxLayout(self.group_box)
        group_layout.addWidget(QLabel('Для собственного отчёта CSV выбирать не нужно.\nЗдесь можно добавить таблицы измерений других студентов для сравнения FFmpeg.'))
        self.group_label = QLabel('Дополнительные таблицы не выбраны'); group_layout.addWidget(self.group_label)
        self.group_button = QPushButton('Добавить таблицы других студентов…')
        self.group_button.clicked.connect(self.choose_group); group_layout.addWidget(self.group_button)
        self.group_box.toggled.connect(self.group_label.setVisible)
        self.group_box.toggled.connect(self.group_button.setVisible)
        self.group_label.hide(); self.group_button.hide(); layout.addWidget(self.group_box)
        actions = QHBoxLayout(); layout.addLayout(actions)
        self.update_button = QPushButton('Обновить отчёт')
        self.update_button.clicked.connect(self.update_report); actions.addWidget(self.update_button)
        self.html_button = QPushButton('В браузере')
        self.html_button.clicked.connect(self.open_html); actions.addWidget(self.html_button)
        self.files_button = QPushButton('Открыть папку'); self.files_button.clicked.connect(self.open_folder); actions.addWidget(self.files_button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText('Закрыть')
        buttons.rejected.connect(self.reject); actions.addWidget(buttons)
        self.enable_actions(False)
        if folder:
            try: self.open_selection(folder)
            except Exception as exc: self.status_label.setText(str(exc))

    def enable_actions(self, enabled):
        for button in (self.update_button, self.html_button, self.files_button): button.setEnabled(enabled)

    def choose_folder(self):
        value = QFileDialog.getExistingDirectory(self, 'Выберите папку результатов полного отчёта', str(self.folder or ''))
        if value: self.try_open(value)

    def choose_report(self):
        value, _ = QFileDialog.getOpenFileName(self, 'Открыть готовый отчёт, не шаблон', str(self.folder or ''), 'Отчёт Markdown (*.md)')
        if value: self.try_open(value)

    def try_open(self, value):
        try: self.open_selection(value)
        except Exception as exc: QMessageBox.warning(self, 'Не удалось открыть отчёт', str(exc))

    def open_selection(self, selection):
        folders = report_folders(selection)
        if len(folders) > 1:
            value, ok = QInputDialog.getItem(self, 'Найдено несколько отчётов', 'Выберите один запуск:', [str(p) for p in folders], 0, False)
            if not ok: return
            folder = Path(value)
        else: folder = folders[0]
        context = load_context(folder, self.lab, self.defaults)
        config = dict(context['config'])
        for key in ('student_name','student_group','brigade'):
            if self.defaults.get(key): config[key] = self.defaults[key]
        # The visible template picker is authoritative, including automatic selection.
        if 'report_template' in self.defaults: config['report_template'] = self.defaults['report_template']
        self.folder = folder; self.context = context; self.config = config
        selected = Path(selection)
        self.report = selected.resolve() if selected.is_file() and selected.suffix.lower()=='.md' else folder/'ОТЧЕТ.md'
        self.folder_input.setText(str(folder))
        notes = config.get('report_notes') or {}
        for key, editor in self.editors.items(): editor.setPlainText(notes.get(key, ''))
        self.group_files = list(config.get('group_results') or [])
        self.group_box.setChecked(False)
        self.group_label.setText(f'Таблиц других студентов: {len(self.group_files)}')
        self.enable_actions(True)
        if self.report.is_file(): self.refresh_preview()
        else: self.update_report()

    def refresh_preview(self):
        status = self.preview.show_report(self.report)
        self.status_label.setText(f'Отчёт открыт. Изображений и графиков: {status["images"]}. ' +
            ('Недоступны: ' + ', '.join(status['missing']) if status['missing'] else 'Все ссылки на изображения доступны.'))
        self.tabs.setCurrentWidget(self.preview)

    def choose_group(self):
        files, _ = QFileDialog.getOpenFileNames(self, 'Дополнительные измерения других студентов', '', 'Таблицы CSV (*.csv)')
        if files:
            self.group_files = files; self.group_label.setText(f'Таблиц других студентов: {len(files)}')

    def update_report(self):
        if not self.folder: return
        try:
            cfg = {**self.config, 'report_notes': {key: editor.toPlainText() for key, editor in self.editors.items()},
                   'group_results': self.group_files if self.lab=='FFmpeg' and self.group_box.isChecked() else []}
            self.report = reporting.generate_report(self.folder, cfg, self.lab, self.context)
            self.config = cfg
            self.saved.emit({'folder':str(self.folder), 'report':str(self.report), 'config':cfg})
            self.refresh_preview()
        except Exception as exc: QMessageBox.warning(self, 'Не удалось обновить отчёт', str(exc))

    def open_html(self):
        if not self.report: return
        try:
            path, _ = export_html(self.report)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except Exception as exc: QMessageBox.warning(self, 'Не удалось открыть HTML', str(exc))

    def open_folder(self):
        if self.folder: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))
