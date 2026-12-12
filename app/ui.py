"""PySide6: шесть независимых лабораторных вкладок, светлая палитра, 4/1 предпросмотр."""
from __future__ import annotations
import json
import traceback
import time
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt, Signal, QThread, QSettings, QUrl, QTimer
from PySide6.QtGui import QPixmap,QImage,QDesktopServices,QFont,QDoubleValidator,QPalette,QColor
from PySide6.QtWidgets import (
 QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QGroupBox,
 QSplitter,QScrollArea,QGraphicsView,QGraphicsScene,QGraphicsPixmapItem,QPushButton,
 QLabel,QLineEdit,QComboBox,QDoubleSpinBox,QSpinBox,QCheckBox,QTableWidget,QTableWidgetItem,
 QHeaderView,QDialog,QDialogButtonBox,QFileDialog,QMessageBox,QTextEdit,QProgressBar,
 QTabWidget,QFormLayout,QPlainTextEdit,QAbstractItemView,QSizePolicy,QFrame,QStackedWidget,QInputDialog
)
from . import reporting
from .report_viewer import ReportDialog
from . import math_utils as m
from . import external_ops as io
from . import lab61,lab64,lab65,lab_ffmpeg,lab_audacity,lab_itu500,manual_ops


class FilePicker(QWidget):
    changed=Signal(str)
    def __init__(self,caption='Изображение',parent=None,filter_string=None):
        super().__init__(parent)
        self.label=QLabel(caption)
        self.filter_string=filter_string or 'Изображения (*.bmp *.png *.jpg *.jpeg *.tif *.tiff);;Все файлы (*)'
        self.input=QLineEdit();self.input.setPlaceholderText('Путь к файлу…')
        self.browse=QPushButton('…');self.browse.setFixedWidth(35)
        self.browse.setToolTip('Выбрать файл')
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0)
        row.addWidget(self.label);row.addWidget(self.input,1);row.addWidget(self.browse)
        self.browse.clicked.connect(self._browse);self.input.textChanged.connect(self.changed.emit)
    def _browse(self):
        p,_=QFileDialog.getOpenFileName(self,'Выберите файл',self.input.text(),
                                        self.filter_string)
        if p:self.input.setText(p)
    def path(self):return self.input.text().strip()
    def set(self,p):self.input.setText(str(p))


class ImageView(QGraphicsView):
    """Wheel=zoom, left drag=pan, middle click=fit/reset, double click=fit."""
    def __init__(self):
        super().__init__()
        self._scene=QGraphicsScene(self);self.setScene(self._scene)
        self._item=None;self._auto_fit=True
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor(241,243,246))
        self.setMinimumHeight(200)
    def show_array(self,a):
        if a is None:return
        a=m.as_u8(a)
        if a.ndim==2:
            a=np.ascontiguousarray(a)
            qim=QImage(a.data,a.shape[1],a.shape[0],a.strides[0],QImage.Format.Format_Grayscale8).copy()
        else:
            a=np.ascontiguousarray(a[...,:3]);qim=QImage(a.data,a.shape[1],a.shape[0],a.strides[0],QImage.Format.Format_RGB888).copy()
        self._scene.clear();self._item=self._scene.addPixmap(QPixmap.fromImage(qim))
        self._scene.setSceneRect(self._item.boundingRect());self.fit()
    def fit(self):
        if self._item:
            self.fitInView(self._scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
            self._auto_fit=True
    def wheelEvent(self,event):
        if self._item:
            self.scale(1.18 if event.angleDelta().y()>0 else 1/1.18,
                       1.18 if event.angleDelta().y()>0 else 1/1.18)
            self._auto_fit=False
        else:super().wheelEvent(event)
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.MiddleButton:
            self.resetTransform()
            self.fit()
            event.accept()
            return
        super().mousePressEvent(event)
    def mouseDoubleClickEvent(self,event):
        if self._item:self.resetTransform();self.fit()
        event.accept()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self._auto_fit:self.fit()


class MatrixDialog(QDialog):
    def __init__(self,matrix,title='Редактирование матрицы',binary=False,parent=None):
        super().__init__(parent)
        self.setWindowTitle(title);self.resize(600,570)
        self.binary=binary
        self.base=np.asarray(matrix,float)
        n,r=self.base.shape
        layout=QVBoxLayout(self)
        info=QLabel('Двойной щелчок по ячейке — ввод числа. Маска: 0 = исключить, 1 = оставить.' if binary else
                    'Введите коэффициенты. Для матрицы квантования необходимы положительные значения.')
        info.setWordWrap(True);layout.addWidget(info)
        self.table=QTableWidget(n,r);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table,1)
        self._assign(self.base)
        tools=QHBoxLayout()
        for txt,fn in [('Все 1',lambda:self._fill(1)),('Все 0',lambda:self._fill(0)),
                       ('Все 100',lambda:self._fill(100)),('Диагональ',self._diagonal),
                       ('Верхний левый',lambda:self._quad(True)),('Нижний правый',lambda:self._quad(False))]:
            btn=QPushButton(txt);btn.clicked.connect(fn);tools.addWidget(btn)
        layout.addLayout(tools)
        tools2=QHBoxLayout()
        for txt,fn in [('Нормировать Σ=1',self._normalize),('Импорт CSV',self._import),('Экспорт CSV',self._export),
                       ('Восстановить',lambda:self._assign(self.base))]:
            b=QPushButton(txt);b.clicked.connect(fn);tools2.addWidget(b)
        layout.addLayout(tools2)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_accept);buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
    def _assign(self,arr):
        self.table.setRowCount(arr.shape[0]);self.table.setColumnCount(arr.shape[1])
        for i in range(arr.shape[0]):
            for j in range(arr.shape[1]):
                v=arr[i,j]
                item=QTableWidgetItem(f'{v:.8g}')
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i,j,item)
    def get(self):
        n,cols=self.table.rowCount(),self.table.columnCount();out=np.zeros((n,cols))
        for i in range(n):
            for j in range(cols):
                try:v=float(self.table.item(i,j).text().strip().replace(',','.'))
                except (ValueError,AttributeError):raise ValueError(f'Неверное число в ячейке ({i+1},{j+1})')
                if not np.isfinite(v):raise ValueError(f'Нечисловой элемент ({i+1},{j+1})')
                out[i,j]=v
        return out
    def _validate_accept(self):
        try:
            a=self.get()
            if self.binary and np.any(~np.isin(a,[0,1])):raise ValueError('В маске допустимы только 0 и 1')
            if not self.binary and 'квант' in self.windowTitle().lower() and (a<=0).any():
                raise ValueError('Матрица квантования должна быть положительной')
            self.accept()
        except Exception as e:QMessageBox.warning(self,'Проверка матрицы',str(e))
    def _fill(self,v):self._assign(np.full((self.table.rowCount(),self.table.columnCount()),v,dtype=float))
    def _diagonal(self):self._assign(np.eye(self.table.rowCount(),self.table.columnCount()))
    def _quad(self,top_left):
        n=self.table.rowCount();mat=np.zeros((n,n)) if self.binary else np.full((n,n),100.)
        if top_left:mat[:n//2,:n//2]=1
        else:mat[n//2:,n//2:]=1
        self._assign(mat)
    def _normalize(self):
        try:
            x=self.get();s=x.sum()
            if abs(s)<1e-12:raise ValueError('Сумма матрицы равна нулю')
            self._assign(x/s)
        except Exception as e:QMessageBox.warning(self,'Нормировка',str(e))
    def _import(self):
        file,_=QFileDialog.getOpenFileName(self,'Матрица CSV','','CSV (*.csv);;TXT (*.txt)')
        if not file:return
        try:
            s=Path(file).read_text(encoding='utf-8-sig')
            import re
            rows=[]
            for line in s.splitlines():
                if line.strip():rows.append([float(z.replace(',','.')) for z in re.split(r'[;\s]+',line.strip())])
            a=np.asarray(rows,dtype=float)
            if a.shape!=(self.table.rowCount(),self.table.columnCount()):raise ValueError('Размер матрицы не совпадает с окном')
            self._assign(a)
        except Exception as e:QMessageBox.warning(self,'Импорт',str(e))
    def _export(self):
        file,_=QFileDialog.getSaveFileName(self,'Матрица CSV','матрица.csv','CSV (*.csv)')
        if file:
            try:
                a=self.get();Path(file).write_text('\n'.join(';'.join(f'{x:.12g}' for x in row) for row in a),encoding='utf-8')
            except Exception as e:QMessageBox.warning(self,'Экспорт',str(e))


class BatchWorker(QThread):
    progress=Signal(str)
    complete=Signal(object)
    failed=Signal(str)
    def __init__(self,func,config,lab):
        super().__init__();self.func=func;self.config=config;self.lab=lab;self._stop=False
    def stop(self):self._stop=True
    def run(self):
        try:
            result=reporting.run_with_report(self.func,self.config,self.lab,progress=self.progress.emit,cancel=lambda:self._stop)
            self.complete.emit(result)
        except InterruptedError as e:self.failed.emit(str(e))
        except Exception as e:self.failed.emit(f'{e}\n\n{traceback.format_exc()}')


class RatingEditor(QDialog):
    """Редактирование реальных субъективных оценок ПОСЛЕ просмотра сохранённых PNG."""
    def __init__(self,root,parent=None):
        super().__init__(parent);self.root=Path(root);self.saved=False
        self.setWindowTitle('Оценки для отчёта');self.resize(960,600)
        lay=QVBoxLayout(self)
        lay.addWidget(QLabel('Введите полученные баллы от 1 до 5. Перед сменой таблицы сохраните изменения.'))
        self.options=QComboBox();self.files=sorted(self.root.rglob('*.csv'))
        editable={'оценка_качества','оценка_искажений','оценка_на_слух','повторная_оценка_на_слух'}
        self.files=[f for f in self.files if editable.intersection(next(iter(io.read_csv(f)),{}))]
        for f in self.files:self.options.addItem(f.name)
        lay.addWidget(self.options)
        self.table=QTableWidget();self.table.setAlternatingRowColors(True);lay.addWidget(self.table,1)
        self.options.currentIndexChanged.connect(self._load)
        btns=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Close)
        btns.button(QDialogButtonBox.StandardButton.Save).setText('Сохранить таблицу')
        btns.button(QDialogButtonBox.StandardButton.Close).setText('Закрыть')
        btns.button(QDialogButtonBox.StandardButton.Save).clicked.connect(self._save)
        btns.rejected.connect(self.reject);lay.addWidget(btns)
        if self.files:self._load(0)
    def _load(self,idx):
        if idx<0 or idx>=len(self.files):return
        self.rows=io.read_csv(self.files[idx]);self.cols=list(self.rows[0])
        self.table.setColumnCount(len(self.cols));self.table.setRowCount(len(self.rows))
        self.table.setHorizontalHeaderLabels(self.cols)
        for i,row in enumerate(self.rows):
            for j,key in enumerate(self.cols):
                item=QTableWidgetItem(row.get(key,''))
                if key not in ('оценка_качества','оценка_искажений','оценка_на_слух','повторная_оценка_на_слух','наблюдения'):
                    item.setFlags(item.flags()&~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(i,j,item)
        self.table.resizeColumnsToContents()
    def _save(self):
        idx=self.options.currentIndex()
        if idx<0:return
        for i,row in enumerate(self.rows):
            for j,key in enumerate(self.cols):
                if key not in ('оценка_качества','оценка_искажений','оценка_на_слух','повторная_оценка_на_слух','наблюдения'):continue
                val=self.table.item(i,j).text().strip()
                if key in ('оценка_качества','оценка_на_слух','повторная_оценка_на_слух') and val not in ('','1','2','3','4','5'):
                    QMessageBox.warning(self,'Ошибка',f'Строка {i+1}: оценка качества должна быть 1–5 или пустая');return
                row[key]=val
        io.write_csv(self.files[idx],self.rows,self.cols)
        lines=[f'Субъективные оценки: {self.files[idx].name}',
               'Оценки введены наблюдателем вручную. Шкала: 1–5.']
        lines.append(' | '.join(self.cols))
        for row in self.rows:lines.append(' | '.join(str(row.get(k,'')) for k in self.cols))
        io.write_text(self.root/('РУЧНЫЕ_ОЦЕНКИ_'+self.files[idx].stem+'.txt'),'\n'.join(lines)+'\n')
        if 'число_коэффициентов' in self.cols:
            io.subject_rating_plot(self.files[idx].parent.parent,self.files[idx].name)
        if 'множитель' in self.cols:
            io.subject_rating_plot(self.files[idx].parent.parent,self.files[idx].name,x='множитель')
        self.saved=True
        self.setWindowTitle('Оценки сохранены · '+self.files[idx].name)


class BaseLab(QWidget):
    result_ready=Signal(dict)
    busy_changed=Signal(bool)
    operation_failed=Signal(str)
    def __init__(self,lab,title):
        super().__init__()
        self.lab=lab;self.title=title;self.worker=None;self.settings=QSettings('StudyTools','LabSuite_61_64_65')
        layout=QVBoxLayout(self);layout.setContentsMargins(8,8,8,8)
        title_lbl=QLabel(f'Лабораторная №{lab} · {title}' if isinstance(lab,int) else f'Лабораторная работа · {title}')
        title_lbl.setObjectName('labTitle');layout.addWidget(title_lbl)
        split=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(split,1)
        # Разделы левой панели: вместо одной длинной формы — вкладки по этапам.
        # Палитра и стиль приложения остаются прежними.
        self.nav=QTabWidget();self.nav.setMinimumWidth(405)
        self._sections={};self.left=None
        split.addWidget(self.nav)
        right=QSplitter(Qt.Orientation.Vertical);split.addWidget(right)
        # Four independent views. The user explicitly chooses 4-up or 1-up mode;
        # processing never changes the selected display mode automatically.
        preview_container=QWidget();self.preview_panel=preview_container
        preview_layout=QVBoxLayout(preview_container)
        preview_layout.setContentsMargins(0,0,0,0)
        controls=QHBoxLayout()
        controls.addWidget(QLabel('Вид'))
        self.view_mode=QComboBox()
        self.view_mode.addItems(['4 окна','1 окно'])
        controls.addWidget(self.view_mode)

        self.single_source=QComboBox()
        self.single_source.addItems(['Сравнение (объединённое)', 'Окно 1', 'Окно 2', 'Окно 3', 'Окно 4'])
        controls.addWidget(self.single_source)
        self.single_source.setEnabled(False);self.single_source.hide()
        controls.addStretch(1)
        preview_layout.addLayout(controls)
        self.viewer_stack=QStackedWidget()
        view_widget=QWidget();grid=QGridLayout(view_widget)
        grid.setContentsMargins(1,1,1,1)
        grid.setSpacing(5)
        self.views=[];self.view_labels=[]
        self._latest_images=[None]*4
        self._comparison=None
        for k in range(4):
            cell=QWidget();inner=QVBoxLayout(cell);inner.setContentsMargins(1,1,1,1);inner.setSpacing(2)
            cap=QLabel(['Исходное','После обработки','Разность','Коэффициенты / дополнительное'][k]);
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            viewer=ImageView();inner.addWidget(cap);inner.addWidget(viewer,1)
            grid.addWidget(cell,k//2,k%2);self.views.append(viewer);self.view_labels.append(cap)
        self.viewer_stack.addWidget(view_widget)
        one_page=QWidget();one_layout=QVBoxLayout(one_page);one_layout.setContentsMargins(1,1,1,1)
        self.single_label=QLabel('Объединённое сравнение');self.single_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.single_view=ImageView()
        one_layout.addWidget(self.single_label);one_layout.addWidget(self.single_view,1)
        self.viewer_stack.addWidget(one_page)
        preview_layout.addWidget(self.viewer_stack,1)
        self.view_mode.currentIndexChanged.connect(self._set_view_mode)
        self.single_source.currentIndexChanged.connect(self._refresh_single)
        right.addWidget(preview_container)
        logs=QWidget();log_lay=QVBoxLayout(logs);log_lay.setContentsMargins(0,0,0,0)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(4000)
        log_lay.addWidget(QLabel('Журнал выполнения'));log_lay.addWidget(self.log)
        right.addWidget(logs);right.setSizes([690,190]);split.setSizes([470,890])
        actions=QHBoxLayout();layout.addLayout(actions)
        self.progressbar=QProgressBar();self.progressbar.setRange(0,1);self.progressbar.setValue(0);actions.addWidget(self.progressbar,1)
        btn=QPushButton('Вписать изображения / сбросить зум');btn.clicked.connect(lambda:[v.fit() for v in [*self.views,self.single_view]]);actions.addWidget(btn)
        btn=QPushButton('Папка результатов');btn.clicked.connect(self.open_folder);actions.addWidget(btn)
        btn=QPushButton('Предпросмотр отчёта / выводы');btn.clicked.connect(self.report_dialog);actions.addWidget(btn)
        btn=QPushButton('Оценки для отчёта');btn.clicked.connect(self.edit_ratings);actions.addWidget(btn)
        self.stop_button=QPushButton('Прервать');self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.cancel);actions.addWidget(self.stop_button)
        self.log_msg('Пути результатов: '+str(io.result_dir(lab)))
        saved_mode=self.settings.value(f'lab{self.lab}/preview_mode','0')
        self.view_mode.setCurrentIndex(1 if str(saved_mode)=='1' else 0)
    def box(self,title,category='Инструменты'):
        """Сгруппировать настройки по задачам, не меняя визуальную тему Qt."""
        if category not in self._sections:
            scroll=QScrollArea();scroll.setWidgetResizable(True)
            panel=QWidget();column=QVBoxLayout(panel)
            column.setContentsMargins(9,9,9,9);column.setSpacing(10)
            column.addStretch(1)
            scroll.setWidget(panel)
            self.nav.addTab(scroll,category)
            self._sections[category]=column
        column=self._sections[category]
        self.left=column
        g=QGroupBox(title)
        column.insertWidget(column.count()-1,g)
        return QVBoxLayout(g)
    def launch_manual(self,action,config):
        """Расчёт одной независимой операции без запуска соседних этапов."""
        try:self.start(action,config)
        except Exception as exc:self.error(str(exc))
    def add_btn(self,lay,title,fn):
        b=QPushButton(title);b.clicked.connect(fn);lay.addWidget(b);return b
    def add_matrix(self,button,label,attr,binary=False):
        def edit():
            a=getattr(self,attr)
            dlg=MatrixDialog(a,label,binary,self)
            if dlg.exec()==QDialog.DialogCode.Accepted:
                setattr(self,attr,dlg.get());self.log_msg(f'Отредактирована матрица «{label}»')
        button.clicked.connect(edit)
    def show_data(self,data,comparison=None):
        items=[(name,arr) for name,arr in data.items() if arr is not None][:4]
        self._latest_images=[None]*4
        for k in range(4):
            if k<len(items):
                self.single_source.model().item(k+1).setEnabled(True)
                name,arr=items[k]
                if arr is not None:
                    self._latest_images[k]=(str(name),m.as_u8(arr))
                    self.view_labels[k].setText(str(name));self.views[k].show_array(arr)
                    self.single_source.setItemText(k+1,str(name))
            else:
                self.single_source.model().item(k+1).setEnabled(False)
                self.single_source.setItemText(k+1,'Нет изображения '+str(k+1))
                self.view_labels[k].setText(f'Окно {k+1} — результат отсутствует')
                self.views[k]._scene.clear();self.views[k]._item=None
        selected=self.single_source.currentIndex()
        if selected>len(items):self.single_source.setCurrentIndex(0)
        if comparison is not None:self._comparison=m.as_u8(comparison)
        else:self._comparison=None
        self._refresh_single()
    def _set_view_mode(self,index):
        self.viewer_stack.setCurrentIndex(index)
        self.single_source.setVisible(index==1)
        self.single_source.setEnabled(index==1)
        if index==1:self._refresh_single()
    def _refresh_single(self,*args):
        idx=self.single_source.currentIndex()
        if idx==0:
            if self._comparison is not None:
                self.single_label.setText('Объединённое сравнение')
                self.single_view.show_array(self._comparison)
                return
            items=[it for it in self._latest_images if it is not None]
            if items:
                # The comparison is in-memory; no stale file is displayed.
                from PIL import Image,ImageDraw
                frames=[]
                for label,raw in items:
                    a=m.as_u8(raw)
                    pil=Image.fromarray(a).convert('RGB');pil.thumbnail((600,420))
                    tile=Image.new('RGB',(620,460),'white')
                    tile.paste(pil,((620-pil.width)//2,(430-pil.height)//2+20))
                    ImageDraw.Draw(tile).text((12,8),label,fill='black')
                    frames.append(tile)
                composite=Image.new('RGB',(1240,920),'white')
                for pos,img in enumerate(frames):composite.paste(img,((pos%2)*620,(pos//2)*460))
                self.single_label.setText('Объединение четырёх окон')
                self.single_view.show_array(np.array(composite))
                return
        else:
            item=self._latest_images[idx-1]
            if item is not None:
                self.single_label.setText(item[0]);self.single_view.show_array(item[1]);return
        self.single_label.setText('Изображение отсутствует')
        self.single_view._scene.clear();self.single_view._item=None
    def start(self,fn,config):
        if self.worker is not None and self.worker.isRunning():return
        config={**config,**self.report_config()}
        self.worker=BatchWorker(fn,config,self.lab)
        self.worker.progress.connect(self.log_msg)
        self.worker.complete.connect(self.done)
        self.worker.failed.connect(self.error)
        self.worker.finished.connect(self._finish)
        self.progressbar.setRange(0,0);self.stop_button.setEnabled(True)
        self.log_msg(f'Запуск {fn.__module__}.{fn.__name__}')
        self.busy_changed.emit(True)
        self.worker.start()
    def _finish(self):
        self.progressbar.setRange(0,1);self.progressbar.setValue(1);self.stop_button.setEnabled(False)
        self.busy_changed.emit(False)
    def done(self,result):
        self.last_folder=Path(result['folder']) if result.get('folder') else None
        self.last_report=result.get('report')
        self.log_msg('ГОТОВО: '+str(result.get('folder','')))
        if self.last_report:
            self.settings.setValue(f'report/last_folder/{self.lab}',str(self.last_folder))
            self.log_msg('Отчёт Markdown: '+self.last_report)
            self.log_msg('Версия с картинками для браузера: '+str(Path(self.last_report).with_suffix('.html')))
        if result.get('metrics'):
            self.log_msg('Показатели: '+json.dumps(result['metrics'],ensure_ascii=False,default=str))
        comparison=None
        if result.get('preview'):
            try:comparison=io.read_image(result['preview'])
            except Exception:self.log_msg('Не удалось открыть сводную иллюстрацию')
        if result.get('images'):self.show_data(result['images'],comparison=comparison)
        elif comparison is not None:
            self.show_data({'Сводная иллюстрация':comparison},comparison=comparison)
        if result.get('video'):
            self.last_video=result['video']
        if not getattr(self,'guided',False):
            for key,widget_name in (('generated_noisy','noisy_input'),
                ('generated_audio','manual_audio'),('generated_video','result_video'),
                ('generated_reference','ref_video'),('generated_image','manual_image')):
                if result.get(key) and hasattr(self,widget_name):
                    getattr(self,widget_name).set(result[key])
            if result.get('nearest') and hasattr(self,'nearest'):self.nearest.set(result['nearest'])
            if result.get('bicubic') and hasattr(self,'bicubic'):self.bicubic.set(result['bicubic'])
        self.log_msg('Файлы сохранены.')
        self.result_ready.emit(result)
        if self.lab=='ITU500':
            # A pause can already have three valid votes. Wait for the entire roster.
            total=result.get('cycle_size')
            show_report=bool(total) and len(result.get('dsis_rows',[]))==total
        else:
            show_report=result.get('operation','').endswith('.run_all')
        if self.last_report and show_report:
            self.report_dialog()
    def error(self,msg):
        self.operation_failed.emit(msg)
        self.log_msg('ОШИБКА: '+msg)
        QMessageBox.critical(self,'Ошибка выполнения',msg[:2500])
    def cancel(self):
        if self.worker:self.worker.stop();self.log_msg('Запрошено прерывание после текущей операции…')
    def log_msg(self,msg):self.log.appendPlainText(str(msg))
    def open_folder(self):
        io.ensure(io.result_dir(self.lab))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(getattr(self,'last_folder',None) or io.result_dir(self.lab))))
    def edit_ratings(self):
        root=getattr(self,'last_folder',None) or io.result_dir(self.lab)/'полный отчет'
        if not root.exists():
            QMessageBox.information(self,'Нет таблиц','Сначала выполните «Запустить все операции для отчёта».');return
        dlg=RatingEditor(root,self)
        if not dlg.files:QMessageBox.information(self,'Нет таблиц','CSV с колонками субъективных оценок не найден.')
        else:dlg.exec()
    def report_config(self):
        cfg={key:str(self.settings.value('report/'+key,'')) for key in
             ('student_name','student_group','brigade')}
        cfg['report_template']=str(self.settings.value(f'report/templates/{self.lab}',
                                      self.settings.value('report/report_template','')))
        if cfg['report_template'] and Path(cfg['report_template']).name.casefold()=='отчет.md' and (Path(cfg['report_template']).parent/'report_context.json').exists():
            cfg['report_template']=''
            self.settings.setValue(f'report/templates/{self.lab}','')
        cfg['group_results']=[]  # Group comparison is opt-in in the report viewer.
        cfg['report_notes']=json.loads(str(self.settings.value(f'report/notes/{self.lab}','{}')))
        return cfg
    def report_dialog(self):
        folder=getattr(self,'last_folder',None) if getattr(self,'last_report',None) else None
        folder=folder or self.settings.value(f'report/last_folder/{self.lab}',None)
        if getattr(self,'report_window',None) is not None:
            self.report_window.close()
        self.report_window=ReportDialog(self.lab,folder,self.report_config(),self)
        self.report_window.saved.connect(self._report_saved)
        self.report_window.show();self.report_window.raise_();self.report_window.activateWindow()
    def _report_saved(self,result):
        self.last_folder=Path(result['folder']);self.last_report=result['report']
        self.settings.setValue(f'report/last_folder/{self.lab}',str(self.last_folder))
        self.settings.setValue(f'report/notes/{self.lab}',json.dumps(result['config']['report_notes'],ensure_ascii=False))
        self.log_msg('Отчёт и предпросмотр обновлены: '+self.last_report)
    def restore(self,widgets):
        for key,w in widgets.items():
            value=self.settings.value(f'lab{self.lab}/{key}',None)
            if value is None:continue
            if isinstance(w,FilePicker):w.set(value)
            elif isinstance(w,QLineEdit):w.setText(str(value))
            elif isinstance(w,QComboBox):
                idx=w.findText(str(value));w.setCurrentIndex(idx if idx>=0 else 0)
            elif isinstance(w,QCheckBox):w.setChecked(str(value).lower()=='true')
            else:
                try:w.setValue(int(float(value)) if isinstance(w,QSpinBox) else float(value))
                except:pass
        self._persist=widgets
    def load_stored_matrices(self):
        for attr in getattr(self,'_saved_matrices',[]):
            saved=self.settings.value(f'lab{self.lab}/matrix_{attr}',None)
            if saved is not None:
                try:setattr(self,attr,np.asarray(json.loads(saved),dtype=float))
                except Exception:self.log_msg(f'Не удалось восстановить матрицу {attr}')
    def save_state(self):
        self.settings.setValue(f'lab{self.lab}/preview_mode',self.view_mode.currentIndex())
        for key,w in getattr(self,'_persist',{}).items():
            if isinstance(w,FilePicker):val=w.path()
            elif isinstance(w,QLineEdit):val=w.text()
            elif isinstance(w,QComboBox):val=w.currentData() if w.currentData() is not None else w.currentText()
            elif isinstance(w,QCheckBox):val='true' if w.isChecked() else 'false'
            else:val=w.value()
            self.settings.setValue(f'lab{self.lab}/{key}',val)
        for attr in getattr(self,'_saved_matrices',[]):
            self.settings.setValue(f'lab{self.lab}/matrix_{attr}',json.dumps(getattr(self,attr).tolist()))


def spin(minimum,maximum,value,step=.1,decimals=5):
    w=QDoubleSpinBox();w.setDecimals(decimals);w.setRange(minimum,maximum);w.setValue(value)
    w.setSingleStep(step);return w


class Lab61Tab(BaseLab):
    def __init__(self):
        super().__init__(61,'JPEG и внутрикадровое сжатие')
        self.qy=m.QY_STANDARD.copy();self.qc=m.QC_STANDARD.copy()
        l=self.box('Подготовка BMP: две интерполяции','Файлы')
        self.source=FilePicker('Исходное крупное:');l.addWidget(self.source)
        self.factor=QComboBox();self.factor.addItems(['4','8','2','16'])
        form=QFormLayout();form.addRow('Уменьшить по каждой оси в',self.factor);l.addLayout(form)
        self.add_btn(l,'Подготовить Nearest + Bicubic (BMP)',self.prepare)
        l=self.box('Исходные изображения для опытов','Файлы')
        self.nearest=FilePicker('Часть А, Nearest:');self.bicubic=FilePicker('Части Б–Г, Bicubic:')
        l.addWidget(self.nearest);l.addWidget(self.bicubic)
        self.selected_image=QComboBox();self.selected_image.addItems(['Bicubic (для Б–Г)','Nearest (для А)'])
        form=QFormLayout();form.addRow('Одиночная операция — файл',self.selected_image);l.addLayout(form)
        l=self.box('Параметры ДКП 8×8','JPEG / ДКП')
        form=QFormLayout();l.addLayout(form)
        self.mode=QComboBox();self.mode.addItems(['4:4:4','4:2:2','4:2:0']);self.mode.setCurrentText('4:2:2')
        form.addRow('Субдискретизация YUV',self.mode)
        self.chroma=QComboBox();self.chroma.addItems(['average','nearest']);form.addRow('Сокращение цветности',self.chroma)
        self.scale_y=spin(.001,100,1.);self.scale_c=spin(.001,100,1.)
        form.addRow('Масштаб матрицы Y',self.scale_y);form.addRow('Масштаб матрицы C',self.scale_c)
        for title,attr in [('Редактор матрицы яркости QY (8×8)','qy'),('Редактор матрицы цветности QC (8×8)','qc')]:
            b=QPushButton(title);l.addWidget(b);self.add_matrix(b,title,attr)
        self.add_btn(l,'Восстановить стандартные матрицы',self.reset_q)
        l=self.box('Отдельные действия с выбранным файлом','JPEG / ДКП')
        self.manual_image=FilePicker('Файл для операции:');l.addWidget(self.manual_image)
        l.addWidget(QLabel('Если поле пустое — используется изображение Bicubic или Nearest из раздела «Файлы».'))
        self.add_btn(l,'1. Открыть изображение в окнах просмотра',self.show_selected)
        f=QFormLayout();l.addLayout(f)
        self.resize_method=QComboBox();self.resize_method.addItems(['nearest','bicubic','bilinear','lanczos'])
        f.addRow('Метод изменения размера',self.resize_method)
        self.resize_width=QSpinBox();self.resize_height=QSpinBox()
        for control in (self.resize_width,self.resize_height):
            control.setRange(0,20000);control.setSpecialValueText('авто')
        f.addRow('Точная ширина результата, px (0 = авто)',self.resize_width)
        f.addRow('Точная высота результата, px (0 = авто)',self.resize_height)
        self.add_btn(l,'2. Уменьшить выбранным методом → отдельный BMP',self.resize_selected)
        self.jpeg_quality=QSpinBox();self.jpeg_quality.setRange(1,100);self.jpeg_quality.setValue(75)
        f.addRow('JPEG Quality (1–100)',self.jpeg_quality)
        self.add_btn(l,'3. Создать настоящий JPEG и декодировать в BMP',self.export_jpeg)
        self.add_btn(l,'4. Рассчитать ДКП + квантование по матрицам выше',self.run_one)
        self.compare_second=FilePicker('Второй файл для PSNR:');l.addWidget(self.compare_second)
        self.add_btn(l,'5. Рассчитать PSNR / MSE выбранной пары',self.compare_selected)
        l=self.box('Выполнение','Отчёт')
        self.add_btn(l,'Преобразовать и рассчитать текущий вариант',self.run_one)
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЕТА',self.run_report)
        self.left.addStretch(1)
        self.restore({'source':self.source,'factor':self.factor,'nearest':self.nearest,'bicubic':self.bicubic,
                      'selected_image':self.selected_image,
                      'mode':self.mode,'chroma':self.chroma,'scale_y':self.scale_y,'scale_c':self.scale_c,
                      'manual_image':self.manual_image,'resize_method':self.resize_method,
                      'jpeg_quality':self.jpeg_quality,'compare_second':self.compare_second,
                      'resize_width':self.resize_width,'resize_height':self.resize_height})
        self._saved_matrices=['qy','qc'];self.load_stored_matrices()
    def _selected_path(self):
        path=self.manual_image.path() or self.cfg()['image']
        if not path:raise ValueError('Выберите изображение для обработки')
        return path
    def show_selected(self):
        try:self.launch_manual(manual_ops.view_image,{'input':self._selected_path()})
        except Exception as e:self.error(str(e))
    def resize_selected(self):
        try:self.launch_manual(manual_ops.resize_image,{'input':self._selected_path(),
                'factor':int(self.factor.currentText()),'interpolation':self.resize_method.currentText(),
                'width':self.resize_width.value(),'height':self.resize_height.value()})
        except Exception as e:self.error(str(e))
    def export_jpeg(self):
        try:self.launch_manual(manual_ops.convert_jpeg,{'input':self._selected_path(),
                'quality':self.jpeg_quality.value(),'mode':self.mode.currentText()})
        except Exception as e:self.error(str(e))
    def compare_selected(self):
        try:self.launch_manual(manual_ops.compare_images,{'lab':61,'reference':self._selected_path(),
                  'candidate':self.compare_second.path()})
        except Exception as e:self.error(str(e))
    def reset_q(self):
        self.qy=m.QY_STANDARD.copy();self.qc=m.QC_STANDARD.copy();self.log_msg('Стандартные JPEG-матрицы восстановлены')
    def cfg(self):return {'source':self.source.path(),'nearest':self.nearest.path(),'bicubic':self.bicubic.path(),
                           'image':(self.nearest.path() or self.bicubic.path()) if self.selected_image.currentIndex()==1 else (self.bicubic.path() or self.nearest.path()),
                           'mode':self.mode.currentText(),'scale_mode':self.mode.currentText(),
                           'chroma':self.chroma.currentText(),'scale_y':self.scale_y.value(),'scale_c':self.scale_c.value(),
                           'factor':int(self.factor.currentText()),'qy':self.qy.copy(),'qc':self.qc.copy()}
    def prepare(self):self.start(lab61.prepare,self.cfg())
    def run_one(self):
        try:self.start(lab61.single,{**self.cfg(),'image':self._selected_path()})
        except Exception as exc:self.error(str(exc))
    def run_report(self):self.start(lab61.run_all,self.cfg())


class Lab64Tab(BaseLab):
    def __init__(self):
        super().__init__(64,'Спектральные преобразования изображений')
        l=self.box('Изображения для экспериментов','Файлы')
        self.image=FilePicker('Изображение 1:');self.image2=FilePicker('Изображение 2:')
        l.addWidget(self.image);l.addWidget(self.image2)
        l=self.box('Изображение для п. 13: 352×288, RGB24','Файлы')
        self.image_352=FilePicker('Подготовленный BMP:')
        l.addWidget(self.image_352)
        self.add_btn(l,'Создать BMP 352×288 из изображения 1',self.prepare_352)
        self.add_btn(l,'Захватить кадр с камеры (OpenCV)',self.capture_camera)
        l=self.box('Параметры текущего эксперимента','Преобразование')
        form=QFormLayout();l.addLayout(form)
        self.transform=QComboBox();self.transform.addItems(lab64.TRANSFORMS)
        self.block=QComboBox();self.block.addItems(['4','8','16','32'])
        self.transform.currentTextChanged.connect(self.update_blocks)
        self.block.currentTextChanged.connect(self.resize_matrices)
        form.addRow('Преобразование',self.transform);form.addRow('Размер блока',self.block)
        self.scale=spin(.001,100,1.);form.addRow('Множитель квантования',self.scale)
        self.lossless=QCheckBox('Без округления/квантования (для опытов с исключением)')
        self.no_dc=QCheckBox('Удалить постоянный коэффициент F(0,0)');l.addWidget(self.lossless);l.addWidget(self.no_dc)
        self.quant=m.resized_quant(m.QY_STANDARD,4);self.mask=np.ones((4,4))
        for name,attr,binary in [('Матрица квантования N×N','quant',False),('Маска спектральных коэффициентов (0/1)','mask',True)]:
            b=QPushButton('Редактор: '+name);self.add_matrix(b,name,attr,binary);l.addWidget(b)
        self.use_mask=QCheckBox('Использовать заданную маску');l.addWidget(self.use_mask)
        self.batch_custom_quant=QCheckBox('Применить пользовательскую матрицу Q при пакетном сравнении');l.addWidget(self.batch_custom_quant)
        l=self.box('Домашнее задание: X(i,j), преобразование Адамара','Расчёты')
        form=QFormLayout();l.addLayout(form)
        self.a=QSpinBox();self.b=QSpinBox()
        for w in (self.a,self.b):w.setRange(-1,9);w.setSpecialValueText('не задано');w.setValue(-1)
        form.addRow('Предпоследняя цифра билета a',self.a);form.addRow('Последняя цифра билета b',self.b)
        self.add_btn(l,'Рассчитать матрицу 4×4 и сохранить',self.run_home)
        l=self.box('Пооперационная обработка снимка','Преобразование')
        self.manual_image=FilePicker('Снимок для текущего действия (необязательно):');l.addWidget(self.manual_image)
        f=QFormLayout();l.addLayout(f)
        self.block_x=QSpinBox();self.block_x.setRange(0,999999)
        self.block_y=QSpinBox();self.block_y.setRange(0,999999)
        f.addRow('Координата X в пикселях',self.block_x)
        f.addRow('Координата Y в пикселях',self.block_y)
        self.add_btn(l,'1. Открыть выбранный снимок',self.show_selected)
        self.add_btn(l,'2. Вырезать выбранный блок N×N',self.crop_selected)
        self.add_btn(l,'3. Рассчитать и экспортировать спектр блока',self.spectrum_selected)
        self.add_btn(l,'4. Прямое + обратное преобразование изображения',self.run_one)
        self.compare_image=FilePicker('Файл результата для сравнения:');l.addWidget(self.compare_image)
        self.add_btn(l,'5. PSNR / MSE двух готовых изображений',self.compare_selected)
        l=self.box('Настройки полного отчёта','Отчёт')
        form=QFormLayout();l.addLayout(form)
        self.scales=QLineEdit('0.1;0.5;1;5;20');form.addRow('Пять множителей (через ;)',self.scales)
        self.repeats=QSpinBox();self.repeats.setRange(1,100);self.repeats.setValue(10)
        form.addRow('Повторения измерений времени',self.repeats)
        l=self.box('Выполнение','Отчёт')
        self.add_btn(l,'Преобразовать и рассчитать текущий вариант',self.run_one)
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЕТА',self.run_report)
        self.left.addStretch(1)
        self.restore({'image':self.image,'image2':self.image2,'image_352':self.image_352,'transform':self.transform,'block':self.block,
                      'scale':self.scale,'scales':self.scales,'repeats':self.repeats,'a':self.a,'b':self.b,
                      'use_mask':self.use_mask,'batch_custom_quant':self.batch_custom_quant,
                      'lossless':self.lossless,'no_dc':self.no_dc,'manual_image':self.manual_image,
                      'block_x':self.block_x,'block_y':self.block_y,'compare_image':self.compare_image})
        self.update_blocks()
        self._saved_matrices=['quant','mask'];self.load_stored_matrices()
        self.resize_matrices()
    def _selected_path(self):
        path=self.manual_image.path() or self.image.path()
        if not path:raise ValueError('Выберите изображение')
        return path
    def show_selected(self):
        try:self.launch_manual(manual_ops.view_image,{'input':self._selected_path()})
        except Exception as e:self.error(str(e))
    def crop_selected(self):
        try:self.launch_manual(manual_ops.crop_image,{'input':self._selected_path(),
                  'x':self.block_x.value(),'y':self.block_y.value(),
                  'width':int(self.block.currentText()),'height':int(self.block.currentText()),'lab':64})
        except Exception as e:self.error(str(e))
    def spectrum_selected(self):
        try:self.launch_manual(manual_ops.calculate_spectrum,{'input':self._selected_path(),
                  'x':self.block_x.value(),'y':self.block_y.value(),
                  'block':int(self.block.currentText()),'transform':self.transform.currentText()})
        except Exception as e:self.error(str(e))
    def compare_selected(self):
        try:self.launch_manual(manual_ops.compare_images,{'lab':64,'reference':self._selected_path(),
                  'candidate':self.compare_image.path()})
        except Exception as e:self.error(str(e))
    def update_blocks(self):
        tr=self.transform.currentText();now=self.block.currentText()
        self.block.blockSignals(True);self.block.clear()
        self.block.addItems([str(n) for n in lab64.TRANSFORMS[tr]])
        idx=self.block.findText(now);self.block.setCurrentIndex(max(0,idx));self.block.blockSignals(False)
        self.resize_matrices()
    def resize_matrices(self):
        if not self.block.currentText():return
        n=int(self.block.currentText())
        if self.quant.shape!=(n,n):self.quant=m.resized_quant(self.quant,n)
        if self.mask.shape!=(n,n):self.mask=np.ones((n,n))
    def cfg(self):
        try:scales=[float(z.strip().replace(',','.')) for z in self.scales.text().split(';') if z.strip()]
        except ValueError:raise ValueError('Пять множителей записываются через точку с запятой: 0.1;0.5;1;5;20')
        if not scales or any(v<=0 for v in scales):raise ValueError('Множители квантования должны быть > 0')
        config={'image':self.image.path(),'image2':self.image2.path(),'image_352':self.image_352.path(),
                'transform':self.transform.currentText(),'block':int(self.block.currentText()),
                'scale':self.scale.value(),'quant':self.quant.copy(),
                'mask':self.mask.copy() if self.use_mask.isChecked() else None,
                'remove_dc':self.no_dc.isChecked(),'lossless':self.lossless.isChecked(),
                'timing_repeats':self.repeats.value(),'scales':scales,
                'base_quant':self.quant.copy() if self.batch_custom_quant.isChecked() else None}
        if self.a.value()>=0 and self.b.value()>=0:
            config.update({'a':self.a.value(),'b':self.b.value()})
        return config
    def prepare_352(self):
        try:
            if not self.image.path():raise ValueError('Выберите изображение 1')
            src=io.read_image(self.image.path())
            dst=io.result_dir(64)/'подготовка'/'Image_352x288_RGB24.bmp'
            result=io.create_352_288(src,dst)
            self.image_352.set(dst)
            self.show_data({'BMP 352×288':result})
            self.log_msg(f'Создано изображение RGB24: {dst}')
        except Exception as e:self.error(str(e))
    def capture_camera(self):
        try:
            import cv2
            cap=cv2.VideoCapture(0,cv2.CAP_DSHOW) if __import__('sys').platform=='win32' else cv2.VideoCapture(0)
            if not cap.isOpened():raise RuntimeError('Камера не открылась. Проверьте разрешения ОС и драйвер камеры.')
            try:
                ok=False;frame=None
                for _ in range(5):ok,frame=cap.read()
            finally:cap.release()
            if not ok or frame is None:raise RuntimeError('С камеры не удалось получить кадр')
            rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
            dst=io.result_dir(64)/'подготовка'/'Снимок_с_камеры_352x288_RGB24.bmp'
            result=io.create_352_288(rgb,dst)
            self.image_352.set(dst);self.show_data({'Кадр с камеры':result})
            self.log_msg(f'Снимок с камеры: {dst}')
        except ImportError: self.error('Для захвата камеры установите opencv-python (дополнительная зависимость)')
        except Exception as e:self.error(str(e))
    def run_one(self):
        try:
            cfg={'image':self._selected_path(),'transform':self.transform.currentText(),
                 'block':int(self.block.currentText()),'scale':self.scale.value(),
                 'quant':self.quant.copy(),
                 'mask':self.mask.copy() if self.use_mask.isChecked() else None,
                 'remove_dc':self.no_dc.isChecked(),'lossless':self.lossless.isChecked()}
            self.start(lab64.single,cfg)
        except Exception as e:self.error(str(e))
    def run_report(self):
        try:self.start(lab64.run_all,self.cfg())
        except Exception as e:self.error(str(e))
    def run_home(self):
        if self.a.value()<0 or self.b.value()<0:
            QMessageBox.warning(self,'Домашнее задание','Укажите обе цифры студенческого билета');return
        x=lab64.homework({'a':self.a.value(),'b':self.b.value()})
        self.log_msg(x['text']);QMessageBox.information(self,'Готово','Матрицы Адамара и расчет сохранены в «результаты 64/домашнее задание».')


class Lab65Tab(BaseLab):
    def __init__(self):
        super().__init__(65,'Пространственная цифровая фильтрация')
        l=self.box('Исходное изображение')
        self.image=FilePicker('Image2.bmp (из ЛР61):');l.addWidget(self.image)
        l=self.box('Синтетическое зашумление')
        form=QFormLayout();l.addLayout(form)
        self.noise=QComboBox();self.noise.addItems(['gaussian','impulse','none'])
        form.addRow('Тип шума',self.noise)
        self.noise_val=spin(0,1,.0018,.0001,6);form.addRow('σ-параметр / вероятность',self.noise_val)
        self.interpret=QComboBox();self.interpret.addItems(['variance_fraction','std_fraction'])
        form.addRow('Параметр gaussian',self.interpret)
        self.seed=QSpinBox();self.seed.setRange(0,2_000_000_000);self.seed.setValue(42)
        form.addRow('Seed (повторяемость)',self.seed)
        l=self.box('Параметры фильтра')
        form=QFormLayout();l.addLayout(form)
        self.filter=QComboBox();self.filter.addItems(['Гауссов','Усредняющий','Медианный','Пороговый','Адаптивный','Своя маска'])
        form.addRow('Фильтр',self.filter)
        self.size=QComboBox();self.size.addItems(['3','5','7'])
        form.addRow('Размер окна',self.size)
        self.sigma=spin(.01,20,1.,.1,3);form.addRow('СКО ядра σ',self.sigma)
        self.threshold=spin(0,100,11.,1.,2);form.addRow('Порог, % полной шкалы',self.threshold)
        self.kernel=np.ones((3,3))/9
        self.size.currentTextChanged.connect(self.resize_kernel)
        btn=QPushButton('Редактор собственной маски линейного фильтра')
        self.add_matrix(btn,'Своя маска фильтра', 'kernel');l.addWidget(btn)
        l=self.box('Домашнее задание','Расчёты')
        form=QFormLayout();l.addLayout(form)
        self.variant=QComboBox();self.variant.addItems([str(n) for n in lab65.HOME_VARIANTS])
        self.variant.currentTextChanged.connect(self.sync_home_sigma)
        form.addRow('Вариант (1–6)',self.variant)
        self.home_sigma=spin(.01,20,.3,.1,3);form.addRow('Гауссово ядро σ для домашнего задания',self.home_sigma)
        self.home_matrix=np.asarray(lab65.HOME_VARIANTS[1],dtype=float)
        btn=QPushButton('Редактор матрицы 4×4 (свой вариант)')
        self.add_matrix(btn,'Матрица 4×4 для медианы','home_matrix');l.addWidget(btn)
        self.add_btn(l,'Рассчитать домашнее задание',self.run_home)
        l=self.box('Отдельное наложение шума и фильтрация файла','Фильтрация')
        self.noisy_input=FilePicker('Зашумлённый (или произвольный) снимок:');l.addWidget(self.noisy_input)
        self.manual_image=FilePicker('Результат/изображение для анализа:');l.addWidget(self.manual_image)
        l.addWidget(QLabel('Для фильтрации используется файл выше; если он не выбран — исходное изображение.'))
        self.add_btn(l,'1. Создать только шум → сохранить отдельный BMP',self.create_noise)
        self.add_btn(l,'2. Применить фильтр к уже выбранному снимку',self.filter_existing)
        self.add_btn(l,'3. Открыть выбранный снимок',self.show_selected)
        self.add_btn(l,'4. Сравнить выбранный снимок с исходным (PSNR/MSE)',self.compare_selected)
        self.sigma_noise=spin(0,255,6,1,2)
        self.auto_noise_sigma=QCheckBox('Оценить σ по эталону автоматически (для адаптивного фильтра)')
        self.auto_noise_sigma.setChecked(True)
        f=QFormLayout();f.addRow('Ручная σ шума, уровни пикселя',self.sigma_noise)
        l.addLayout(f);l.addWidget(self.auto_noise_sigma)
        l=self.box('Выполнение','Отчёт')
        self.add_btn(l,'Преобразовать и рассчитать текущий вариант',self.run_one)
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЕТА',self.run_report)
        self.left.addStretch(1)
        self.restore({'image':self.image,'noise':self.noise,'noise_val':self.noise_val,
                      'interpret':self.interpret,'seed':self.seed,'filter':self.filter,'size':self.size,
                      'sigma':self.sigma,'threshold':self.threshold,'variant':self.variant,'home_sigma':self.home_sigma,
                      'noisy_input':self.noisy_input,'manual_image':self.manual_image,
                      'sigma_noise':self.sigma_noise,'auto_noise_sigma':self.auto_noise_sigma})
        self._saved_matrices=['kernel','home_matrix'];self.load_stored_matrices()
    def create_noise(self):
        try:self.launch_manual(manual_ops.noise_only,{'input':self.image.path(),
              'noise_type':self.noise.currentText(),'noise_value':self.noise_val.value(),
              'noise_interpretation':self.interpret.currentText(),'seed':self.seed.value()})
        except Exception as e:self.error(str(e))
    def filter_existing(self):
        try:
            image=self.noisy_input.path() or self.manual_image.path() or self.image.path()
            self.launch_manual(manual_ops.filter_only,{'input':image,
              'reference':self.image.path() if image!=self.image.path() else '',
              'filter':self.filter.currentText(),'size':int(self.size.currentText()),
              'sigma':self.sigma.value(),'threshold':self.threshold.value(),
              'sigma_noise':self.sigma_noise.value(),'sigma_noise_auto':self.auto_noise_sigma.isChecked(),
              'kernel':self.kernel.copy()})
        except Exception as e:self.error(str(e))
    def show_selected(self):
        try:self.launch_manual(manual_ops.view_image,{'input':self.manual_image.path() or self.noisy_input.path() or self.image.path()})
        except Exception as e:self.error(str(e))
    def compare_selected(self):
        try:self.launch_manual(manual_ops.compare_images,{'lab':65,
              'reference':self.image.path(),'candidate':self.manual_image.path() or self.noisy_input.path()})
        except Exception as e:self.error(str(e))
    def resize_kernel(self):
        n=int(self.size.currentText());self.kernel=np.full((n,n),1./n**2)
    def sync_home_sigma(self):
        k=int(self.variant.currentText());self.home_matrix=np.array(lab65.HOME_VARIANTS[k],dtype=float)
        self.home_sigma.setValue(lab65.HOME_SIGMAS[k])
    def cfg(self):return {'image':self.image.path(),'noise_type':self.noise.currentText(),
             'noise_value':self.noise_val.value(),'noise_interpretation':self.interpret.currentText(),
             'seed':self.seed.value(),'filter':self.filter.currentText(),
             'size':int(self.size.currentText()),'sigma':self.sigma.value(),
             'threshold':self.threshold.value(),'kernel':self.kernel.copy(),
             'home_variant':int(self.variant.currentText()),'home_matrix':self.home_matrix.copy(),
             'home_sigma':self.home_sigma.value()}
    def run_one(self):self.start(lab65.single,self.cfg())
    def run_report(self):self.start(lab65.run_all,self.cfg())
    def run_home(self):
        output=io.result_dir(65)/'домашнее задание'
        data=lab65.homework(self.cfg(),output);self.log_msg(data['text'])
        QMessageBox.information(self,'Рассчитано','Медианный фильтр и гауссово ядро сохранены в папку результатов.')


class FFmpegTab(BaseLab):
    VIDEO_FILTER='Видео (*.mkv *.mp4 *.mov *.avi *.webm *.mpg *.mpeg *.y4m *.raw);;Все файлы (*)'
    def __init__(self):
        super().__init__('FFmpeg','Видеокодеки: качество / битрейт / скорость')
        l=self.box('FFmpeg и исходная последовательность 4K','Источник')
        self.video=FilePicker('Видеофайл 4K:',filter_string=self.VIDEO_FILTER);l.addWidget(self.video)
        self.ffmpeg=QLineEdit('ffmpeg');self.ffprobe=QLineEdit('ffprobe')
        f=QFormLayout();f.addRow('Исполняемый ffmpeg',self.ffmpeg);f.addRow('Исполняемый ffprobe',self.ffprobe);l.addLayout(f)
        self.add_btn(l,'Проверить FFmpeg и кодировщики',self.check_codecs)
        l=self.box('Разрешения и кодеки','Настройки')
        self.codec_checks={}
        checks=QHBoxLayout()
        for name in lab_ffmpeg.CODECS:
            ck=QCheckBox(name);ck.setChecked(True);checks.addWidget(ck);self.codec_checks[name]=ck
        l.addLayout(checks)
        self.resolutions=QLineEdit(';'.join(lab_ffmpeg.resolution_label(x) for x in lab_ffmpeg.RESOLUTIONS))
        self.rate_resolutions=QLineEdit(';'.join(lab_ffmpeg.resolution_label(x) for x in lab_ffmpeg.BITRATE_RESOLUTIONS))
        f=QFormLayout();f.addRow('Задание 1, ≥5 размеров (ШxВ;...)',self.resolutions)
        f.addRow('Задание 2, ≥3 размеров',self.rate_resolutions);l.addLayout(f)
        l=self.box('Битрейты и одиночное кодирование','Настройки')
        f=QFormLayout();l.addLayout(f)
        self.codec=QComboBox();self.codec.addItems(list(lab_ffmpeg.CODECS))
        self.one_resolution=QComboBox();self.one_resolution.addItems([lab_ffmpeg.resolution_label(x) for x in lab_ffmpeg.RESOLUTIONS])
        self.bitrate=QSpinBox();self.bitrate.setRange(1000,300_000_000);self.bitrate.setSingleStep(500_000);self.bitrate.setValue(8_000_000)
        self.multipliers=QLineEdit('3;1;0.5;0.25;0.05')
        f.addRow('Одиночный кодек',self.codec)
        f.addRow('Одиночное разрешение',self.one_resolution)
        f.addRow('Битрейт задачи 1, бит/с',self.bitrate)
        f.addRow('Задание 2: множители от R0',self.multipliers)
        hint=QLabel('R0 определяется реальным кодированием без -b:v для каждой пары кодек/разрешение. '
                    'Битрейт не меняет частоту кадров и скорость воспроизведения.');hint.setWordWrap(True);l.addWidget(hint)
        l=self.box('Отдельное преобразование и кодирование видео','Отдельные операции')
        self.ref_video=FilePicker('Готовый эталон FFV1:',filter_string=self.VIDEO_FILTER);l.addWidget(self.ref_video)
        self.result_video=FilePicker('Закодированное видео:',filter_string=self.VIDEO_FILTER);l.addWidget(self.result_video)
        self.add_btn(l,'1. Подготовить один эталон выбранного разрешения',self.prepare_single_ref)
        self.add_btn(l,'2. Закодировать только выбранное видео (без PSNR)',self.encode_single_video)
        self.add_btn(l,'3. Рассчитать PSNR/SSIM двух готовых файлов',self.measure_video)
        f=QFormLayout();l.addLayout(f)
        self.frame_seconds=spin(0,100000,0,.5,3);f.addRow('Время кадра, с',self.frame_seconds)
        self.add_btn(l,'4. Извлечь выбранный кадр в PNG',self.extract_frame)
        l.addWidget(QLabel('Одиночное кодирование использует готовый эталон, если он выбран; иначе исходный файл.'))
        l=self.box('Операции','Отчёт')
        self.add_btn(l,'Подготовить эталоны FFV1 (бикубическое масштабирование)',self.prepare)
        self.add_btn(l,'Закодировать один вариант + PSNR/SSIM + сравнение',self.run_one)
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЕТА',self.run_report)
        self.add_btn(l,'Открыть последнее кодированное видео',self.open_video)
        note=QLabel('Полная серия: 4 кодека × 5 разрешений (20 сравнений), '
                    '4 × 3 × 5 режимов битрейта (60 измерений), скорость кодирования '
                    'в кадр/с и нормировка H.264 1920×1080 = 1. Высокая вычислительная нагрузка при 4K. '
                    'Субъективные оценки вводятся вручную.')
        note.setWordWrap(True);l.addWidget(note)
        self.left.addStretch(1)
        self.restore({'video':self.video,'ffmpeg':self.ffmpeg,'ffprobe':self.ffprobe,'codec':self.codec,
                      'one_resolution':self.one_resolution,'bitrate':self.bitrate,
                      'resolutions':self.resolutions,'rate_resolutions':self.rate_resolutions,
                      'multipliers':self.multipliers,'ref_video':self.ref_video,
                      'result_video':self.result_video,'frame_seconds':self.frame_seconds})
        for name,check in self.codec_checks.items():
            v=self.settings.value(f'labFFmpeg/codec_{name}',None)
            if v is not None:check.setChecked(str(v).lower()=='true')
        self.last_video=None
    def _toolpaths(self):
        return {'ffmpeg':self.ffmpeg.text().strip() or 'ffmpeg',
                'ffprobe':self.ffprobe.text().strip() or 'ffprobe'}
    def prepare_single_ref(self):
        try:self.launch_manual(manual_ops.video_prepare,{**self._toolpaths(),
              'source':self.video.path(),'size':self._res_list(self.one_resolution.currentText())[0]})
        except Exception as e:self.error(str(e))
    def encode_single_video(self):
        try:self.launch_manual(manual_ops.video_encode,{**self._toolpaths(),
              'source':self.ref_video.path() or self.video.path(),
              'codec':self.codec.currentText(),'bitrate':self.bitrate.value()})
        except Exception as e:self.error(str(e))
    def measure_video(self):
        try:self.launch_manual(manual_ops.video_metrics,{**self._toolpaths(),
              'reference':self.ref_video.path(),'candidate':self.result_video.path()})
        except Exception as e:self.error(str(e))
    def extract_frame(self):
        try:self.launch_manual(manual_ops.video_frame,{**self._toolpaths(),
              'source':self.result_video.path() or self.video.path(),
              'seconds':self.frame_seconds.value()})
        except Exception as e:self.error(str(e))
    @staticmethod
    def _res_list(value):
        import re
        sizes=[]
        for token in re.split(r'[;,\s]+',value.strip()):
            if not token:continue
            mat=re.fullmatch(r'(\d+)[xх×](\d+)',token,re.I)
            if not mat:raise ValueError(f'Неверное разрешение «{token}». Пример: 1920x1080')
            sizes.append((int(mat.group(1)),int(mat.group(2))))
        if not sizes:raise ValueError('Список разрешений пуст')
        return sizes
    def cfg(self,full=False):
        sizes=self._res_list(self.resolutions.text())
        rate=self._res_list(self.rate_resolutions.text())
        codecs=[k for k,w in self.codec_checks.items() if w.isChecked()]
        if not codecs:raise ValueError('Отметьте кодеки')
        try:multipliers=[float(x.replace(',','.')) for x in self.multipliers.text().split(';') if x.strip()]
        except ValueError:raise ValueError('Множители: 3;1;0.5;0.25;0.05')
        if any(x<=0 for x in multipliers):raise ValueError('Множители должны быть > 0')
        if full:
            required={(4096,2160),(1920,1080),(1280,720)}
            if len(sizes)<5 or not required.issubset(set(sizes)):
                raise ValueError('Для полного отчёта требуется не менее 5 разрешений, включая 4096x2160, 1920x1080, 1280x720')
            if len(rate)<3 or not set(rate).issubset(set(sizes)):
                raise ValueError('В задании 2 должно быть не менее 3 разрешений из задания 1')
            if len(multipliers)<5 or not {3.,1.,.5,.25,.05}.issubset(set(multipliers)):
                raise ValueError('В задании 2 нужны множители 3, 1, 0.5, 0.25, 0.05')
            if set(codecs)!=set(lab_ffmpeg.CODECS):
                raise ValueError('Для полного отчёта нужны все 4 кодека')
        return {'source':self.video.path(),'ffmpeg':self.ffmpeg.text().strip(),
            'ffprobe':self.ffprobe.text().strip(),'codecs':codecs,'codec':self.codec.currentText(),
            'single_resolution':self._res_list(self.one_resolution.currentText())[0],
            'resolutions':sizes,'bitrate_resolutions':rate,'multipliers':multipliers,
            'bitrate_bps':self.bitrate.value()}
    def check_codecs(self):
        try:
            cfg=self.cfg()
            ffmpeg,ffprobe=lab_ffmpeg._checked_tools(cfg['ffmpeg'],cfg['ffprobe'])
            availability=lab_ffmpeg.available_codecs(ffmpeg)
            self.log_msg('Сборка FFmpeg: '+str(availability))
            if self.video.path():self.log_msg('Исходное видео: '+json.dumps(lab_ffmpeg.probe(self.video.path(),ffprobe),ensure_ascii=False))
            QMessageBox.information(self,'Проверка FFmpeg','\n'.join(f'{c}: '+('доступен' if a else 'НЕТ') for c,a in availability.items()))
        except Exception as e:self.error(str(e))
    def prepare(self):
        try:self.start(lab_ffmpeg.prepare,self.cfg())
        except Exception as e:self.error(str(e))
    def run_one(self):
        try:self.start(lab_ffmpeg.single,self.cfg())
        except Exception as e:self.error(str(e))
    def run_report(self):
        try:self.start(lab_ffmpeg.run_all,self.cfg(full=True))
        except Exception as e:self.error(str(e))
    def open_video(self):
        if not self.last_video or not Path(self.last_video).is_file():
            QMessageBox.information(self,'Видео','Сначала выполните одиночное кодирование или полный отчёт.');return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.last_video).resolve())))
    def save_state(self):
        super().save_state()
        for name,check in self.codec_checks.items():
            self.settings.setValue(f'labFFmpeg/codec_{name}',check.isChecked())



class AudacityTab(BaseLab):
    """Численное сопровождение лабораторной Audacity; слуховые оценки остаются ручными."""
    def __init__(self):
        super().__init__('Audacity','Передискретизация и сжатие звука')
        l=self.box('Исходные данные','Источник')
        self.music=FilePicker('Музыка без потерь:',filter_string='Аудио без потерь (*.flac *.wav *.aif *.aiff);;Все файлы (*)')
        l.addWidget(self.music)
        self.use_noise=QCheckBox('Дополнительно создать и исследовать белый шум');self.use_noise.setChecked(True)
        l.addWidget(self.use_noise)
        f=QFormLayout();l.addLayout(f)
        self.duration=spin(.5,180,12,.5,1);f.addRow('Длительность исходного фрагмента, с',self.duration)
        self.seed=QSpinBox();self.seed.setRange(0,2_000_000_000);self.seed.setValue(42);f.addRow('Seed для повторяемого шума',self.seed)
        self.tone=QComboBox();self.tone.addItems(['1000','440']);f.addRow('Контрольный тон, Гц (1 с)',self.tone)
        l=self.box('Часть I: передискретизация','Передискретизация')
        l.addWidget(QLabel('Цепочка 96 000 → 44 100 → 48 000 → 32 000 → 44 100 Гц.\n'
                           'После каждого этапа сохраняется WAV и график спектра.'))
        self.add_btn(l,'Выполнить каскадную передискретизацию',self.run_resample)
        l=self.box('Часть II: сравнение аудиокодеков','Кодирование')
        f=QFormLayout();l.addLayout(f)
        self.codec=QComboBox();self.codec.addItems(list(lab_audacity.ENCODERS))
        f.addRow('Выбранный кодек',self.codec)
        self.bitrates=QLineEdit('320;160;80;40;20');f.addRow('Битрейты, кбит/с',self.bitrates)
        self.codec_rate=QComboBox();self.codec_rate.addItems(['0','44100','48000']);f.addRow('Частота экспорта, Гц (0 — исходная)',self.codec_rate)
        self.ffmpeg_path=QLineEdit('ffmpeg');f.addRow('ffmpeg.exe / PATH',self.ffmpeg_path)
        l.addWidget(QLabel('Каждый битрейт кодируется заново из исходного WAV, не из предыдущего MP3.\n'
                           'Неподдержанные битрейты фиксируются в протоколе, не подменяются.'))
        self.add_btn(l,'Закодировать и измерить выбранные битрейты',self.run_codec)
        l=self.box('Обработка отдельного файла','Отдельные операции')
        self.manual_audio=FilePicker('Выбранный аудиофайл:',filter_string='Аудио (*.wav *.flac *.aif *.aiff *.mp3 *.m4a *.ogg *.ac3);;Все файлы (*)')
        l.addWidget(self.manual_audio)
        f=QFormLayout();l.addLayout(f)
        self.target_rate=QSpinBox();self.target_rate.setRange(8000,384000);self.target_rate.setValue(44100)
        f.addRow('Целевая частота, Гц',self.target_rate)
        self.single_bitrate=QSpinBox();self.single_bitrate.setRange(8,512);self.single_bitrate.setValue(160)
        f.addRow('Битрейт отдельного экспорта, кбит/с',self.single_bitrate)
        self.add_btn(l,'1. Передискретизировать один WAV/FLAC → WAV',self.resample_one_file)
        self.add_btn(l,'2. Закодировать один файл выбранным кодеком',self.encode_one_file)
        self.audio_cmp_ref=FilePicker('Эталон для разности:',filter_string='Аудио (*.*)')
        self.audio_cmp_test=FilePicker('Кодированный или обработанный:',filter_string='Аудио (*.*)')
        l.addWidget(self.audio_cmp_ref);l.addWidget(self.audio_cmp_test)
        self.has_marker=QCheckBox('В обоих файлах есть контрольный тон 0,5–1,5 с (выравнивание)')
        l.addWidget(self.has_marker)
        self.manual_channels=QComboBox();self.manual_channels.addItems(['1','2']);self.manual_channels.setCurrentText('2')
        f=QFormLayout();f.addRow('Каналы для сравнения',self.manual_channels);l.addLayout(f)
        self.add_btn(l,'3. Измерить RMS / SNR и построить спектры двух файлов',self.compare_two_audio)
        l=self.box('Отчёт','Отчёт')
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЁТА',self.run_report)
        l.addWidget(QLabel('Результаты: WAV, файлы кодеков, разности, спектры, CSV и ПРОТОКОЛ_ОТЧЕТА.txt.\n'
                           'Субъективное прослушивание и нормативную проверку ГОСТ выполняет человек.'))
        self.left.addStretch(1)
        self.restore({'music':self.music,'use_noise':self.use_noise,'duration':self.duration,
                      'seed':self.seed,'tone':self.tone,'codec':self.codec,'bitrates':self.bitrates,
                      'codec_rate':self.codec_rate,'ffmpeg_path':self.ffmpeg_path,
                      'manual_audio':self.manual_audio,'target_rate':self.target_rate,
                      'single_bitrate':self.single_bitrate,'audio_cmp_ref':self.audio_cmp_ref,
                      'audio_cmp_test':self.audio_cmp_test,'has_marker':self.has_marker,
                      'manual_channels':self.manual_channels})
    def resample_one_file(self):
        try:self.launch_manual(manual_ops.audio_resample,{'input':self.manual_audio.path() or self.music.path(),
                    'rate':self.target_rate.value()})
        except Exception as e:self.error(str(e))
    def encode_one_file(self):
        try:self.launch_manual(manual_ops.audio_encode,{'input':self.manual_audio.path() or self.music.path(),
                    'codec':self.codec.currentText(),'rate':int(self.codec_rate.currentText()),
                    'bitrate_kbps':self.single_bitrate.value(),'ffmpeg':self.ffmpeg_path.text().strip() or 'ffmpeg'})
        except Exception as e:self.error(str(e))
    def compare_two_audio(self):
        try:self.launch_manual(manual_ops.audio_compare,{'reference':self.audio_cmp_ref.path(),
                    'candidate':self.audio_cmp_test.path(),'rate':self.target_rate.value(),
                    'channels':int(self.manual_channels.currentText()),'has_marker':self.has_marker.isChecked(),
                    'ffmpeg':self.ffmpeg_path.text().strip() or 'ffmpeg'})
        except Exception as e:self.error(str(e))
    def cfg(self):
        nums=[int(v.strip()) for v in self.bitrates.text().replace(',',';').split(';') if v.strip()]
        if not nums or any(x<8 or x>512 for x in nums):raise ValueError('Некорректный список битрейтов')
        return {'music':self.music.path(),'use_noise':self.use_noise.isChecked(),
                'duration':self.duration.value(),'seed':self.seed.value(),'tone':int(self.tone.currentText()),
                'codec':self.codec.currentText(),'bitrates':nums,'codec_rate':int(self.codec_rate.currentText()),
                'ffmpeg':self.ffmpeg_path.text().strip() or 'ffmpeg'}
    def _run(self,mode,full=False):
        try:
            if full:self.start(lab_audacity.run_all,self.cfg())
            else:self.start(lab_audacity.single,{**self.cfg(),'mode':mode})
        except Exception as e:self.error(str(e))
    def run_resample(self):self._run('resample')
    def run_codec(self):self._run('codec')
    def run_report(self):self._run('all',True)
    def edit_ratings(self):
        QMessageBox.information(self,'Субъективная оценка',
            'Прослушайте исходные и сжатые файлы в наушниках на одинаковой громкости. '
            'В файле «таблица_кодеки.csv» заполните столбец «оценка_на_слух» вручную.')


class TimedDSIS(QDialog):
    """DSIS-I: крупные кликабельные баллы; поздние голоса помечаются."""
    def __init__(self,reference,test,parent=None):
        super().__init__(parent)
        self.reference=QPixmap.fromImage(self._to_image(reference))
        self.test=QPixmap.fromImage(self._to_image(test))
        self.score=None;self.step=-1;self._image=None
        self.late=False;self.expired=False;self.vote_started=0.
        self.setWindowTitle('ITU-R BT.500-15 · DSIS, вариант I')
        self.setStyleSheet('QDialog { background: #808080; }')
        layout=QVBoxLayout(self)
        self.hint=QLabel()
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet('background: #eeeeee; color: #141414; padding: 18px; font-size: 17px;')
        layout.addWidget(self.hint)
        self.canvas=QLabel();self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        layout.addWidget(self.canvas,1)
        self.buttons=QWidget();vote_row=QHBoxLayout(self.buttons)
        self.vote_buttons={}
        labels={5:'5\nНезаметно',4:'4\nЗаметно, но\nне раздражает',3:'3\nСлегка раздражает',
                2:'2\nРаздражает',1:'1\nОчень раздражает'}
        for grade in range(5,0,-1):
            button=QPushButton(labels[grade])
            button.setAutoDefault(False)
            button.setToolTip(lab_itu500.SCALE[grade])
            button.setMinimumSize(110,92)
            button.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked=False,v=grade:self.vote(v))
            vote_row.addWidget(button,1)
            self.vote_buttons[grade]=button
        self.buttons.hide()
        layout.addWidget(self.buttons)
        self.remaining=QLabel('');self.remaining.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.remaining.setStyleSheet('color: #121212; font-size: 18px;')
        layout.addWidget(self.remaining)
        self.hint.hide()
        self.remaining.hide()
        layout.setContentsMargins(0,0,0,0)
        self.skip_button=QPushButton('Завершить без оценки')
        self.skip_button.clicked.connect(self.reject);self.skip_button.hide()
        layout.addWidget(self.skip_button)
        self.timer=QTimer(self);self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.clock=QTimer(self);self.clock.setInterval(250)
        self.clock.timeout.connect(self.update_countdown)
    @staticmethod
    def _to_image(arr):
        a=np.ascontiguousarray(m.as_u8(arr)[...,:3])
        return QImage(a.data,a.shape[1],a.shape[0],a.strides[0],QImage.Format.Format_RGB888).copy()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self._image is not None:
            self.canvas.setPixmap(self._image.scaled(self.canvas.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
    def _picture(self,pm):
        self._image=pm
        if pm is None:self.canvas.clear()
        else:self.canvas.setPixmap(pm.scaled(self.canvas.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
    def showEvent(self,event):
        super().showEvent(event)
        if self.step==-1:
            QTimer.singleShot(0,self,self.begin)

    def begin(self):
        if self.step!=-1:return
        self.layout().activate();self.step=0;self.advance()
    def advance(self):
        if self.step==0:
            self.setStyleSheet('QDialog { background: #808080; }')
            self._picture(self.reference);self.timer.start(10000)
        elif self.step==1:
            self.setStyleSheet('QDialog { background: #808080; }')
            self._picture(None);self.timer.start(3000)
        elif self.step==2:
            self.setStyleSheet('QDialog { background: #808080; }')
            self._picture(self.test);self.timer.start(10000)
        elif self.step==3:
            self.setStyleSheet('QDialog { background: #808080; }')
            self._picture(None)
            self.hint.setText('Насколько мешали искажения второго изображения? Выберите один балл мышью или клавишей 1–5.')
            self.hint.show();self.buttons.show();self.remaining.show()
            self.vote_started=time.monotonic()
            self.clock.start();self.timer.start(11000)
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.clock.stop();self.remaining.clear()
            if self.score is not None:self.accept()
            else:
                self.expired=True
                self.hint.setText('11 секунд истекли. Можно выбрать оценку сейчас — '
                    'она будет сохранена как поздняя, с пометкой об отклонении от регламента.')
                self.hint.show();self.skip_button.show()
            return
        self.step+=1
    def update_countdown(self):
        if self.step==4 and not self.expired:
            label='Завершение через' if self.score is not None else 'Время для оценки'
            self.remaining.setText(f'{label} {max(0.,11-(time.monotonic()-self.vote_started)):.1f} с')
    def vote(self,value):
        if self.step!=4 or self.score is not None:return
        self.score=int(value)
        self.late=self.expired or time.monotonic()-self.vote_started>11.
        self.buttons.hide()
        self.hint.setText(f'Оценка {value} — {lab_itu500.SCALE[value]}. Принята.'
                          + (' Вне установленного интервала.' if self.late else ''))
        self.hint.show()
        if self.expired:self.accept()
    def keyPressEvent(self,event):
        if self.step==4 and Qt.Key.Key_1<=event.key()<=Qt.Key.Key_5:
            self.vote(int(event.key()-Qt.Key.Key_0));event.accept();return
        super().keyPressEvent(event)
    def reject(self):
        if self.score is not None:
            self.accept()
            return
        self.timer.stop();self.clock.stop();super().reject()
    def accept(self):
        self.timer.stop();self.clock.stop();super().accept()

class ITU500Tab(BaseLab):
    def __init__(self):
        super().__init__('ITU500','Субъективная оценка ITU-R BT.500 (DSIS)')
        l=self.box('Эталон и тестовое изображение','Изображения')
        self.reference=FilePicker('Эталон:');self.tested=FilePicker('Готовый тест (необязательно):')
        l.addWidget(self.reference);l.addWidget(self.tested)
        l=self.box('Подготовка теста, если отдельный файл не выбран','Изображения')
        f=QFormLayout();l.addLayout(f)
        self.distortion=QComboBox();self.distortion.addItems(['Gaussian blur','JPEG'])
        f.addRow('Тип искажения',self.distortion)
        self.radius=spin(0,30,1.5,.25,2);f.addRow('Радиус Gaussian blur, px',self.radius)
        self.quality=QSpinBox();self.quality.setRange(1,100);self.quality.setValue(50)
        f.addRow('JPEG Quality, %',self.quality)
        self.add_btn(l,'Подготовить изображения и сравнить',self.prepare)
        l=self.box('Предъявление DSIS и реальные оценки','Оценивание')
        f=QFormLayout();l.addLayout(f)
        self.observer=QLineEdit();self.observer.setPlaceholderText('Например, Н1')
        f.addRow('Код наблюдателя (не автор)',self.observer)
        l.addWidget(QLabel('Показ F5-аналога: эталон 10 с → серый 3 с → тест 10 с → оценка 11 с.\n'
                           'Показывать каждому наблюдателю отдельно на одном и том же дисплее.'))
        self.add_btn(l,'ЗАПУСТИТЬ ПОКАЗ И ПРИНЯТЬ ОЦЕНКУ',self.present)
        l.addWidget(QLabel('Ручная запись после просмотра (кнопки с оценками):'))
        grades=QGridLayout()
        for index,score in enumerate((5,4,3,2,1)):
            b=QPushButton(f'{score} — {lab_itu500.SCALE[score]}')
            b.setMinimumHeight(58)
            b.clicked.connect(lambda checked=False,value=score:self.vote_manual(value))
            grades.addWidget(b,index,0)
        l.addLayout(grades)
        self.add_btn(l,'Показать собранные оценки',self.view_scores)
        l=self.box('Обработка и результаты','Результаты')
        self.add_btn(l,'Пересчитать только статистику выставленных оценок',self.calc_stats)
        self.add_btn(l,'ЗАПУСТИТЬ ВСЕ ОПЕРАЦИИ ДЛЯ ОТЧЁТА',self.run_report)
        l.addWidget(QLabel('Формируются PNG, CSV, гистограмма, статистика и ПРОТОКОЛ_ОТЧЕТА.txt.\n'
                           'PSNR — только дополнительная объективная метрика; баллы ставит наблюдатель.'))
        self.left.addStretch(1)
        self.restore({'reference':self.reference,'tested':self.tested,'distortion':self.distortion,
                      'radius':self.radius,'quality':self.quality})
    def cfg(self):return {'reference':self.reference.path(),'tested':self.tested.path(),
                           'distortion':self.distortion.currentText(),'radius':self.radius.value(),
                           'quality':self.quality.value()}
    def prepare(self):
        try:self.start(lab_itu500.single,self.cfg())
        except Exception as e:self.error(str(e))
    def present(self):
        if self.worker is not None and self.worker.isRunning():return
        try:
            code=self.observer.text().strip()
            if not code:raise ValueError('Введите код наблюдателя, например Н1')
            cfg=self.cfg();ref,test,_=lab_itu500.stimuli(cfg)
            dialog=TimedDSIS(ref,test,self)
            dialog.setWindowState(dialog.windowState() | Qt.WindowState.WindowFullScreen)
            dialog.showFullScreen()
            if dialog.exec()==QDialog.DialogCode.Accepted and dialog.score is not None:
                file=lab_itu500.record_vote(cfg,code,dialog.score,
                    source='встроенный показ DSIS',late=dialog.late)
                self.log_msg(f'Реальная оценка наблюдателя {code}: {dialog.score}/5; сохранено: {file}')
                self.observer.clear()
            else:self.log_msg('Показ завершён без оценки; запись не сохранена')
        except Exception as e:self.error(str(e))
    def vote_manual(self,score):
        try:
            code=self.observer.text().strip()
            if not code:raise ValueError('Введите код наблюдателя для выставления оценки')
            confirmation=QMessageBox.question(self,'Ручная оценка',
                'Наблюдатель уже посмотрел изображения?\n'
                'Время ручной оценки не контролируется и будет отмечено в протоколе.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if confirmation!=QMessageBox.StandardButton.Yes:return
            cfg=self.cfg()
            file=lab_itu500.record_vote(cfg,code,score,
                source='ручной ввод после показа',late=True)
            self.log_msg(f'{code}: оценка {score}/5, ручной ввод, сохранено: {file}')
            self.observer.clear()
        except Exception as exc:self.error(str(exc))
    def view_scores(self):
        path=io.result_dir('ITU500')/'оценки_наблюдателей.csv'
        if not path.exists():
            QMessageBox.information(self,'Оценки','Пока нет реальных оценок. Проведите показ.');return
        try:test_id=lab_itu500.experiment_id(self.cfg())
        except Exception as e:self.error(str(e));return
        rows=[r for r in io.read_csv(path) if r.get('эксперимент')==test_id]
        for r in rows:self.log_msg(f'{r.get("наблюдатель", "?")}: {r.get("оценка_DSIS", "?")} — {r.get("описание", "")}')
        self.log_msg(f'Оценок для выбранной пары изображений: {len(rows)} (ID {test_id})')
    def calc_stats(self):
        try:self.start(lab_itu500.statistics_only,self.cfg())
        except Exception as e:self.error(str(e))
    def run_report(self):
        try:self.start(lab_itu500.run_all,self.cfg())
        except Exception as e:self.error(str(e))
    def edit_ratings(self):self.view_scores()

def install_light_palette(app):
    """Force a readable light Qt/Fusion palette, including table selections."""
    app.setStyle('Fusion')
    palette=QPalette()
    base=QColor('#ffffff');text=QColor('#15191e')
    palette.setColor(QPalette.ColorRole.Window,QColor('#f4f5f7'))
    palette.setColor(QPalette.ColorRole.WindowText,text)
    palette.setColor(QPalette.ColorRole.Base,base)
    palette.setColor(QPalette.ColorRole.AlternateBase,QColor('#f0f3f6'))
    palette.setColor(QPalette.ColorRole.Text,text)
    palette.setColor(QPalette.ColorRole.Button,QColor('#eff1f4'))
    palette.setColor(QPalette.ColorRole.ButtonText,text)
    palette.setColor(QPalette.ColorRole.Highlight,QColor('#b8d8ff'))
    palette.setColor(QPalette.ColorRole.HighlightedText,QColor('#101820'))
    palette.setColor(QPalette.ColorRole.ToolTipBase,QColor('#ffffff'))
    palette.setColor(QPalette.ColorRole.ToolTipText,text)
    palette.setColor(QPalette.ColorRole.BrightText,QColor('#171717'))
    palette.setColor(QPalette.ColorRole.Link,QColor('#164b86'))
    palette.setColor(QPalette.ColorRole.PlaceholderText,QColor('#5b6472'))
    for role in (QPalette.ColorRole.Text,QPalette.ColorRole.WindowText,QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled,role,QColor('#666f7b'))
    app.setPalette(palette)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('LabSuite · Лабораторные работы')
        self.resize(1360,820);self.setMinimumSize(1000,620)
        self.tabs=QTabWidget();self.tabs.setObjectName('labs')
        self.labs=[Lab61Tab(),Lab64Tab(),Lab65Tab(),FFmpegTab(),AudacityTab(),ITU500Tab()]
        from .workflow import LabWorkspace
        self.workspaces=[LabWorkspace(lab) for lab in self.labs]
        for name,page in zip(('ЛР 61 · JPEG','ЛР 64 · Преобразования','ЛР 65 · Фильтры','ЛР 1 · Видео','ЛР 2 · Звук','ЛР 3 · Оценка DSIS'),self.workspaces):
            self.tabs.addTab(page,name)
            page.transfer_requested.connect(lambda path,source=page:self.transfer_result(source,path))
        panel=QWidget();column=QVBoxLayout(panel)
        top=QHBoxLayout();column.addLayout(top)
        brand=QLabel('LabSuite');brand.setObjectName('brand')
        top.addWidget(brand);top.addStretch()
        self.profile_summary=QLabel();self.profile_summary.setObjectName('muted')
        top.addWidget(self.profile_summary)
        self.profile_button=QPushButton('Данные отчёта')
        self.profile_button.setObjectName('profile')
        self.profile_button.setCheckable(True);top.addWidget(self.profile_button)
        self.profile_panel=QWidget();column.addWidget(self.profile_panel)
        options=QVBoxLayout(self.profile_panel);options.setContentsMargins(0,4,0,4)
        profile=QHBoxLayout();options.addLayout(profile)
        self.profile_button.toggled.connect(self.profile_panel.setVisible)
        self.profile_panel.hide()
        settings=QSettings('StudyTools','LabSuite_61_64_65')
        self.profile_fields={}
        for key,label in [('student_name','ФИО студента'),('student_group','Группа'),('brigade','Бригада')]:
            edit=QLineEdit(str(settings.value('report/'+key,'')))
            self.profile_fields[key]=edit
            edit.setToolTip('Используется при следующем формировании или обновлении отчёта; на вычисления не влияет.')
            edit.setPlaceholderText({'student_name':'ФИО для титульного листа','student_group':'Номер группы','brigade':'Необязательно'}[key])
            edit.textChanged.connect(lambda value,k=key:settings.setValue('report/'+k,value))
            profile.addWidget(QLabel(label));profile.addWidget(edit,2 if key=='student_name' else 1)
        def update_profile():
            summary='  ·  '.join(e.text().strip() for e in self.profile_fields.values() if e.text().strip())
            self.profile_summary.setToolTip(summary)
            self.profile_summary.setText(self.profile_summary.fontMetrics().elidedText(summary,Qt.TextElideMode.ElideRight,440))
        for edit in self.profile_fields.values():edit.textChanged.connect(update_profile)
        update_profile()
        self.template_picker=FilePicker('Шаблон Markdown для выбранной работы',filter_string='Markdown (*.md);;Все файлы (*)')
        def load_template(index):
            lab=self.labs[index].lab
            path=str(settings.value(f'report/templates/{lab}',settings.value('report/report_template','')))
            if path and Path(path).name.casefold()=='отчет.md' and (Path(path).parent/'report_context.json').exists():
                path='';settings.setValue(f'report/templates/{lab}','')
            self.template_picker.input.blockSignals(True)
            self.template_picker.set(path)
            self.template_picker.input.setPlaceholderText('Автоматически: '+reporting.template_for(lab).name)
            self.template_picker.input.blockSignals(False)
        def save_template(value):
            if value and Path(value).name.casefold()=='отчет.md' and (Path(value).parent/'report_context.json').is_file():
                self.template_picker.input.blockSignals(True)
                self.template_picker.set('')
                self.template_picker.input.blockSignals(False)
                settings.setValue(f'report/templates/{self.labs[self.tabs.currentIndex()].lab}','')
                tab=self.labs[self.tabs.currentIndex()]
                tab.last_folder=Path(value).parent
                tab.last_report=str(value)
                tab.report_dialog()
                tab.log_msg('Открыт готовый отчёт. Поле шаблона оставлено в автоматическом режиме.')
                return
            settings.setValue(f'report/templates/{self.labs[self.tabs.currentIndex()].lab}',value)
        self.template_picker.changed.connect(save_template)
        self.tabs.currentChanged.connect(load_template)
        load_template(self.tabs.currentIndex())
        options.addWidget(self.template_picker)
        column.addWidget(self.tabs,1)
        self.setCentralWidget(panel)
        from .workspace_design import STYLE
        self.setStyleSheet(STYLE)
    def transfer_result(self,source,path):
        import re
        options=[]
        for index,page in enumerate(self.workspaces):
            if page is source or page.busy:continue
            operation=page.operation
            candidates=[key for key in operation.inputs if page.fields[key].file and page.active(key)]
            if not candidates:continue
            for key in candidates:
                extensions=re.findall(r'\*\.([a-zA-Z0-9]+)',page.fields[key].widget.filter_string)
                if extensions and Path(path).suffix.lower().lstrip('.') not in extensions:continue
                label=self.tabs.tabText(index)+' → '+page.fields[key].label
                options.append((label,index,key))
        if not options:
            QMessageBox.information(self,'Передача результата','В других работах сейчас нет подходящих входных полей. Выберите в нужной работе операцию с файлом, затем повторите передачу.');return
        label,ok=QInputDialog.getItem(self,'Передать файл','Какое поле другой работы заполнить?',[option[0] for option in options],0,False)
        if ok:
            _,index,key=next(option for option in options if option[0]==label)
            page=self.workspaces[index];page.fields[key].widget.set(path);self.tabs.setCurrentIndex(index)
            page.validation.setText('Файл подставлен. '+page.validation.text())

    def closeEvent(self,event):
        if any(l.worker is not None and l.worker.isRunning() for l in self.labs):
            QMessageBox.warning(self,'Идет расчёт','Остановите запущенные операции перед закрытием приложения.')
            event.ignore();return
        for page in self.workspaces:page.save_state()
        for l in self.labs:l.save_state()
        super().closeEvent(event)


def main():
    import sys
    app=QApplication(sys.argv)
    app.setApplicationName('LabSuite 61 64 65 FFmpeg Audacity ITU500')
    install_light_palette(app)
    app.setFont(QFont('Segoe UI',9))
    window=MainWindow();window.show()
    return app.exec()
