"""Markdown reports from real run artifacts. No fabricated scores or conclusions."""
from __future__ import annotations
import csv
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

SPECS = {
 '61': ('JPEG: цветовая и пространственная избыточность',
        'Изучить субдискретизацию YUV, ДКП и влияние квантования.',
        ['Два BMP ≥200×200: nearest и bicubic, уменьшение ×4 или ×8',
         'YUV 4:4:4 / 4:2:2 / 4:2:0; масштабы Q: 1, 0.1, 0.5, 5, 20',
         'Матрицы квантования: низкие и высокие частоты; визуальная оценка 1–5'],
        'RGB → YCbCr → субдискретизация → блоки 8×8 → ДКП → квантование → зигзаг → энтропийное кодирование. Обратный тракт восстанавливает изображение. Энтропийная оценка модели не равна размеру JPEG.'),
 '64': ('Спектральные преобразования изображений',
        'Сравнить ДКП, Фурье, Адамар и целочисленное преобразование.',
        ['Домашнее задание 4×4 по цифрам a и b студенческого билета',
         'Два изображения; удаление частот 4×4 и субъективные оценки',
         'Пять масштабов квантования; DC для 4/8/16/32; вертикальные коэффициенты',
         'По 10 измерений времени; камера или BMP 24 бит 352×288'],
        'Блочное прямое преобразование → маска коэффициентов и квантование → обратное преобразование. DC задаёт среднее значение блока. PSNR характеризует пиксельную ошибку, время зависит от машины.'),
 '65': ('Пространственная фильтрация изображений',
        'Исследовать подавление гауссова и импульсного шума пространственными фильтрами.',
        ['Домашний вариант 1–6: медиана и гауссово ядро',
         'Серии уровней гауссова и импульсного шума',
         'Гауссов, медианный, пороговый, адаптивный фильтры; таблицы и графики PSNR',
         'Ручная оценка качества и искажений для каждого опыта'],
        'Свёртка сглаживает изображение; медиана устойчива к импульсам. Усиление сглаживания подавляет шум и детали. PSNR рассчитывается относительно исходного изображения.'),
 'FFmpeg': ('Видеокодирование FFmpeg',
        'Сравнить качество, битрейт и скорость AV1, H.265, H.264 и MPEG-2.',
        ['Источник 4K и сведения о происхождении',
         'Четыре кодека, не менее пяти разрешений; PSNR/SSIM и ручные оценки',
         'Не менее трёх разрешений и уровни R0×3, R0, R0×0.5, R0×0.25, R0×0.05',
         'Скорость: кадр/с и отношение к H.264 1920×1080; сопоставление результатов группы'],
        'Измерения выполняются внешними FFmpeg/ffprobe. Эталон каждого размера получается bicubic и сохраняется FFV1 без потерь. R0 измеряется при кодировании по умолчанию. Неподдержанные режимы фиксируются как ошибки.'),
 'Audacity': ('Передискретизация и сжатие звука',
        'Исследовать спектр, разностный сигнал и слышимые искажения музыки и белого шума.',
        ['Музыка без предыдущего сжатия с потерями и белый шум',
         'Метка 1 кГц/440 Гц внутри двух секунд тишины; каскад 96000→44100→48000→32000→44100',
         'Сжатие: 320/160/80/40/20 кбит/с; выравнивание до отсчёта',
         'Два прослушивания: первое и повторное по убыванию качества; сравнение оценок',
         'Вывод о спектре, слышимости и ГОСТ Р 52742-2007; при требовании — повтор в Audacity'],
        'resample_poly реализует полифазную передискретизацию. Разность формируется после выравнивания. Цифровые RMS/SNR без нормативного взвешивания не подтверждают соответствие ГОСТ; модель Python не заменяет редактор Audacity.'),
 'ITU500': ('Субъективная оценка по ITU-R BT.500-15',
        'Подготовить стимулы, провести DSIS и обработать реальные оценки наблюдателей.',
        ['Источник качественного изображения (желательно ITU-R BT.2245)',
         'Зафиксировать искажение, дисплей, освещение и расстояние просмотра',
         'DSIS I: эталон 10 с / серый 3 с / тест 10 с / голосование 11 с',
         'Не менее трёх одногруппников, исключая автора; среднее, S и доверительный интервал',
         'Встроенный показ или презентация F5, если её требует преподаватель'],
        'DSIS использует шкалу заметности искажений от 1 до 5. Среднее и доверительный интервал описывают собранную выборку. PSNR является дополнительной объективной метрикой и не определяет баллы людей.')
}
DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / 'templates' / 'report.md'
BUILTIN_TEMPLATES = {lab: DEFAULT_TEMPLATE.with_name(filename) for lab, filename in {
    '61': 'lab61.md', '64': 'lab64.md', '65': 'lab65.md',
    'FFmpeg': 'ffmpeg.md', 'Audacity': 'audacity.md', 'ITU500': 'itu500.md'
}.items()}
REPORT_NUMBERS = {'FFmpeg': '1', 'Audacity': '2', 'ITU500': '3'}
FIELD_NAMES = ('student_name', 'student_group', 'brigade', 'title', 'lab', 'report_number',
               'date', 'year', 'goal', 'body', 'tasks', 'theory', 'parameters', 'protocol',
               'results', 'hypothesis', 'conclusions', 'observations', 'conditions',
               'answers', 'sources', 'checklist', 'files', 'summary')


def template_for(lab, config=None):
    override = (config or {}).get('report_template')
    if override and Path(override).is_dir():
        raise ValueError('В поле шаблона выбран каталог. Папку результатов открывайте кнопкой «Предпросмотр отчёта».')
    if override and Path(override).name.casefold() == 'отчет.md' and (Path(override).parent/'report_context.json').exists():
        raise ValueError('Выбран готовый отчёт вместо шаблона. Очистите поле шаблона и откройте этот файл кнопкой «Предпросмотр отчёта».')
    return Path(override) if override else BUILTIN_TEMPLATES.get(str(lab), DEFAULT_TEMPLATE)


TOKEN = re.compile(r'{{\s*([A-Za-z_]\w*)\s*}}')


def text(value):
    return str(value if value is not None else '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('|', '&#124;').replace('\n', '<br>')


def link(path, root):
    return quote(path.relative_to(root).as_posix(), safe='/')


def table(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter=';'))
    if not rows:
        return '_Таблица пуста: измерения отсутствуют._'
    head, *data = rows
    return '\n'.join(['| ' + ' | '.join(map(text, head)) + ' |',
                      '| ' + ' | '.join(['---'] * len(head)) + ' |',
                      *['| ' + ' | '.join(text(v) if v else '—' for v in row) + ' |' for row in data]])


def render_template(template, fields):
    unknown = set(TOKEN.findall(template)) - fields.keys()
    if unknown:
        raise ValueError('Неизвестные поля шаблона: ' + ', '.join(sorted(unknown)))
    rendered = TOKEN.sub(lambda m: str(fields[m[1]]), template)
    # A custom title page cannot accidentally discard the experiment evidence.
    if 'body' not in TOKEN.findall(template) and not {'protocol', 'results', 'files'}.issubset(TOKEN.findall(template)):
        rendered += '\n\n' + fields['body']
    return rendered


def generate_report(folder, config, lab, result=None):
    root = Path(folder).resolve()
    code = str(lab)
    title, goal, tasks, theory = SPECS.get(code, (code, 'Выполнить выбранную операцию.', [], ''))
    result = result or {}
    if config.get('group_results'):
        from .group_results import combine
        combine(config['group_results'],root/'группа')
    else:
        for name in ('группа_исходные.csv','группа_сводка.csv'):
            (root/'группа'/name).unlink(missing_ok=True)
    notes = config.get('report_notes') or {}
    if not isinstance(notes,dict) or any(not isinstance(v,str) for v in notes.values()):
        raise ValueError('Заметки отчёта должны быть JSON-объектом с текстовыми значениями')
    manual = lambda key: notes.get(key, '').strip() or '_Заполнить студенту после выполнения соответствующего этапа._'
    files = sorted(p for p in root.rglob('*') if p.is_file() and p.name not in ('ОТЧЕТ.docx', 'ОТЧЕТ.md', 'ОТЧЕТ.html', 'report_context.json'))
    artifacts = []
    for p in files:
        if p.suffix.lower() == '.csv':
            artifacts.append((p.relative_to(root).as_posix(), '#### ' + text(p.relative_to(root)) + '\n\n' + table(p)))
    for p in files:
        if p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.bmp'):
            artifacts.append((p.relative_to(root).as_posix(), '#### ' + text(p.relative_to(root)) + f'\n\n![{text(p.stem)}]({link(p, root)})'))
    params = {k: v for k, v in config.items() if k not in ('report_notes', 'report_template')}
    details = []
    for p in files:
        if p.suffix.lower() in ('.txt', '.json'):
            raw = p.read_text(encoding='utf-8-sig')
            fence = '`' * max(3, max((len(m[0]) + 1 for m in re.finditer(r'`+', raw)), default=3))
            details += ['### ' + text(p.relative_to(root)), fence, raw, fence, '']
    from .report_layout import group_results
    now = datetime.now().astimezone()
    fields = {
        'student_name': text(config.get('student_name') or 'Не указано'),
        'student_group': text(config.get('student_group') or 'Не указана'),
        'brigade': text(config.get('brigade') or 'Не указана'),
        'title': title, 'lab': code, 'report_number': REPORT_NUMBERS.get(code, code),
        'date': now.isoformat(timespec='seconds'), 'year': str(now.year), 'goal': goal,
        'tasks': '\n'.join('- ' + item for item in tasks), 'theory': theory,
        'parameters': '```json\n' + json.dumps(params, ensure_ascii=False, indent=2, default=str) + '\n```',
        'protocol': str(result.get('operation', '')) + '\n\n' + '\n'.join(details),
        'results': group_results(code, artifacts),
        'checklist': '\n'.join('- [ ] ' + item for item in tasks) + '\n\nФлажки заполняет студент: наличие отчёта не означает выполнение всех опытов. Пустые оценки не заменяются расчётными баллами.',
        'files': '\n'.join(f'- [{text(p.relative_to(root))}]({link(p, root)})' for p in files) or '_Файлов нет._',
        'summary': f'В папке выбранной операции: {sum(p.suffix.lower()==".csv" for p in files)} CSV, '
                   f'{sum(p.suffix.lower() in (".png", ".bmp", ".jpg", ".jpeg") for p in files)} иллюстраций. '
                   'Статусы ошибок и неподдержанные режимы приведены в таблицах и протоколе. Это перечень файлов, а не подтверждение полноты задания.'
    }
    fields.update({key: manual(key) for key in ('hypothesis', 'conclusions', 'observations', 'conditions', 'answers', 'sources')})
    dsis = None
    if code == 'ITU500':
        from .dsis_report import report_data, export_word
        dsis = report_data(root, fields, notes, text)
    fields['body'] = '\n\n'.join([
        '## 1. Цель и задачи\n\n' + goal + '\n\n' + fields['tasks'],
        '## 2. Предварительный вывод\n\n' + fields['hypothesis'],
        '## 3. Теоретические сведения\n\n' + theory,
        '## 4. Пошаговый протокол\n\n' + fields['parameters'] + '\n\n' + fields['protocol'],
        '## 5. Сводные данные эксперимента\n\n' + fields['summary'] + '\n\n' + fields['results'],
        '## 6. Выводы и наблюдения\n\n' + fields['conclusions'] + '\n\n' + fields['observations'] + '\n\n' + fields['conditions'],
        '## 7. Контрольные вопросы и ответы\n\n' + fields['answers'],
        '## 8. Источники\n\nМетодические указания к работе ' + code + '; README LabSuite.\n\n' + fields['sources'],
        '## Приложение. Проверка полноты\n\n' + fields['checklist'],
        '## Файлы результатов\n\n' + fields['files']
    ])
    template_path = template_for(code, config)
    template = template_path.read_text(encoding='utf-8-sig')
    rendered = render_template(template, fields)
    target = root / 'ОТЧЕТ.md'
    target.write_text(rendered, encoding='utf-8')
    context = {'lab': code, 'config': config, 'operation': result.get('operation', '')}
    (root / 'report_context.json').write_text(json.dumps(context, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    from .report_html import export_html
    export_html(target)
    if dsis:
        export_word(root, fields, dsis)
    return target


def run_with_report(fn, config, lab, progress=lambda s: None, cancel=lambda: False):
    """Isolate runs so that a report never includes stale results of earlier runs."""
    cfg = dict(config)
    # Validate the template before running an expensive experiment.
    template = template_for(lab, cfg).read_text(encoding='utf-8-sig')
    render_template(template, dict.fromkeys(FIELD_NAMES, ''))
    from .external_ops import result_dir
    base = Path(cfg.get('output') or result_dir(lab))
    # Votes are retained at the configured ITU root; do not hide them in a new run.
    if str(lab) != 'ITU500':
        cfg['output'] = str(base / (datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:8]))
    result = fn(cfg, progress, cancel)
    if cancel():
        raise InterruptedError('Остановлено до формирования отчёта')
    if result.get('folder') and Path(result['folder']).resolve().is_relative_to(Path(cfg.get('output') or base).resolve()):
        result['operation'] = fn.__module__ + '.' + fn.__name__
        result['report'] = str(generate_report(result['folder'], cfg, lab, result))
        progress('Markdown-отчёт: ' + result['report'])
    return result
