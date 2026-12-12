"""Defaults and isolated storage for interactive DSIS sessions."""
from pathlib import Path
import re
from uuid import uuid4

from PIL import Image
from PySide6.QtCore import QFile, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QLineEdit, QMessageBox

DISTANCE = '60 см (ориентировочно)'
LIGHTING = ['Комнатное рассеянное (предложено)', 'Рассеянное искусственное',
            'Дневное рассеянное', 'Смешанное', 'Приглушённое', 'Затемнённое помещение']
MARKER = '.labsuite-dsis'
SESSION_KEY = 'workflow/ITU500/session'


def screen_info(screen):
    if not screen:
        return ''
    name = ' '.join(filter(None, (screen.manufacturer(), screen.model()))) or screen.name() or 'Экран'
    size, ratio = screen.size(), screen.devicePixelRatio()
    hz = screen.refreshRate()
    resolution = f'{round(size.width()*ratio)}×{round(size.height()*ratio)}'
    return f'{name} · {resolution} · {ratio*100:g} %' + (f' · {hz:g} Гц' if hz > 0 else '')


def scene_info(filename):
    if not filename:
        return ''
    try:
        with Image.open(filename) as image:
            return f'{Path(filename).name} · {image.format} · {image.width}×{image.height} пикс.'
    except (OSError, ValueError):
        return ''


def add_conditions(page):
    fields = {
        'origin': ('Сцена и источник', 'Укажите название или ссылку на источник'),
        'display': ('Экран и масштаб системы', 'Укажите модель и разрешение'),
        'distance': ('Расстояние до экрана', 'Укажите расстояние в см'),
        'lighting': ('Освещение', 'Выберите вариант или введите свой'),
        'deviations': ('Примечания', 'При необходимости укажите обработку и отклонения'),
    }
    for key, (title, prompt) in fields.items():
        if key == 'lighting':
            widget = QComboBox(page)
            widget.setEditable(True)
            widget.addItems(LIGHTING)
            widget.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            widget.lineEdit().setPlaceholderText(prompt)
        else:
            widget = QLineEdit(page)
            widget.setPlaceholderText(prompt)
            if key == 'distance':
                widget.setText(DISTANCE)
        page.field(key, title, widget=widget)
    return tuple(fields)


def refresh_defaults(page, force=False):
    source = page.controller.reference.path()
    if force or source != getattr(page, '_scene_source', None):
        page._scene_source = source
        origin = page.fields['origin'].widget
        with QSignalBlocker(origin):
            origin.setText(scene_info(source))
    display = page.fields['display'].widget
    if force or not display.isModified():
        info = screen_info(page.screen())
        if force or info != display.text():
            with QSignalBlocker(display):
                display.setText(info)
    for key in ('origin', 'display'):
        line = page.fields[key].widget
        line.setToolTip(line.text())
        if not line.isModified():
            line.setCursorPosition(0)


def session_path(base, token):
    if not re.fullmatch('[0-9a-f]{32}', token):
        raise ValueError('Неверный идентификатор сессии')
    return Path(base).expanduser().resolve() / ('DSIS-' + token)


def ensure_session(folder, token):
    if folder.exists():
        verify_session(folder, token)
    else:
        folder.mkdir(parents=True)
        (folder/MARKER).write_text(token, encoding='ascii')


def verify_session(folder, token):
    marker = folder/MARKER
    if (folder != session_path(folder.parent, token) or folder.is_symlink()
            or folder.resolve() != folder or not marker.is_file() or marker.is_symlink()
            or marker.read_text(encoding='ascii') != token):
        raise ValueError('Не удалось подтвердить папку сессии LabSuite. Файлы оставлены на месте.')


def remove_session(folder, token, inputs):
    verify_session(folder, token)
    if any(p and Path(p).resolve().is_relative_to(folder) for p in inputs):
        raise ValueError('В папке сессии находится выбранный исходный файл. Скопируйте его в другую папку.')
    if not QFile(str(folder)).moveToTrash():
        raise OSError('Перемещение в корзину недоступно. Закройте открытые файлы или сохраните сессию.')


def finish(page, delete=False):
    if page.busy:
        return
    controller = page.controller
    try:
        folder = page.session_folder
        if delete and folder.exists():
            verify_session(folder, page.session_id)
            answer = QMessageBox.question(page, 'Удалить сессию?',
                f'Переместить в корзину всю папку текущей сессии, включая все пары, баллы, '
                f'отчёты и добавленные в неё файлы?\n\n{folder}',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            remove_session(folder, page.session_id, [controller.reference.path(), controller.tested.path()])
    except (OSError, ValueError) as exc:
        QMessageBox.warning(page, 'Сессия не удалена', str(exc))
        return
    if getattr(controller,'report_window',None):
        controller.report_window.close()
        controller.report_window = None
    controller.last_folder = controller.last_report = page.last_result = None
    controller.settings.remove('report/notes/ITU500')
    controller.settings.remove('report/last_folder/ITU500')
    page.session_id = uuid4().hex
    controller.settings.setValue(SESSION_KEY, page.session_id)
    page._building = True
    page._source_stamp = None
    controller.reference.set('')
    controller.tested.set('')
    controller.distortion.setCurrentIndex(0)
    controller.radius.setValue(1.5)
    controller.quality.setValue(50)
    controller.observer.setText('Н1')
    page.fields['distance'].widget.setText(DISTANCE)
    page.fields['lighting'].widget.setCurrentIndex(0)
    page.fields['deviations'].widget.clear()
    page.fields['score'].widget.setCurrentIndex(0)
    page.fields['confirmed'].widget.setChecked(False)
    refresh_defaults(page, force=True)
    page.pair_signature = None
    page.files.clear()
    controller.log.clear()
    controller.show_data({})
    for widget in (page.folder_button, page.report_button, controller.view_mode, controller.single_source):
        widget.setEnabled(False)
    page._building = False
    for i in (0,2,3,page.result_tabs.indexOf(page.session)):
        page.result_tabs.setTabVisible(i,False)
    page.select_operation('full')
    page.changed()
    page.result_tabs.setCurrentWidget(page.guide)
    page.result_status.setText('Новая сессия. Выберите эталон.' +
        (f' Предыдущая сохранена в {folder}' if not delete and folder.exists() else ''))
    page.save_state()
    controller.save_state()
