"""Short, lab-specific descriptions for the two workspace modes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QHBoxLayout, QWidget, QScrollArea

PLANS = {
    61: ('JPEG и квантование', [
        'Подготовить Nearest и Bicubic из одного снимка или взять готовую пару.',
        'Выполнить серии А–Г с разными параметрами сжатия.',
        'Сравнить изображения, рассчитать ошибки и построить графики.'],
        'После расчёта можно внести собственные оценки изображений.'),
    64: ('Спектральные преобразования', [
        'Подготовить два изображения и кадр 352 × 288 для замера времени.',
        'Сравнить преобразования, размеры блоков и квантование.',
        'Проверить влияние DC и измерить время обработки.'],
        'Если нужны расчёты домашнего задания, укажите обе цифры билета.'),
    65: ('Шум и фильтрация', [
        'Подготовить изображения с разными уровнями шума.',
        'Проверить фильтры на зашумлённых и чистых данных.',
        'Сопоставить PSNR и рассчитать домашнее задание для выбранного варианта.'],
        'Для воспроизводимости используйте одно и то же начальное число генератора шума.'),
    'FFmpeg': ('Кодирование видео', [
        'Проверить исходный ролик 4K и подготовить эталоны.',
        'Проверить четыре кодека на серии разрешений и битрейтов.',
        'Сравнить PSNR, SSIM и скорость кодирования.'],
        'Полный расчёт 4K может занять много времени и места. Сборку FFmpeg можно проверить во вкладке «Вручную».'),
    'Audacity': ('Обработка звука', [
        'Подготовить фрагмент музыки и белый шум.',
        'Выполнить каскад передискретизации и сжатие на разных битрейтах.',
        'Сравнить спектры, разностные сигналы и отношение сигнал/шум.'],
        'Прослушайте файлы и внесите свои оценки после расчёта.'),
    'ITU500': ('Субъективная оценка DSIS I', [
        'Выбрать эталон и подготовить одну изменённую копию.',
        'Проверить условия, указать участников и создать презентацию.',
        'Показать пару каждому участнику и обработать выставленные баллы.'],
        'Нужно минимум три одногруппника, кроме автора. Список вводится перед началом показов.'),
}


def caption(text, role):
    label = QLabel(text)
    label.setObjectName(role)
    label.setWordWrap(True)
    return label


class Guide(QScrollArea):
    def __init__(self, lab):
        super().__init__()
        self.setWidgetResizable(True)
        self.setObjectName('guide')
        body = QWidget()
        body.setObjectName('guideBody')
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(16)
        self.plan=QWidget()
        layout.addWidget(self.plan)
        self.manual=QWidget()
        layout.addWidget(self.manual)
        layout.addStretch()
        details=QVBoxLayout(self.manual)
        details.setContentsMargins(0,0,0,0)
        details.setSpacing(16)
        self.title=caption('','planTitle')
        self.description=caption('','stepText')
        self.output=caption('','planNote')
        for widget in (self.title,self.description,self.output):details.addWidget(widget)
        layout=QVBoxLayout(self.plan)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(16)
        title, steps, note = PLANS[lab]
        layout.addWidget(caption(title, 'planTitle'))
        steps = steps + ['Сформировать и открыть отчёт с таблицами и иллюстрациями.']
        for i, text in enumerate(steps, 1):
            row = QHBoxLayout()
            row.setSpacing(12)
            number = caption(str(i), 'stepNumber')
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setFixedSize(28, 28)
            row.addWidget(number)
            row.addWidget(caption(text, 'stepText'), 1)
            layout.addLayout(row)
        layout.addWidget(caption(note, 'planNote'))
        layout.addStretch()


    def show_operation(self, operation):
        auto=operation.key=='full'
        self.plan.setVisible(auto)
        self.manual.setVisible(not auto)
        self.title.setText(operation.title)
        self.description.setText(operation.description)
        self.output.setText(operation.output)
        self.verticalScrollBar().setValue(0)


STYLE = """
QMainWindow, QWidget#workspace { background: #f3f5f9; }
QLabel#brand { color: #163464; font-size: 19px; font-weight: 700; }
QLabel#planTitle { color: #182f51; font-size: 19px; font-weight: 600; }
QLabel#stepNumber { background: #e7effe; color: #184f98; border-radius: 14px; font-weight: 600; }
QLabel#stepText { color: #233954; font-size: 14px; }
QLabel#planNote { background: #f0f5fc; border-radius: 6px; padding: 12px; color: #374d69; }
QLabel#validationMessage, QLabel#operationDescription, QLabel#muted { color: #485e79; }
QWidget#guideBody, QWidget#formPanel, QWidget#inputPage { background: white; }
QScrollArea#guide { border: none; }
QScrollArea#controls { background: white; border: 1px solid #d6dfeb; border-radius: 7px; }
QTabWidget#labs::pane { border: none; }
QTabWidget#labs > QTabBar::tab { background: transparent; color: #4b5f77; padding: 11px 14px; border-bottom: 3px solid transparent; }
QTabWidget#labs > QTabBar::tab:selected { color: #164d9e; border-bottom-color: #2364c4; font-weight: 600; }
QTabWidget#labs > QTabBar::tab:hover { background: #e9eff9; }
QTabWidget#results::pane { background: white; border: 1px solid #d6dfeb; }
QTabWidget#results > QTabBar::tab { background: #e7edf5; padding: 8px 13px; color: #3e526b; }
QTabWidget#results > QTabBar::tab:selected { background: white; color: #194b98; }
QWidget#workspace QPushButton, QPushButton#profile { padding: 6px 10px; border: 1px solid #cdd7e5; border-radius: 5px; background: #ffffff; color: #203a59; }
QWidget#workspace QPushButton:hover, QPushButton#profile:hover { background: #eaf1fc; }
QWidget#workspace QPushButton:disabled { color: #78869b; background: #edf1f6; }
QWidget#workspace QPushButton#mode { padding: 9px; font-weight: 600; }
QWidget#workspace QPushButton#mode:checked, QWidget#workspace QPushButton#primaryRun, QPushButton#primaryRun { background: #2059ae; color: white; border: 1px solid #2059ae; border-radius: 6px; padding: 8px; font-weight: 600; }
QWidget#workspace QPushButton#primaryRun:hover { background: #18488f; }
QWidget#workspace QPushButton#primaryRun:disabled, QPushButton#primaryRun:disabled { background: #dfe6ef; border-color: #d9e1ec; color: #536581; }
QWidget#workspace QPushButton#fold { text-align: left; border: none; color: #225299; padding: 6px 0; }
QWidget#workspace QPushButton:focus { border: 1px solid #3e78c9; }
QWidget#workspace QLineEdit, QWidget#workspace QComboBox, QWidget#workspace QSpinBox, QWidget#workspace QDoubleSpinBox { min-height: 25px; padding: 2px 5px; }
QWidget#workspace QGroupBox { border: none; margin-top: 12px; padding-top: 9px; }
QWidget#workspace QGroupBox::title { subcontrol-origin: margin; color: #203a59; font-weight: 600; }
"""
