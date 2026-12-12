"""An operation has explicit inputs, relevant settings and one execution button."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import csv
import re
from uuid import uuid4
from . import dsis_session
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QPushButton,QGroupBox,QScrollArea,QSplitter,QTabWidget,QLineEdit,
    QFileDialog,QTreeWidget,QTreeWidgetItem,QCheckBox,QAbstractItemView,QInputDialog)
from . import external_ops as io, lab61,lab64,lab65,lab_ffmpeg,lab_audacity,lab_itu500,manual_ops
from . import workflow_actions as actions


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
        self.fields={};self.operations=[];self._rows=[];self.busy=False;self._building=False
        self.last_result=None
        self.setup_operations()
        layout=QVBoxLayout(self);layout.setContentsMargins(14,12,14,12)
        heading=QLabel(controller.title);heading.setObjectName('workflowHeading')
        header=QHBoxLayout()
        header.addWidget(heading,1)
        layout.addLayout(header)
        if controller.lab=='ITU500':
            self.session_id=str(controller.settings.value(dsis_session.SESSION_KEY,uuid4().hex))
            from . import dsis_cycle
            self.run_cycle=QPushButton('Провести всю работу')
            self.run_cycle.setObjectName('primaryRun')
            self.run_cycle.clicked.connect(lambda:dsis_cycle.run(self))
            header.addWidget(self.run_cycle)
            self.close_session=QPushButton('Закрыть и начать заново')
            self.close_session.setToolTip('Оставить файлы на диске и очистить форму')
            self.close_session.clicked.connect(lambda:dsis_session.finish(self))
            self.delete_session=QPushButton('Удалить сессию…')
            self.delete_session.clicked.connect(lambda:dsis_session.finish(self,delete=True))
            header.addWidget(self.close_session)
            header.addWidget(self.delete_session)
        choose=QHBoxLayout();choose.addWidget(QLabel('Что сделать?'))
        self.operation_select=QComboBox();self.operation_select.setObjectName('operationSelect')
        for op in self.operations:self.operation_select.addItem(op.title,op.key)
        choose.addWidget(self.operation_select,1);layout.addLayout(choose)
        self.description=QLabel();self.description.setWordWrap(True);self.description.setObjectName('operationDescription');layout.addWidget(self.description)
        split=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(split,1)
        controls=QWidget();column=QVBoxLayout(controls);column.setContentsMargins(0,0,8,0)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);column.addWidget(self.scroll,1)
        self.form_panel=QWidget();self.form_layout=QVBoxLayout(self.form_panel);self.form_layout.setContentsMargins(4,4,4,4)
        self.input_box=QGroupBox('1. Исходные файлы');self.input_form=QFormLayout(self.input_box)
        self.param_box=QGroupBox('2. Параметры выбранной операции');self.param_form=QFormLayout(self.param_box)
        for form in (self.input_form,self.param_form):
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.form_layout.addWidget(self.input_box);self.form_layout.addWidget(self.param_box)
        self.expected=QLabel();self.expected.setWordWrap(True);self.form_layout.addWidget(self.expected)
        out_box=QGroupBox('3. Куда сохранить');out_layout=QVBoxLayout(out_box)
        row=QHBoxLayout();out_layout.addLayout(row)
        self.output=QLineEdit(str(controller.settings.value(f'workflow/output/{controller.lab}',io.result_dir(controller.lab))))
        row.addWidget(self.output,1);browse=QPushButton('Папка…');browse.clicked.connect(self.choose_output);row.addWidget(browse)
        out_hint=QLabel('Каждый расчёт сохраняется отдельно. Для ITU журнал голосов общий.');out_hint.setWordWrap(True);out_layout.addWidget(out_hint)
        if controller.lab=='ITU500':
            self.browse_output=browse
            out_hint.setText('Для сессии создаётся отдельная папка. Перед сменой папки закройте сессию.')
        self.form_layout.addWidget(out_box);self.form_layout.addStretch(1);self.scroll.setWidget(self.form_panel)
        self.target=QLabel();self.target.setWordWrap(True);column.addWidget(self.target)
        self.validation=QLabel();self.validation.setWordWrap(True);self.validation.setObjectName('validationMessage');column.addWidget(self.validation)
        row=QHBoxLayout();column.addLayout(row)
        self.run_button=QPushButton('Запустить');self.run_button.setObjectName('primaryRun');self.run_button.setMinimumHeight(42)
        self.run_button.clicked.connect(self.execute);row.addWidget(self.run_button,1)
        self.stop_button=QPushButton('Остановить');self.stop_button.setEnabled(False);self.stop_button.clicked.connect(controller.cancel);row.addWidget(self.stop_button)
        column.addWidget(controller.progressbar)
        split.addWidget(controls)
        right=QWidget();right_layout=QVBoxLayout(right);right_layout.setContentsMargins(8,0,0,0)
        self.result_status=QLabel('Запусков ещё нет. Выберите исходные файлы и нажмите «Запустить».')
        self.result_status.setWordWrap(True);right_layout.addWidget(self.result_status)
        if controller.lab=='ITU500':
            self.result_status.setText('Выберите эталон. Тестовое изображение и отчёт создаются автоматически.')
            summary=QHBoxLayout()
            self.conditions_summary=QLabel()
            self.conditions_summary.setWordWrap(True)
            summary.addWidget(self.conditions_summary,1)
            self.edit_conditions=QPushButton('Условия показа')
            self.edit_conditions.clicked.connect(self.focus_conditions)
            summary.addWidget(self.edit_conditions)
            right_layout.addLayout(summary)
        self.result_tabs=QTabWidget();right_layout.addWidget(self.result_tabs,1)
        self.result_tabs.addTab(controller.preview_panel,'Результат')
        from .ui import ImageView
        input_page=QWidget();input_layout=QVBoxLayout(input_page)
        self.input_description=QLabel('Выберите исходный файл. Его содержимое появится здесь до запуска.');self.input_description.setWordWrap(True)
        input_layout.addWidget(self.input_description);self.input_preview=ImageView();input_layout.addWidget(self.input_preview,1)
        self.result_tabs.addTab(input_page,'Исходный файл')
        files_page=QWidget();fl=QVBoxLayout(files_page)
        self.files=QTreeWidget();self.files.setHeaderLabels(['Полученный файл','Тип']);self.files.setColumnWidth(0,300)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.files.itemDoubleClicked.connect(self.open_file);self.files.itemSelectionChanged.connect(self.update_file_action);fl.addWidget(self.files)
        self.use_file=QPushButton('Использовать выбранный файл как вход текущей операции')
        self.use_file.clicked.connect(self.use_selected_file);fl.addWidget(self.use_file)
        self.transfer_file=QPushButton('Передать выбранный файл в другую работу…');self.transfer_file.setEnabled(False)
        self.transfer_file.clicked.connect(self.transfer_selected_file);fl.addWidget(self.transfer_file)
        self.result_tabs.addTab(files_page,'Файлы результата')
        self.result_tabs.addTab(controller.log,'Ход выполнения')
        row=QHBoxLayout();right_layout.addLayout(row)
        self.report_button=QPushButton('Открыть отчёт');self.report_button.clicked.connect(controller.report_dialog);row.addWidget(self.report_button)
        self.folder_button=QPushButton('Папка результата');self.folder_button.clicked.connect(controller.open_folder);row.addWidget(self.folder_button)
        self.rating_button=QPushButton('Внести оценки');self.rating_button.clicked.connect(self.edit_ratings);row.addWidget(self.rating_button)
        self.existing_button=QPushButton('Открыть ранее сохранённый отчёт…');self.existing_button.clicked.connect(controller.report_dialog);right_layout.addWidget(self.existing_button)
        for button in (self.report_button,self.folder_button,self.rating_button):button.setEnabled(False)
        if controller.lab=='ITU500':
            self.rating_button.hide()
            self.session=QWidget()
            panel=QVBoxLayout(self.session)
            self.progress_text=QLabel()
            self.progress_text.setWordWrap(True)
            panel.addWidget(self.progress_text)
            shortcuts=QHBoxLayout()
            panel.addLayout(shortcuts)
            for key,title in [('full','Материалы и отчёт'),('present','Начать показ'),('manual_vote','Ввод после F5')]:
                button=QPushButton(title)
                if key=='present':
                    self.quick_show=button
                    button.clicked.connect(self.quick_present)
                else:
                    button.clicked.connect(lambda checked=False,k=key:self.select_operation(k))
                shortcuts.addWidget(button)
            self.log_table=QTreeWidget()
            self.log_table.setHeaderLabels(['Код','Балл','Время записи','Способ','Интервал 11 с'])
            for col,width in enumerate([70,60,165,180]):self.log_table.setColumnWidth(col,width)
            self.show_votes=QCheckBox('Показать ответы организатору')
            self.show_votes.toggled.connect(self.log_table.setVisible)
            self.log_table.hide()
            panel.addWidget(self.show_votes)
            panel.addWidget(self.log_table)
            panel.addStretch(1)
            self.result_tabs.addTab(self.session,'Журнал DSIS')
            self.ppt_button=QPushButton('Открыть PPTX')
            self.ppt_button.setEnabled(False)
            self.ppt_button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ppt_path))))
            row.addWidget(self.ppt_button)
            self.word_button=QPushButton('Открыть Word')
            self.word_button.setEnabled(False)
            self.word_button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.word_path))))
            row.addWidget(self.word_button)
            self.progress_text.setText('Подготовьте материалы, затем проведите показ минимум трём одногруппникам.')
        split.addWidget(right);split.setStretchFactor(0,0);split.setStretchFactor(1,1);split.setSizes([430,850])
        controller.view_mode.setCurrentIndex(int(controller.settings.value(f'workflow/view/{controller.lab}',1)))
        controller.view_mode.setEnabled(False);controller.single_source.setEnabled(False)
        self.operation_select.currentIndexChanged.connect(self.rebuild)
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
        widget=self.fields['origin'].widget
        widget.setFocus()
        self.scroll.ensureWidgetVisible(widget,0,10)

    def quick_present(self):
        self.select_operation('present')
        if self.run_button.isEnabled():
            self.execute()

    def save_state(self):
        prefix=f'workflow/{self.controller.lab}/'
        if hasattr(self,'session'):
            self.controller.settings.setValue(prefix+'manualDisplay',self.fields['display'].widget.isModified())
        self.controller.settings.setValue(prefix+'operation',self.operation.key)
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
        key='present' if self.controller.lab=='ITU500' else str(self.controller.settings.value(prefix+'operation','full'))
        index=next((i for i,op in enumerate(self.operations) if op.key==key),0)
        self.operation_select.blockSignals(True);self.operation_select.setCurrentIndex(index);self.operation_select.blockSignals(False)

    @property
    def operation(self):return self.operations[self.operation_select.currentIndex()]

    def field(self,key,label=None,required=False,when=None,widget=None):
        widget=widget or getattr(self.controller,key)
        is_file=hasattr(widget,'path')
        if isinstance(widget,QCheckBox):widget.setToolTip(widget.text());widget.setText('Да')
        if is_file:widget.label.hide();widget.input.setPlaceholderText('Выберите конкретный файл для этой операции')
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
        index=next(i for i,op in enumerate(self.operations) if op.key==key);self.operation_select.setCurrentIndex(index)

    def rebuild(self,*_):
        self._building=True
        for form in (self.input_form,self.param_form):
            while form.rowCount():
                row=form.takeRow(0)
                if row.labelItem and row.labelItem.widget():
                    row.labelItem.widget().hide();row.labelItem.widget().deleteLater()
                if row.fieldItem and row.fieldItem.widget():
                    row.fieldItem.widget().hide();row.fieldItem.widget().setParent(self.controller)
        self.description.setText(self.operation.description)
        self.expected.setText('Вы получите: '+self.operation.output)
        for keys,form in ((self.operation.inputs,self.input_form),(self.operation.parameters,self.param_form)):
            for key in keys:
                field=self.fields[key];widget=field.widget
                form.addRow(field.label+(' *' if field.required else ''),widget)
                widget.show()
        self.param_box.setVisible(bool(self.operation.parameters));self.input_box.setVisible(bool(self.operation.inputs))
        self._building=False;self.changed()

    def configuration(self):
        for key in self.operation.inputs:
            field=self.fields[key]
            if not self.active(key):continue
            value=self.value(key)
            if field.required and not value:raise ValueError('Выберите: '+field.label)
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
            self.conditions_summary.setText('  ·  '.join(self.value(k) or default for k,default in (
                ('display','Укажите монитор'),('distance','Укажите расстояние'),('lighting','Выберите освещение'))))
            self.show_votes.setChecked(False)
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
        self.target.setText(('Применяется к:\n'+'\n'.join(inputs) if inputs else 'Вход: '+('задаётся параметрами операции' if not self.operation.inputs else 'файлы пока не выбраны'))+'\nСохранение: '+self.output.text())
        try:
            self.configuration();message='Готово к запуску. Изменения применяются после нажатия «Запустить».';valid=True
        except (ValueError,TypeError,KeyError) as exc:message=str(exc);valid=False
        self.validation.setText(message);self.run_button.setEnabled(valid and not self.busy)
        self.run_button.setText('Выполняется…' if self.busy else ('Запустить полную работу' if self.operation.key=='full' else 'Запустить операцию'))
        if hasattr(self,'session') and not self.busy:
            self.quick_show.setVisible(self.operation.key!='present')
            if valid and self.operation.key=='present' and not self.last_result:
                self.result_status.setText('Эталон выбран. Проверьте условия или оставьте предложенные значения.')
            if valid and self.operation.key=='present':
                self.validation.setText('Эталон 10 с → серый фон 3 с → тест 10 с → оценка 11 с. Код участника назначается автоматически.')
            self.run_button.setText({'present':'Начать показ','manual_vote':'Сохранить балл и обновить отчёт',
                                     'full':'Создать PPTX и отчёт','prepare':'Сравнить изображения','stats':'Пересчитать статистику'}[self.operation.key])
        self.run_button.setToolTip(self.operation.title)
        self.update_file_action()
        if self.last_result and mark_stale:self.result_status.setText('Настройки изменены. Ниже показан предыдущий результат; для новых данных нажмите «Запустить».')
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
        except Exception as exc:self.validation.setText(str(exc));self.run_button.setEnabled(False)

    def set_busy(self,busy):
        if hasattr(self,"session"):
            self.session.setEnabled(not busy)
            self.edit_conditions.setEnabled(not busy)
            self.run_cycle.setEnabled(not busy)
            self.close_session.setEnabled(not busy)
            self.delete_session.setEnabled(not busy and self.session_folder.exists())
            if busy:self.word_button.setEnabled(False)
        self.busy=busy;self.operation_select.setEnabled(not busy);self.form_panel.setEnabled(not busy)
        self.stop_button.setEnabled(busy);self.run_button.setEnabled(False if busy else self.run_button.isEnabled())
        if busy:
            self.result_status.setText('Выполняется: '+self.operation.title+'. Результаты появятся здесь после завершения.')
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
        self.result_status.setText('Готово. '+str(self.files.topLevelItemCount())+' файлов. Сохранено: '+str(root or 'нет файлов'))
        self.folder_button.setEnabled(bool(root and root.exists()))
        self.report_button.setEnabled(bool(result.get('report')))
        rating_fields={'оценка_качества','оценка_искажений','оценка_на_слух','повторная_оценка_на_слух'}
        has_ratings=False
        if root:
            for path in root.rglob('*.csv'):
                with path.open(encoding='utf-8-sig',newline='') as stream:
                    if rating_fields.intersection(next(csv.reader(stream,delimiter=';'),[])):has_ratings=True;break
        self.rating_button.setEnabled(has_ratings)
        self.rating_button.setToolTip('Внести реальные оценки после просмотра/прослушивания' if has_ratings else 'В этой операции субъективные оценки не собираются')
        has_images=bool(result.get('images') or result.get('preview'))
        self.controller.view_mode.setEnabled(has_images)
        self.controller.single_source.setEnabled(has_images and self.controller.view_mode.currentIndex()==1)
        if result.get('images') or result.get('preview'):self.result_tabs.setCurrentIndex(0)
        else:self.result_tabs.setCurrentIndex(2)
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
            self.result_tabs.setCurrentWidget(self.session)
            self.scroll.verticalScrollBar().setValue(0)
        self.changed(mark_stale=False)

    def failed(self,message):self.result_status.setText('Операция не завершена: '+message.split('\n')[0])

    def choose_output(self):
        path=QFileDialog.getExistingDirectory(self,'Куда сохранять результаты',self.output.text())
        if path:self.output.setText(path)

    def open_file(self,item,*_):
        path=Path(item.data(0,Qt.ItemDataRole.UserRole))
        if path.suffix.lower() in ('.png','.bmp','.jpg','.jpeg'):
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
            if dlg.files:dlg.exec()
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
