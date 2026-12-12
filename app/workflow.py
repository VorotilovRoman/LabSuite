"""An operation has explicit inputs, relevant settings and one execution button."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import csv
import re
from uuid import uuid4
from . import dsis_session, workspace_design
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QPushButton,QGroupBox,QScrollArea,QSplitter,QTabWidget,QLineEdit,
    QFileDialog,QTreeWidget,QTreeWidgetItem,QCheckBox,QAbstractItemView,QInputDialog,QButtonGroup,QToolButton,QMenu,QMessageBox)
from . import external_ops as io, lab_itu500


@dataclass
class Field:
    widget: QWidget
    label: str
    required: bool=False
    when: object=None
    file: bool=False


@dataclass
class Operation:
    key: str
    title: str
    description: str
    inputs: tuple
    parameters: tuple
    function: object
    build: object
    output: str
    validate: object=None


def numbers(value, cast=float):
    items=[cast(v.strip().replace(',','.')) for v in value.split(';') if v.strip()]
    if not items or any(v<=0 for v in items):raise ValueError('Укажите положительные числа через «;»')
    return items


class LabWorkspace(QWidget):
    transfer_requested=Signal(str)
    def __init__(self, controller):
        super().__init__()
        self.controller=controller;controller.guided=True;controller.setParent(self);controller.hide()
        self.fields={};self.operations=[];self.busy=False;self._building=False
        self.last_result=None
        self.setup_operations()
        self.setObjectName('workspace')
        self.by_key={op.key:op for op in self.operations}
        self._operation=self.by_key['full']
        layout=QVBoxLayout(self);layout.setContentsMargins(2,12,2,4)
        split=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(split,1)
        split.setChildrenCollapsible(False)
        controls=QWidget();column=QVBoxLayout(controls);column.setContentsMargins(0,0,8,0)
        controls.setMinimumWidth(325)
        modes=QHBoxLayout();column.addLayout(modes)
        self.mode_group=QButtonGroup(self)
        self.auto_mode=QPushButton('Вся работа')
        self.manual_mode=QPushButton('Вручную')
        for button in (self.auto_mode,self.manual_mode):
            button.setObjectName('mode');button.setCheckable(True)
            self.mode_group.addButton(button);modes.addWidget(button,1)
        self.operation_select=QComboBox()
        self.operation_select.setAccessibleName('Ручная операция')
        self.operation_select.setMaxVisibleItems(12)
        self.operation_select.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for op in self.operations:
            if op.key!='full':self.operation_select.addItem(op.title,op.key)
        column.addWidget(self.operation_select)
        self.auto_mode.clicked.connect(lambda:self.select_operation('full'))
        self.manual_mode.clicked.connect(lambda:self.select_operation(self.operation_select.currentData()))
        if controller.lab=='ITU500':
            self.session_id=str(controller.settings.value(dsis_session.SESSION_KEY,uuid4().hex))
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);column.addWidget(self.scroll,1)
        self.form_panel=QWidget();self.form_layout=QVBoxLayout(self.form_panel);self.form_layout.setContentsMargins(4,4,4,4)
        self.scroll.setObjectName('controls');self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.form_panel.setObjectName('formPanel')
        self.input_box=QGroupBox('Исходные данные');self.input_form=QFormLayout(self.input_box)
        self.param_box=QGroupBox('Параметры');self.param_form=QFormLayout(self.param_box)
        for form in (self.input_form,self.param_form):
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.form_layout.addWidget(self.input_box)
        self.more=QPushButton();self.more.setCheckable(True);self.more.setObjectName('fold')
        self.more.toggled.connect(lambda:self.changed(mark_stale=False));self.form_layout.addWidget(self.more)
        self.form_layout.addWidget(self.param_box)
        self.save_options=QPushButton('▸  Куда сохранить')
        self.save_options.setObjectName('fold');self.save_options.setCheckable(True)
        self.form_layout.addWidget(self.save_options)
        out_box=QWidget();out_layout=QVBoxLayout(out_box);out_layout.setContentsMargins(0,0,0,0)
        self.save_options.toggled.connect(out_box.setVisible)
        self.save_options.toggled.connect(self.expand_output)
        out_box.hide()
        row=QHBoxLayout();out_layout.addLayout(row)
        self.output=QLineEdit(str(controller.settings.value(f'workflow/output/{controller.lab}',io.result_dir(controller.lab))))
        row.addWidget(self.output,1);browse=QPushButton('Папка…');browse.clicked.connect(self.choose_output);row.addWidget(browse)
        out_hint=QLabel('Для каждого запуска создаётся отдельная папка.');out_hint.setWordWrap(True);out_layout.addWidget(out_hint)
        if controller.lab=='ITU500':
            self.browse_output=browse
            out_hint.setText('Для сессии создаётся отдельная папка. Перед сменой папки закройте сессию.')
        self.form_layout.addWidget(out_box);self.form_layout.addStretch(1);self.scroll.setWidget(self.form_panel)
        self.validation=QLabel();self.validation.setWordWrap(True);self.validation.setObjectName('validationMessage');column.addWidget(self.validation)
        row=QHBoxLayout();column.addLayout(row)
        self.run_button=QPushButton('Запустить');self.run_button.setObjectName('primaryRun');self.run_button.setMinimumHeight(42)
        self.run_button.clicked.connect(self.execute);row.addWidget(self.run_button,1)
        self.stop_button=QPushButton('Остановить');self.stop_button.setEnabled(False);self.stop_button.clicked.connect(controller.cancel);row.addWidget(self.stop_button)
        column.addWidget(controller.progressbar)
        self.stop_button.hide();controller.progressbar.hide()
        controller.progressbar.setTextVisible(False);controller.progressbar.setMaximumHeight(5)
        split.addWidget(controls)
        right=QWidget();right_layout=QVBoxLayout(right);right_layout.setContentsMargins(8,0,0,0)
        self.result_status=QLabel();self.result_status.hide()
        self.result_status.setWordWrap(True);right_layout.addWidget(self.result_status)
        if controller.lab=='ITU500':
            self.session_menu=QToolButton()
            self.session_menu.setText('Сессия')
            menu=QMenu(self.session_menu)
            self.close_session=menu.addAction('Закрыть и начать заново')
            self.close_session.triggered.connect(lambda:dsis_session.finish(self))
            self.delete_session=menu.addAction('Удалить сессию…')
            self.delete_session.triggered.connect(lambda:dsis_session.finish(self,delete=True))
            self.session_menu.setMenu(menu)
            self.session_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            summary=QHBoxLayout()
            self.conditions_summary=QLabel()
            self.conditions_summary.setWordWrap(True)
            summary.addWidget(self.conditions_summary,1)
            summary.addWidget(self.session_menu)
            right_layout.addLayout(summary)
        self.result_tabs=QTabWidget();right_layout.addWidget(self.result_tabs,1)
        self.result_tabs.setObjectName('results')
        self.result_tabs.addTab(controller.preview_panel,'Результат')
        from .ui import ImageView
        input_page=QWidget();input_page.setObjectName('inputPage');input_layout=QVBoxLayout(input_page)
        self.input_description=QLabel('Выберите исходный файл. Его содержимое появится здесь до запуска.');self.input_description.setWordWrap(True)
        input_layout.addWidget(self.input_description);self.input_preview=ImageView();input_layout.addWidget(self.input_preview,1)
        self.result_tabs.addTab(input_page,'Исходник')
        files_page=QWidget();fl=QVBoxLayout(files_page)
        self.files=QTreeWidget();self.files.setHeaderLabels(['Полученный файл','Тип']);self.files.setColumnWidth(0,300)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.files.itemDoubleClicked.connect(self.open_file);self.files.itemSelectionChanged.connect(self.update_file_action);fl.addWidget(self.files)
        self.use_file=QPushButton('Подставить в текущую операцию')
        self.use_file.clicked.connect(self.use_selected_file);fl.addWidget(self.use_file)
        self.transfer_file=QPushButton('Передать в другую работу…');self.transfer_file.setEnabled(False)
        self.transfer_file.clicked.connect(self.transfer_selected_file);fl.addWidget(self.transfer_file)
        self.result_tabs.addTab(files_page,'Файлы')
        self.result_tabs.addTab(controller.log,'Журнал')
        row=QHBoxLayout();right_layout.addLayout(row)
        self.report_button=QPushButton('Открыть отчёт');self.report_button.clicked.connect(controller.report_dialog);row.addWidget(self.report_button)
        self.folder_button=QPushButton('Папка результата');self.folder_button.clicked.connect(controller.open_folder);row.addWidget(self.folder_button)
        self.rating_button=QPushButton('Внести оценки');self.rating_button.clicked.connect(self.edit_ratings);row.addWidget(self.rating_button)
        self.existing_button=QPushButton('Другой отчёт…')
        self.existing_button.clicked.connect(self.open_saved)
        row.addStretch(1);row.addWidget(self.existing_button)
        self.context_actions=[self.report_button,self.folder_button,self.rating_button]
        for button in self.context_actions:
            button.setEnabled(False);button.hide()
        if controller.lab=='ITU500':
            self.rating_button.hide()
            self.session=QWidget()
            panel=QVBoxLayout(self.session)
            self.progress_text=QLabel()
            self.progress_text.setWordWrap(True)
            panel.addWidget(self.progress_text)
            self.log_table=QTreeWidget()
            self.log_table.setHeaderLabels(['Код','Балл','Время записи','Способ','Интервал 11 с'])
            for col,width in enumerate([70,60,165,180]):self.log_table.setColumnWidth(col,width)
            self.show_votes=QCheckBox('Показать ответы организатору')
            self.show_votes.toggled.connect(self.log_table.setVisible)
            self.log_table.hide()
            panel.addWidget(self.show_votes)
            panel.addWidget(self.log_table)
            panel.addStretch(1)
            self.result_tabs.addTab(self.session,'Участники')
            self.ppt_button=QPushButton('Открыть PPTX')
            self.ppt_button.setEnabled(False)
            self.ppt_button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ppt_path))))
            row.addWidget(self.ppt_button)
            self.word_button=QPushButton('Открыть Word')
            self.word_button.setEnabled(False)
            self.word_button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.word_path))))
            row.addWidget(self.word_button)
            self.progress_text.setText('Подготовьте материалы, затем проведите показ минимум трём одногруппникам.')
            self.context_actions.extend([self.ppt_button,self.word_button])
            self.ppt_button.hide();self.word_button.hide()
        self.guide=workspace_design.Guide(controller.lab)
        self.result_tabs.addTab(self.guide,'План работы')
        for i in range(self.result_tabs.count()-1):
            self.result_tabs.setTabVisible(i,False)
        self.result_tabs.setCurrentWidget(self.guide)
        split.addWidget(right);split.setStretchFactor(0,0);split.setStretchFactor(1,1);split.setSizes([430,850])
        controller.view_mode.setCurrentIndex(int(controller.settings.value(f'workflow/view/{controller.lab}',1)))
        controller.view_mode.setEnabled(False);controller.single_source.setEnabled(False)
        self.operation_select.currentIndexChanged.connect(lambda:self.select_operation(self.operation_select.currentData()))
        self.output.textChanged.connect(self.changed)
        controller.result_ready.connect(self.completed);controller.busy_changed.connect(self.set_busy)
        controller.operation_failed.connect(self.failed)
        for field in self.fields.values():
            widget=field.widget
            signal=next((getattr(widget,name) for name in ('changed','currentIndexChanged','valueChanged','toggled','textChanged') if hasattr(widget,name)),None)
            if signal is not None:signal.connect(self.changed)
        self._building=True;self.restore_controls();self._building=False
        if hasattr(self,'session'):
            self._scene_source=controller.reference.path() if self.value('origin') else None
            self.fields['display'].widget.setModified(controller.settings.value('workflow/ITU500/manualDisplay',False,type=bool))
            self.fields['lighting'].widget.editTextChanged.connect(self.changed)
        self.rebuild()

    @property
    def session_folder(self):
        return dsis_session.session_path(self.output.text().strip(),self.session_id)

    def showEvent(self,event):
        super().showEvent(event)
        if hasattr(self,'session'):
            win=self.window().windowHandle()
            if win and getattr(self,'_tracked_window',None)!=win:
                self._tracked_window=win
                win.screenChanged.connect(self.screen_changed)
            self.changed(mark_stale=False)

    def screen_changed(self,*_):
        self.changed(mark_stale=False)

    def focus_conditions(self):
        if 'origin' not in self.operation.parameters:
            self.select_operation('present')
        self.more.setChecked(True)
        widget=self.fields['origin'].widget
        widget.setFocus()
        self.scroll.ensureWidgetVisible(widget,0,10)

    def expand_output(self,expanded):
        self.save_options.setText(('▾' if expanded else '▸')+'  Куда сохранить')
        if expanded:
            self.form_layout.activate()
            self.scroll.ensureWidgetVisible(self.output)

    def update_actions(self):
        for button in self.context_actions:
            button.setVisible(button.isEnabled() and not self.busy)
        self.existing_button.setVisible(not self.busy)
        self.existing_button.setText('Другой отчёт…' if self.report_button.isEnabled() else 'Открыть сохранённый отчёт…')

    def save_state(self):
        prefix=f'workflow/{self.controller.lab}/'
        if hasattr(self,'session'):
            self.controller.settings.setValue(prefix+'manualDisplay',self.fields['display'].widget.isModified())
        self.controller.settings.setValue(prefix+'operation',self.operation.key)
        self.controller.settings.setValue(prefix+'manual',self.operation_select.currentData())
        self.controller.settings.setValue(f'workflow/view/{self.controller.lab}',self.controller.view_mode.currentIndex())
        for key,field in self.fields.items():
            if self.controller.lab=="ITU500" and key in ("observer","score","confirmed"):continue
            if isinstance(field.widget,QPushButton):continue
            self.controller.settings.setValue(prefix+'fields/'+key,self.value(key))

    def restore_controls(self):
        prefix=f'workflow/{self.controller.lab}/'
        for key,field in self.fields.items():
            if self.controller.lab=="ITU500" and key in ("observer","score","confirmed"):continue
            value=self.controller.settings.value(prefix+'fields/'+key,None)
            if value is None or isinstance(field.widget,QPushButton):continue
            widget=field.widget
            try:
                if field.file:widget.set(value)
                elif isinstance(widget,QComboBox):
                    index=widget.findData(value)
                    if index<0:index=widget.findText(str(value))
                    if index>=0:widget.setCurrentIndex(index)
                    elif widget.isEditable():widget.setEditText(str(value))
                elif isinstance(widget,QCheckBox):widget.setChecked(str(value).lower()=='true')
                elif hasattr(widget,'setValue'):widget.setValue(float(value) if widget.metaObject().className()=='QDoubleSpinBox' else int(float(value)))
                elif isinstance(widget,QLineEdit):widget.setText(str(value))
            except (ValueError,TypeError):pass
        key=str(self.controller.settings.value(prefix+'operation','full'))
        default='present' if self.controller.lab=='ITU500' else self.operation_select.itemData(0)
        manual=str(self.controller.settings.value(prefix+'manual',default))
        self.operation_select.blockSignals(True)
        self.operation_select.setCurrentIndex(max(0,self.operation_select.findData(manual)))
        self.operation_select.blockSignals(False)
        self.select_operation(key if key in self.by_key else 'full')

    @property
    def operation(self):
        return self._operation

    def field(self,key,label=None,required=False,when=None,widget=None):
        widget=widget or getattr(self.controller,key)
        is_file=hasattr(widget,'path')
        if isinstance(widget,QCheckBox):widget.setToolTip(widget.text())
        if is_file:
            widget.label.hide()
            widget.browse.setText('Обзор…');widget.browse.setFixedWidth(80)
            widget.input.setPlaceholderText('Путь к файлу' if required else 'Необязательно')
            widget.input.setClearButtonEnabled(True)
        self.fields[key]=Field(widget,label or key,required,when,is_file)
        return key

    def add(self,key,title,description,inputs,parameters,function,build,output,validate=None):
        self.operations.append(Operation(key,title,description,tuple(inputs),tuple(parameters),function,build,output,validate))

    def value(self,key):
        w=self.fields[key].widget
        if hasattr(w,'path'):return w.path()
        if isinstance(w,QComboBox):return w.currentData() if w.currentData() is not None else w.currentText()
        if isinstance(w,QCheckBox):return w.isChecked()
        if hasattr(w,'value'):return w.value()
        return w.text().strip()

    def active(self,key):
        predicate=self.fields[key].when
        return predicate is None or predicate()

    def select_operation(self,key):
        if self.busy:return
        if not self._building and self.operation.key==key:return
        self._operation=self.by_key[key]
        auto=key=='full'
        (self.auto_mode if auto else self.manual_mode).setChecked(True)
        self.operation_select.setVisible(not auto)
        if not auto:
            self.operation_select.blockSignals(True)
            self.operation_select.setCurrentIndex(self.operation_select.findData(key))
            self.operation_select.blockSignals(False)
        if not self._building:self.rebuild()

    def required(self,key):
        return self.fields[key].required or (key=='music' and self.operation.key=='full')

    def rebuild(self,*_):
        self._building=True
        for form in (self.input_form,self.param_form):
            while form.rowCount():
                row=form.takeRow(0)
                if row.labelItem and row.labelItem.widget():
                    row.labelItem.widget().hide();row.labelItem.widget().deleteLater()
                if row.fieldItem and row.fieldItem.widget():
                    row.fieldItem.widget().hide();row.fieldItem.widget().setParent(self.controller)
        auto=self.operation.key=='full'
        self.guide.show_operation(self.operation)
        self.result_tabs.setTabText(self.result_tabs.indexOf(self.guide),'План работы' if auto else 'Об операции')
        self.operation_select.setToolTip(self.operation.description)
        self.param_box.setTitle('' if auto else 'Параметры')
        self.more.setChecked(self.operation.key!='full')
        self.more.setVisible(self.operation.key=='full' and bool(self.operation.parameters))
        self.scroll.verticalScrollBar().setValue(0)
        for keys,form in ((self.operation.inputs,self.input_form),(self.operation.parameters,self.param_form)):
            for key in keys:
                field=self.fields[key];widget=field.widget
                if field.file:
                    widget.input.setPlaceholderText('Путь к файлу' if self.required(key) else 'Необязательно')
                if isinstance(widget,QCheckBox):
                    widget.setText(field.label)
                    form.addRow(widget)
                elif isinstance(widget,QPushButton):
                    form.addRow(widget)
                else:
                    form.addRow(field.label+(' *' if self.required(key) else ''),widget)
                widget.show()
        self.param_box.setVisible(bool(self.operation.parameters));self.input_box.setVisible(bool(self.operation.inputs))
        self._building=False;self.changed()
        self.result_tabs.setCurrentIndex(1 if self.result_tabs.isTabVisible(1) else self.result_tabs.indexOf(self.guide))

    def configuration(self):
        for key in self.operation.inputs:
            field=self.fields[key]
            if not self.active(key):continue
            value=self.value(key)
            if self.required(key) and not value:raise ValueError('Заполните поле «'+field.label+'»')
            if field.file and value and not Path(value).is_file():raise ValueError('Файл не найден: '+str(value))
        if not self.output.text().strip():raise ValueError('Выберите папку сохранения')
        config=self.operation.build()
        if hasattr(self,'session'):
            dsis_session.refresh_defaults(self)
            config.update({k:self.value(k) for k in ('display','origin')})
            config['output']=str(self.session_folder)
        else:
            config['output']=self.output.text().strip()
        if self.operation.validate:self.operation.validate(config)
        return config

    def changed(self,*_,mark_stale=True):
        if self._building:return
        if hasattr(self,'session'):
            dsis_session.refresh_defaults(self)
            self.conditions_summary.setVisible('origin' in self.operation.parameters)
            self.conditions_summary.setText('  ·  '.join(self.value(k) or default for k,default in (
                ('display','Укажите монитор'),('distance','Укажите расстояние'),('lighting','Выберите освещение'))))
            if mark_stale:self.show_votes.setChecked(False)
            locked=bool(self.output.text().strip()) and self.session_folder.exists()
            self.output.setReadOnly(locked)
            self.browse_output.setEnabled(not locked)
            self.delete_session.setEnabled(locked and not self.busy)
            signature=tuple(self.value(k) for k in ('reference','tested','distortion','radius','quality'))+(self.output.text(),)
            if signature!=getattr(self,'pair_signature',None):
                self.pair_signature=signature
                self.log_table.clear()
                if not self.controller.observer.isModified():self.controller.observer.setText('Н1')
                self.progress_text.setText('Подготовьте материалы или пересчитайте статистику, чтобы загрузить журнал этой пары.')
                self.ppt_button.setEnabled(False)
                self.word_button.setEnabled(False)
                self.fields['confirmed'].widget.setChecked(False)
                self.fields['score'].widget.setCurrentIndex(0)
            if self.sender() in (self.controller.observer,self.fields['score'].widget):
                self.fields['confirmed'].widget.setChecked(False)
        for form,keys in ((self.input_form,self.operation.inputs),(self.param_form,self.operation.parameters)):
            for index,key in enumerate(keys):form.setRowVisible(index,self.active(key))
        inputs=[str(self.value(key)) for key in self.operation.inputs if self.active(key) and self.fields[key].file and self.value(key)]
        auto=self.operation.key=='full'
        group='Условия показа' if hasattr(self,'session') else 'Дополнительные параметры'
        self.more.setText(('▾  ' if self.more.isChecked() else '▸  ')+group)
        self.param_box.setVisible(bool(self.operation.parameters) and (not auto or self.more.isChecked()))
        self.save_options.setToolTip(self.output.text())
        try:
            self.configuration();message='';valid=True
        except (ValueError,TypeError,KeyError) as exc:
            message=str(exc);valid=False
            if not self.output.text().strip():self.save_options.setChecked(True)
        if auto and not valid and self.output.text().strip():
            # Reveal settings responsible for invalid saved batch parameters.
            complete=all(not self.active(k) or (
                (not self.required(k) or self.value(k)) and
                (not self.fields[k].file or not self.value(k) or Path(self.value(k)).is_file())
            ) for k in self.operation.inputs)
            if complete and (self.controller.lab=='FFmpeg' or
                             self.controller.lab==64 and (self.value('a')<0)==(self.value('b')<0) or
                             self.controller.lab=='Audacity' and self.value('use_noise')):
                self.more.setChecked(True)
        self.validation.setText(message)
        self.validation.setVisible(bool(message) and not self.busy)
        self.run_button.setEnabled(valid and not self.busy)
        action='Запустить все опыты и создать отчёт' if auto else 'Выполнить операцию'
        if hasattr(self,'session'):
            action={'present':'Начать показ','manual_vote':'Сохранить балл и обновить отчёт',
                    'full':'Провести всю работу','materials':'Создать PPTX и отчёт',
                    'prepare':'Сравнить изображения','stats':'Пересчитать статистику'}[self.operation.key]
            if auto and not self.value('reference') and self.output.text().strip():
                self.validation.hide()
                self.run_button.setEnabled(not self.busy)
                action='Выбрать эталон и продолжить'
        self.run_button.setText('Выполняется…' if self.busy else action)
        self.update_actions()
        self.result_tabs.setTabVisible(1,bool(inputs))
        self.result_tabs.tabBar().setVisible(sum(self.result_tabs.isTabVisible(i) for i in range(self.result_tabs.count()))>1)
        self.run_button.setToolTip(self.operation.title)
        self.update_file_action()
        if self.last_result and mark_stale:
            self.result_status.setText('Настройки изменены. Результаты и отчёт относятся к предыдущему запуску.')
        self.result_status.setVisible(bool(self.result_status.text()))
        if inputs and not self.busy:
            p=Path(inputs[0])
            stamp=(str(p),p.stat().st_mtime_ns if p.is_file() else None)
            if stamp==getattr(self,'_source_stamp',None):return
            self._source_stamp=stamp
            if p.is_file() and p.suffix.lower() in ('.png','.bmp','.jpg','.jpeg','.tif','.tiff'):
                try:
                    image=io.read_image(p);self.input_preview.show_array(image)
                    self.input_description.setText(f'{p.name} · {image.shape[1]}×{image.shape[0]} px\n{p}')
                except (OSError,ValueError) as exc:self.input_description.setText(str(exc))
            else:
                self.input_preview._scene.clear();self.input_preview._item=None
                self.input_description.setText(str(p)+'\n'+(f'Размер: {p.stat().st_size:,} байт. Файл будет обработан после запуска.' if p.is_file() else 'Файл не найден.'))
            if not self.last_result:self.result_tabs.setCurrentIndex(1)
        elif not inputs:
            self._source_stamp=None;self.input_preview._scene.clear();self.input_preview._item=None
            self.input_description.setText('Выберите файл для этой операции.' if self.operation.inputs else 'Для этой операции входной файл не требуется.')

    def execute(self):
        if self.busy:return
        if self.operation.function=='cycle':
            from . import dsis_cycle
            dsis_cycle.run(self)
            return
        try:
            cfg=self.configuration()
            self.controller.settings.setValue(f'workflow/output/{self.controller.lab}',self.output.text().strip())
            if hasattr(self,'session'):
                dsis_session.ensure_session(self.session_folder,self.session_id)
                self.controller.settings.setValue(dsis_session.SESSION_KEY,self.session_id)
                self.save_state()
                self.show_votes.setChecked(False)
            if self.operation.function=='dsis':self.present(cfg);return
            self.controller.start(self.operation.function,cfg)
        except Exception as exc:
            self.validation.setText(str(exc));self.validation.show()

    def set_busy(self,busy):
        if hasattr(self,"session"):
            self.session.setEnabled(not busy)
            self.session_menu.setEnabled(not busy)
            self.close_session.setEnabled(not busy)
            self.delete_session.setEnabled(not busy and self.session_folder.exists())
            if busy:self.word_button.setEnabled(False)
        self.busy=busy;self.operation_select.setEnabled(not busy);self.form_panel.setEnabled(not busy)
        self.manual_mode.setEnabled(not busy);self.auto_mode.setEnabled(not busy)
        self.stop_button.setVisible(busy);self.controller.progressbar.setVisible(busy)
        self.update_actions()
        self.stop_button.setEnabled(busy);self.run_button.setEnabled(False if busy else self.run_button.isEnabled())
        if busy:
            self.result_status.show()
            self.validation.hide()
            self.controller.log.clear()
            self.result_tabs.setTabVisible(3,True)
            self.result_tabs.tabBar().show()
            self.result_tabs.setCurrentIndex(3)
            self.result_status.setText('Выполняется работа…' if self.operation.key=='full' else self.operation.title+'…')
            self.run_button.setText('Выполняется…')
        else:self.changed(mark_stale=False)

    def completed(self,result):
        self.last_result=result
        root=Path(result['folder']) if result.get('folder') else None
        self.files.clear()
        if root and root.is_dir():
            for path in sorted(root.rglob('*')):
                if path.is_file():
                    item=QTreeWidgetItem([str(path.relative_to(root)),path.suffix.lstrip('.')]);item.setData(0,Qt.ItemDataRole.UserRole,str(path));self.files.addTopLevelItem(item)
        self.result_tabs.setTabVisible(2,bool(self.files.topLevelItemCount()))
        self.result_status.setText('Готово. Файлов сохранено — '+str(self.files.topLevelItemCount()))
        metrics=result.get('metrics') or {}
        if 'успешных_1' in metrics:
            done=metrics['успешных_1']+metrics['успешных_2']
            total=metrics['задача1']+metrics['задача2']
            self.result_status.setText(f'Успешных измерений — {done} из {total}. Подробности в отчёте.')
        elif metrics.get('ошибок'):
            self.result_status.setText(f"Расчёт с ошибками ({metrics['ошибок']}). Проверьте отчёт и журнал.")
        self.result_status.setToolTip(str(root or ''))
        self.folder_button.setToolTip(str(root or ''))
        self.folder_button.setEnabled(bool(root and root.exists()))
        self.report_button.setEnabled(bool(result.get('report')))
        rating_fields={'оценка_качества','оценка_искажений','оценка_на_слух','повторная_оценка_на_слух'}
        has_ratings=False
        if root:
            for path in root.rglob('*.csv'):
                with path.open(encoding='utf-8-sig',newline='') as stream:
                    if rating_fields.intersection(next(csv.reader(stream,delimiter=';'),[])):has_ratings=True;break
        self.rating_button.setEnabled(has_ratings and not hasattr(self,'session'))
        self.rating_button.setToolTip('Внести реальные оценки после просмотра/прослушивания' if has_ratings else 'В этой операции субъективные оценки не собираются')
        has_images=bool(result.get('images') or result.get('preview'))
        self.result_tabs.setTabVisible(0,has_images)
        self.controller.view_mode.setEnabled(has_images)
        self.controller.single_source.setEnabled(has_images and self.controller.view_mode.currentIndex()==1)
        if result.get('images') or result.get('preview'):self.result_tabs.setCurrentIndex(0)
        else:self.result_tabs.setCurrentIndex(2 if self.result_tabs.isTabVisible(2) else 3)
        if hasattr(self,'session') and 'dsis_rows' in result:
            self.log_table.clear()
            rows=result['dsis_rows']
            for r in rows:
                flag=r['вне_интервала_11с']
                self.log_table.addTopLevelItem(QTreeWidgetItem([r['наблюдатель'],str(r['оценка_DSIS']),
                    r.get('дата_время',''),r.get('способ_голосования',''),
                    'Поздно' if flag is True else 'Вовремя' if flag is False else 'Не проверен']))
            n=len(rows)
            status=f'Осталось собрать {3-n}' if n<3 else 'Минимум по числу ответов набран'
            self.progress_text.setText(f"Пара {result['pair']}  ·  Ответов {n}  ·  {status}. В выборке должны быть только одногруппники, кроме автора.")
            self.ppt_path=self.session_folder/'полный отчет'/result['pair']/'DSIS_I.pptx'
            self.ppt_button.setEnabled(self.ppt_path.is_file())
            self.word_path=self.ppt_path.with_name('ОТЧЕТ.docx')
            self.word_button.setEnabled(self.word_path.is_file() and self.operation.key!='stats')
            used={r['наблюдатель'].casefold() for r in rows}
            next_code=next(f'Н{i}' for i in range(1,n+2) if f'н{i}' not in used)
            if self.operation.key in ('manual_vote','present'):
                self.fields['confirmed'].widget.setChecked(False)
                self.fields['score'].widget.setCurrentIndex(0)
                self.controller.observer.setText(next_code)
                self.result_status.setText('Оценка сохранена. Отчёт обновлён. Проверьте код следующего участника.')
            elif not self.controller.observer.text() or self.controller.observer.text().casefold() in used:
                self.controller.observer.blockSignals(True)
                self.controller.observer.setText(next_code)
                self.controller.observer.blockSignals(False)
            if result.get('cycle_size'):
                size=result['cycle_size']
                self.result_status.setText(
                    f'Работа завершена. Ответили {n} из {size}. Отчёт готов.' if n==size
                    else f'Пауза. Ответили {n} из {size}. Предварительный отчёт сохранён. Для продолжения нажмите «Провести всю работу».')
            self.result_tabs.setTabVisible(self.result_tabs.indexOf(self.session),True)
            self.result_tabs.setCurrentWidget(self.session)
            self.scroll.verticalScrollBar().setValue(0)
        self.changed(mark_stale=False)

    def failed(self,message):self.result_status.setText('Операция не завершена: '+message.split('\n')[0])

    def choose_output(self):
        path=QFileDialog.getExistingDirectory(self,'Куда сохранять результаты',self.output.text())
        if path:self.output.setText(path)

    def open_saved(self):
        from .report_viewer import ReportDialog
        window=ReportDialog(self.controller.lab,None,self.controller.report_config(),self)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.show()
        window.raise_()

    def open_file(self,item,*_):
        path=Path(item.data(0,Qt.ItemDataRole.UserRole))
        if path.suffix.lower() in ('.png','.bmp','.jpg','.jpeg'):
            self.result_tabs.setTabVisible(0,True)
            self.controller.show_data({path.stem:io.read_image(path)});self.result_tabs.setCurrentIndex(0)
            self.controller.view_mode.setEnabled(True);self.controller.single_source.setEnabled(self.controller.view_mode.currentIndex()==1)
        else:QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def update_file_action(self):
        if not hasattr(self,'use_file'):return
        item=self.files.currentItem()
        key=next((k for k in self.operation.inputs if self.fields[k].file and self.active(k)),None)
        enabled=bool(item and key and not self.busy)
        if enabled:
            extensions=re.findall(r'\*\.([a-zA-Z0-9]+)',self.fields[key].widget.filter_string)
            enabled=not extensions or Path(item.data(0,Qt.ItemDataRole.UserRole)).suffix.lower().lstrip('.') in extensions
        self.use_file.setEnabled(enabled)
        self.transfer_file.setEnabled(bool(item) and not self.busy)
        multiple=sum(self.fields[k].file and self.active(k) for k in self.operation.inputs)>1
        self.use_file.setToolTip('Предложит выбрать конкретное входное поле' if multiple else ('Подставит путь в поле «'+self.fields[key].label+'»' if key else 'В выбранной операции нет входного файла'))

    def transfer_selected_file(self):
        item=self.files.currentItem()
        if item:self.transfer_requested.emit(item.data(0,Qt.ItemDataRole.UserRole))

    def use_selected_file(self):
        item=self.files.currentItem()
        if item is None:return
        keys=[k for k in self.operation.inputs if self.fields[k].file and self.active(k)]
        if len(keys)>1:
            label,ok=QInputDialog.getItem(self,'Куда подставить файл','Выберите конкретное поле:',[self.fields[k].label for k in keys],0,False)
            if not ok:return
            key=next(k for k in keys if self.fields[k].label==label)
        else:key=keys[0] if keys else None
        if key:self.fields[key].widget.set(item.data(0,Qt.ItemDataRole.UserRole))

    def edit_ratings(self):
        from .ui import RatingEditor
        root=Path(self.last_result['folder']) if self.last_result else None
        if root:
            dlg=RatingEditor(root,self)
            if dlg.files:
                dlg.exec()
                if dlg.saved and self.last_result.get('report'):
                    from . import reporting
                    from .report_sources import load_context
                    try:
                        context=load_context(root,self.controller.lab)
                        reporting.generate_report(root,context['config'],self.controller.lab,context)
                        self.result_status.setText('Оценки сохранены. Отчёт обновлён.')
                        window=getattr(self.controller,'report_window',None)
                        if window and window.isVisible() and window.folder==root.resolve():
                            window.refresh_preview()
                    except Exception as exc:
                        QMessageBox.warning(self,'Оценки сохранены, отчёт не обновлён',str(exc))
            else:self.validation.setText('В этом результате нет редактируемых оценок. Для DSIS используйте операцию показа наблюдателю.')

    def setup_operations(self):
        from .workflow_definitions import define_operations
        define_operations(self)

    def present(self,cfg):
        from .ui import TimedDSIS
        ref,test,_=lab_itu500.stimuli(cfg)
        cfg['shown_pair']=lab_itu500.pair_id(ref,test)
        if not self.controller.observer.isModified():
            rows,_=lab_itu500.votes(cfg,cfg['shown_pair'])
            used={r['наблюдатель'].casefold() for r in rows}
            cfg['observer']=next(f'Н{i}' for i in range(1,len(rows)+2) if f'н{i}' not in used)
            self.controller.observer.setText(cfg['observer'])
        lab_itu500.check_observer({**cfg,**self.controller.report_config()},cfg['observer'],cfg['shown_pair'])
        dialog=TimedDSIS(ref,test,self)
        dialog.setScreen(self.screen())
        dialog.setModal(True)
        dialog.showFullScreen()
        if dialog.exec()==dialog.DialogCode.Accepted and dialog.score is not None:
            lab_itu500.record_vote(cfg,cfg['observer'],dialog.score,late=dialog.late)
            self.controller.start(lab_itu500.run_all,cfg)
        else:
            self.result_status.setText('Показ отменён. Балл не записан.')
            self.changed(mark_stale=False)
        dialog.deleteLater()
