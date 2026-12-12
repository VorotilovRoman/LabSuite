"""Readable DSIS results, including regeneration from a saved experiment."""
import json
from html import unescape

from . import external_ops as io
from .lab_itu500 import SCALE

CONDITIONS = {'origin': 'Сцена и источник', 'display': 'Дисплей, разрешение, масштаб',
              'distance': 'Расстояние', 'lighting': 'Освещение', 'deviations': 'Примечания'}


def report_data(root, fields, notes, escape):
    path = root / 'условия_и_статистика.json'
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if 'условия' not in data:
        return None  # Earlier versions have no structured session metadata.
    stats = data['статистика']
    n = data['число_наблюдателей']
    psnr = data['PSNR_только_объективный']
    params = [('Эталон', data['эталон']), ('Тест', data['тест']),
              ('Размер, пикс.', ' × '.join(map(str, data['разрешение']))),
              ('Искажение', data['искажение']),
              ('PSNR', f'{psnr:.2f} дБ' if psnr is not None else 'Изображения совпадают. Проверьте искажение.')]
    params += [(label, data['условия'].get(key) or 'Нет сведений') for key, label in CONDITIONS.items()]
    metrics = [('Число ответов N', n)]
    if stats:
        for label, key in [('Сумма баллов', 'сумма'), ('Среднее M', 'среднее'),
                           ('Медиана', 'медиана'), ('Минимум', 'мин'), ('Максимум', 'макс'),
                           ('Выборочное S', 'S'), ('Стандартная ошибка SEM', 'SEM'),
                           ('Полуширина 1,96 · SEM', 'полуширина_1.96')]:
            val = stats[key]
            metrics.append((label, 'Не определяется' if val is None else f'{val:.3f}'.rstrip('0').rstrip('.')))
        for label, key in [('95% ДИ (1,96)', 'ДИ95_1.96'), ('95% ДИ Стьюдента', 'ДИ95_Student_t')]:
            bounds = stats[key]
            metrics.append((label, f'[{bounds[0]:.3f}, {bounds[1]:.3f}]' if bounds else 'Не определяется'))

    def table(rows):
        return '| Показатель | Значение |\n| --- | --- |\n' + '\n'.join(
            f'| {name} | {escape(value)} |' for name, value in rows)

    status = (f'Предварительные данные. До учебного минимума не хватает ответов — {3-n}.'
              if n < 3 else 'Минимум по числу ответов набран. Состав группы подтверждает организатор.')
    if data.get('по_списку'):
        total = data['по_списку']
        stage = 'Цикл завершён' if n == total else 'Цикл не завершён, отчёт предварительный'
        status = f'{stage}. Получено ответов — {n} из {total}. ' + status
    if psnr is None:
        status = 'Изображения совпадают. Для выполнения задания нужна изменённая копия. ' + status
    result = 'Оценки пока не получены. Вывод о заметности искажения сделать нельзя.'
    if n:
        result = (f'Для пары «{escape(data["эталон"])}» ({escape(data["искажение"])}) '
                  f'средняя оценка составила {stats["среднее"]:.3f} из 5 при N = {n}. '
                  f'Диапазон ответов от {stats["мин"]:g} до {stats["макс"]:g}. ')
        result += (f'Выборочное стандартное отклонение равно {stats["S"]:.3f}. ' if n > 1
                   else 'По одному ответу нельзя оценить разброс и доверительный интервал. ')
        result += 'Результат относится только к этой паре и опрошенным участникам.'
    observation = (f'Встроенный показ — {n-data["перенесено"]}, из них поздних ответов — '
                   f'{data["голосов_вне_интервала"]}. Перенесено вручную — {data["перенесено"]} '
                   f'(время ответа не проверено). Пропущено некорректных или повторных записей — {data["исключено"]}.')
    def supplied(key):
        value = data['условия'].get(key, '')
        return bool(value) and not value.endswith(('(ориентировочно)', '(предложено)'))

    fields.update(parameters=table(params), summary=status+'\n\n'+table(metrics),
                  checklist=status+'\n\n'+ '\n'.join(
                      f'- [{"x" if supplied(k) else " "}] {label}'
                      for k,label in CONDITIONS.items() if k!='deviations'))
    for key, value in [('hypothesis', 'При заметном ухудшении ожидаются оценки ниже 5.'),
                       ('conclusions', result), ('observations', observation),
                       ('conditions', ''), ('answers', ''), ('sources', '')]:
        fields[key] = '\n\n'.join(filter(None, (value, notes.get(key,'').strip())))
    return params, metrics, status


def export_word(root, fields, report):
    from docx import Document
    from docx.shared import Cm, Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT

    params, metrics, status = report
    doc = Document()
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin, page.right_margin = Cm(2.5), Cm(2)
    regular = doc.styles['Normal']
    regular.font.name, regular.font.size = 'Times New Roman', Pt(12)
    regular.paragraph_format.space_after = Pt(5)

    def center(value, size=13):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(value).font.size = Pt(size)

    def grid(header, rows):
        t = doc.add_table(rows=1, cols=len(header))
        t.style = 'Light Shading Accent 1'
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for cell, value in zip(t.rows[0].cells, header):
            cell.text = value
        for row in rows:
            for cell, value in zip(t.add_row().cells, row):
                cell.text = str(value)
        doc.add_paragraph()

    def paragraph(key):
        if fields[key]:
            doc.add_paragraph(unescape(fields[key]))

    center('Московский технический университет связи и информатики')
    center('Кафедра «Интеллектуальные системы в управлении и автоматизации»')
    center('\n\n\nОтчёт по лабораторной работе № 3', 16)
    center('Субъективная оценка качества ТВ-изображений по рекомендации ITU-R BT.500-15', 16)
    center('Сжатие и хранение информации в автоматизированных системах')
    center(unescape(f"\n\n{fields['student_name']}\nГруппа {fields['student_group']}"))
    center('\n\nМосква, '+fields['year'])
    doc.add_page_break()
    doc.add_heading('1. Цель и метод', 1)
    paragraph('goal')
    paragraph('hypothesis')
    doc.add_paragraph('DSIS, вариант I. Эталон показывается 10 с, затем серый фон 3 с, '
                      'тест 10 с и шкала оценки 11 с. Каждый одногруппник оценивает пару один раз. '
                      'Требуется минимум три участника без автора.')
    grid(['Балл', 'Заметность искажения'], SCALE.items())
    doc.add_heading('2. Материалы и условия просмотра', 1)
    paragraph('conditions')
    grid(['Параметр', 'Значение'], params)
    doc.add_page_break()
    doc.add_heading('3. Стимулы и журнал наблюдений', 1)
    doc.add_picture(str(root/'04_сравнение.png'), width=Cm(16))
    center('Рисунок 1. Эталон, тест и усиленная абсолютная разность', 11)
    path = root/'таблица_реальных_оценок.csv'
    if path.exists():
        grid(['Код','Балл','Запись','Показ','Время ответа'],
             [(r['наблюдатель'], r['оценка_DSIS'], r['дата_время'].replace('T',' '),
               r['способ_голосования'], {'True':'Поздно','False':'Вовремя'}.get(r['вне_интервала_11с'],'Не проверено'))
              for r in io.read_csv(path)])
    paragraph('observations')
    doc.add_page_break()
    doc.add_heading('4. Обработка результатов', 1)
    doc.add_paragraph(status)
    doc.add_paragraph('M = Σxᵢ/N. При N > 1 выборочное S = √(Σ(xᵢ − M)²/(N − 1)), SEM = S/√N. '
                      'Приближённый 95% ДИ равен M ± 1,96 · SEM. Справочно приведён интервал '
                      'M ± t₀,₉₇₅ · SEM с N − 1 степенями свободы.')
    grid(['Показатель', 'Результат'], metrics)
    doc.add_picture(str(root/'гистограмма_оценок.png'), width=Cm(12))
    center('Рисунок 2. Распределение оценок DSIS', 11)
    doc.add_heading('5. Выводы', 1)
    paragraph('conclusions')
    doc.add_heading('6. Источники', 1)
    doc.add_paragraph('ITU-R BT.500-15. Methodologies for the subjective assessment of the quality of television images.\n'
                      'ITU-R BT.2245-10. HDTV and UHDTV test materials.')
    paragraph('sources')
    temporary = root/'ОТЧЕТ.docx.tmp'
    try:
        doc.save(temporary)
        temporary.replace(root/'ОТЧЕТ.docx')
    except PermissionError as exc:
        raise PermissionError('Закройте ОТЧЕТ.docx и повторите подготовку отчёта. Повторно вводить записанные баллы не нужно.') from exc
    finally:
        temporary.unlink(missing_ok=True)
