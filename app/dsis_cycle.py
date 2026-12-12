"""Run one DSIS-I pair for an ordered class list, with durable checkpoints."""
import json
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from . import dsis_session, lab_itu500 as lab, reporting


def identity(name):
    return ' '.join(name.split()).casefold()


def roster(text, author, recorded=()):
    names = [line.strip() for line in text.splitlines() if line.strip()]
    seen = set()
    for name in names:
        key = identity(name)
        if len(name) > 80:
            raise ValueError('Длина имени или кода ограничена 80 символами.')
        if key == identity(author):
            raise ValueError('Исключите автора работы из списка участников.')
        if key in seen:
            raise ValueError(f'Участник «{name}» указан дважды.')
        seen.add(key)
    if len(names) < 3:
        raise ValueError('Нужны минимум три разных одногруппника, кроме автора.')
    missing = [code for code in recorded if identity(code) not in seen]
    if missing:
        raise ValueError('Уже есть ответы для этой пары. Верните в список коды ' +
                         ', '.join(missing) + ' или начните новую сессию.')
    return names


def save_plan(path, names, external):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps({'participants': names, 'powerpoint': external},
                               ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def load_plan(path, recorded):
    plan = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    names = list(plan.get('participants', []))
    known = {identity(name) for name in names}
    names.extend(code for code in recorded if identity(code) not in known)
    return names, plan.get('powerpoint', True)


def label(text):
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setText(text)
    return widget


class Setup(QDialog):
    def __init__(self, page, cfg, mode, names, external, recorded):
        super().__init__(page)
        self.setWindowTitle('ЛР № 3 · Провести всю работу')
        self.resize(680, 590)
        layout = QVBoxLayout(self)
        layout.addWidget(label('1. Проверьте исходные данные   →   2. Проведите показы   →   3. Получите отчёт'))
        links = QLabel('<a href="https://www.itu.int/rec/R-REC-BT.500-15-202305-I/en">Методика ITU-R BT.500-15</a>'
                       '   ·   <a href="https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-BT.2245-10-2022-PDF-E.pdf">'
                       'Рекомендуемые сцены BT.2245-10</a>')
        links.setOpenExternalLinks(True)
        layout.addWidget(links)
        form = QFormLayout()
        layout.addLayout(form)
        self.author = QLineEdit(cfg.get('student_name',''))
        self.group = QLineEdit(cfg.get('student_group',''))
        form.addRow('Автор работы', self.author)
        form.addRow('Группа', self.group)
        form.addRow('Эталон', label(cfg['origin'] or Path(cfg['reference']).name))
        form.addRow('Тест', label(mode + (' · '+Path(cfg['tested']).name if cfg.get('tested') else '')))
        form.addRow('Условия', label(' · '.join(cfg[k] for k in ('display','distance','lighting'))))
        self.method = QComboBox()
        self.method.addItems(['PowerPoint · открыть PPTX и нажать F5', 'Встроенный полноэкранный показ'])
        self.method.setCurrentIndex(0 if external else 1)
        form.addRow('DSIS, вариант I', self.method)
        layout.addWidget(label('Эталон 10 с → серый фон 3 с → тест 10 с → оценка 11 с. '
                               'Презентация создаётся в обоих режимах.'))
        layout.addWidget(label('Одногруппники · по одному имени или коду в строке. '
                               'Указанные обозначения попадут в отчёт. Для анонимности используйте коды.'))
        self.people = QPlainTextEdit()
        self.people.setPlaceholderText('Н1\nН2\nН3')
        self.people.setPlainText('\n'.join(names))
        layout.addWidget(self.people,1)
        self.status = label('')
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        back = QPushButton('Вернуться к настройкам')
        back.clicked.connect(self.reject)
        row.addWidget(back)
        self.start = QPushButton()
        self.start.setObjectName('primaryRun')
        self.start.clicked.connect(self.accept)
        row.addWidget(self.start)
        self.recorded = recorded
        for widget in (self.people, self.author, self.group):
            widget.textChanged.connect(self.validate)
        self.method.currentIndexChanged.connect(self.validate)
        self.validate()

    def validate(self):
        try:
            if not self.author.text().strip() or not self.group.text().strip():
                raise ValueError('Заполните ФИО автора и группу для титульного листа.')
            self.names = roster(self.people.toPlainText(), self.author.text(), self.recorded)
        except ValueError as exc:
            self.start.setEnabled(False)
            self.start.setText('Начать работу')
            self.status.setText(str(exc))
            return
        pending = [n for n in self.names if identity(n) not in self.recorded]
        self.status.setText(f'Участников — {len(self.names)}. Уже ответили — {len(self.recorded)}. '
                            f'Осталось — {len(pending)}.')
        action = 'Открыть PPTX' if self.method.currentIndex()==0 else 'Начать показ'
        self.start.setText(action+' · '+pending[0][:28] if pending else 'Сформировать итоговый отчёт')
        self.start.setEnabled(True)


class Turn(QDialog):
    """Opaque handoff between viewers. Never display the other answers."""
    def __init__(self, page, name, number, total, external):
        super().__init__(page)
        self.setWindowTitle('DSIS I')
        self.setScreen(page.screen())
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.score = None
        layout = QVBoxLayout(self)
        layout.addStretch()
        self.title = label(f'Участник {number} из {total}   ·   {name}')
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet('font-size: 25px; font-weight: bold;')
        layout.addWidget(self.title)
        self.hint = label('Посмотрите эталон и изменённое изображение. Оцените, насколько мешают искажения.\n'
                          '5 — незаметно, 4 — заметно, но не раздражает, 3 — слегка раздражает, '
                          '2 — раздражает, 1 — очень сильно раздражает.')
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.hint)
        self.begin = QPushButton('Открыть презентацию' if external else 'Начать показ')
        self.begin.setObjectName('primaryRun')
        self.begin.setMinimumHeight(58)
        self.begin.clicked.connect(self.accept)
        layout.addWidget(self.begin)
        self.scores = QHBoxLayout()
        layout.addLayout(self.scores)
        pause = QPushButton('Приостановить и сохранить результаты')
        pause.clicked.connect(self.reject)
        layout.addWidget(pause)
        layout.addStretch()

    def external_score(self, deck):
        self.begin.hide()
        self.hint.setText('В PowerPoint нажмите F5, затем пробел. По окончании вернитесь в LabSuite.\n'
                          'Выберите записанный балл только после полного просмотра. Время ответа не проверяется.')
        for grade, text in lab.SCALE.items():
            button = QPushButton(f'{grade}\n'+text.replace('но ', 'но\n').replace('сильно ', 'сильно\n'))
            button.setMinimumHeight(90)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False,g=grade:self.choose(g))
            self.scores.addWidget(button)
        # Let the full-screen voting window take focus before opening PowerPoint.
        self.opened = False
        def launch():
            self.opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(deck)))
            if not self.opened:
                self.reject()
        QTimer.singleShot(0, self, launch)
        accepted = self.exec()
        if not self.opened:
            raise OSError('Не удалось открыть PPTX. Проверьте программу для презентаций или выберите встроенный показ.')
        if accepted:
            return self.score
        return None

    def choose(self, score):
        self.score = score
        self.accept()


def show_one(page, name, number, total, first, external, deck, ref, test):
    from .ui import TimedDSIS
    turn = Turn(page, name, number, total, external)
    try:
        if not first and not turn.exec():
            return None
        if external:
            score = turn.external_score(deck)
            return None if score is None else (score, 'ручной ввод после F5', None)
        dialog = TimedDSIS(ref, test, page)
        dialog.setScreen(page.screen())
        dialog.setWindowState(Qt.WindowState.WindowFullScreen)
        try:
            if dialog.exec() and dialog.score is not None:
                return dialog.score, 'встроенный показ DSIS', dialog.late
        finally:
            dialog.deleteLater()
    finally:
        turn.deleteLater()
    return None


def run(page):
    if page.busy:
        return
    try:
        _run(page)
    except Exception as exc:
        QMessageBox.warning(page, 'Цикл приостановлен', str(exc)+'\nУже записанные ответы сохранены.')


def _run(page):
    controller = page.controller
    page.select_operation('full')
    if not page.controller.reference.path():
        page.controller.reference._browse()
        if not page.controller.reference.path():
            return
    cfg = {**page.configuration(), **controller.report_config()}
    missing = [title for key,title in [('display','экран'),('lighting','освещение'),('distance','расстояние'),
                                        ('origin','источник изображения')] if not cfg[key]]
    if missing:
        page.focus_conditions()
        raise ValueError('Укажите условия показа — '+', '.join(missing))
    ref, test, mode = lab.stimuli(cfg)
    if np.array_equal(ref,test):
        raise ValueError('Изображения совпадают. Измените степень искажения или тестовый файл.')
    pair = lab.pair_id(ref,test)
    cfg['shown_pair'] = pair
    folder = page.session_folder
    plan = folder/f'участники_{pair}.json'
    if folder.exists():
        dsis_session.verify_session(folder,page.session_id)
    rows = lab.votes(cfg,pair)[0] if folder.exists() else []
    recorded = {identity(r['наблюдатель']): r['наблюдатель'] for r in rows}
    names, external = load_plan(plan, recorded.values())
    if not plan.exists() and controller.observer.isModified():
        code = controller.observer.text().strip()
        if code and identity(code) not in recorded:
            names.append(code)
    setup = Setup(page,cfg,mode,names,external,recorded)
    try:
        if not setup.exec():
            return
        names = setup.names
        external = setup.method.currentIndex()==0
        for key, edit in [('student_name',setup.author),('student_group',setup.group)]:
            value = edit.text().strip()
            controller.settings.setValue('report/'+key,value)
            profile = getattr(page.window(),'profile_fields',{})
            if key in profile:
                profile[key].setText(value)
            cfg[key] = value
    finally:
        setup.deleteLater()
    reporting.render_template(reporting.template_for('ITU500',cfg).read_text(encoding='utf-8-sig'),
                              dict.fromkeys(reporting.FIELD_NAMES,''))
    dsis_session.ensure_session(folder,page.session_id)
    controller.settings.setValue(dsis_session.SESSION_KEY,page.session_id)
    controller.settings.setValue('workflow/output/ITU500',page.output.text().strip())
    page.save_state()
    controller.settings.sync()
    save_plan(plan,names,external)
    page.show_votes.setChecked(False)
    page.result_tabs.setCurrentWidget(page.session)
    output = lab.io.ensure(folder/'полный отчет'/pair)
    deck = lab.prepare_deck(output,ref,test,reuse=bool(rows))
    page.result_status.setText('Показ DSIS по списку участников')
    first = True
    count = len(recorded)
    for name in names:
        if identity(name) in recorded:
            continue
        answer = show_one(page,name,count+1,len(names),first,external,deck,ref,test)
        if answer is None:
            break
        score, source, late = answer
        lab.record_vote(cfg,name,score,source=source,late=late)
        count += 1
        first = False
    cfg['cycle_size'] = len(names)
    controller.start(lab.run_all,cfg)
