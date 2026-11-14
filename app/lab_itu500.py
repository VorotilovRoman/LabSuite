"""ITU-R BT.500: подготовка стимулов, журнал реальных DSIS оценок и статистика.

Субъективные баллы получают только от реальных наблюдателей во время показа.
"""
from __future__ import annotations
import math
import hashlib
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image,ImageFilter
from scipy.stats import t as student_t
from . import external_ops as io
from . import math_utils as m

SCALE={5:'Искажение незаметно',4:'Заметно, но не раздражает',
       3:'Немного раздражает',2:'Раздражает',1:'Очень сильно раздражает'}


def root_dir(config):
    return io.ensure(Path(config.get('output') or io.result_dir('ITU500')))


def stimuli(config):
    path=config.get('reference')
    if not path:raise ValueError('Укажите исходное тестовое изображение')
    src=io.read_image(path)
    if config.get('tested'):
        test=io.read_image(config['tested'])
        if test.shape!=src.shape:raise ValueError('Размеры эталона и тестового изображения должны совпадать')
        mode='Готовый тестовый файл пользователя'
    else:
        method=config.get('distortion','Gaussian blur')
        with Image.fromarray(src) as base:
            if method=='Gaussian blur':
                radius=float(config.get('radius',1.5))
                if radius<0:raise ValueError('Радиус размытия не может быть отрицательным')
                test=np.asarray(base.filter(ImageFilter.GaussianBlur(radius=radius)).convert('RGB'))
                mode=f'Гауссово размытие Pillow, radius={radius:g} px'
            elif method=='JPEG':
                import io as _io
                q=int(config.get('quality',50))
                if not 1<=q<=100:raise ValueError('JPEG quality должна быть 1–100')
                data=_io.BytesIO();base.save(data,format='JPEG',quality=q)
                data.seek(0)
                with Image.open(data) as reloaded:test=np.asarray(reloaded.convert('RGB'))
                mode=f'JPEG Pillow, quality={q}'
            else:raise ValueError('Неизвестное искажение')
    return src,test,mode


psnr=m.psnr


def experiment_id(config):
    reference,test,mode=stimuli(config)
    digest=hashlib.sha256()
    digest.update(str(reference.shape).encode())
    digest.update(reference.tobytes())
    digest.update(test.tobytes())
    return digest.hexdigest()[:20]


def record_vote(config,observer_id,score,source="встроенный показ DSIS",late=False):
    code=observer_id.strip()
    if not code or len(code)>80:raise ValueError('Введите короткий код наблюдателя')
    if int(score) not in SCALE:raise ValueError('Оценка DSIS должна быть от 1 до 5')
    folder=root_dir(config);path=folder/'оценки_наблюдателей.csv'
    rows=io.read_csv(path) if path.exists() else []
    test_id=experiment_id(config)
    if any(r.get('наблюдатель')==code and r.get('эксперимент')==test_id for r in rows):
        raise ValueError('Наблюдатель с таким кодом уже оценил эту пару изображений')
    rows.append({'эксперимент':test_id,'наблюдатель':code,'оценка_DSIS':int(score),'описание':SCALE[int(score)],
                 'дата_время':datetime.now().isoformat(timespec='seconds'),
                 'тест':Path(str(config.get('tested') or config.get('reference'))).name,
                 'способ_голосования':source,'вне_интервала_11с':bool(late)})
    io.write_csv(path,rows)
    return path


def summarize(scores):
    vals=np.array(scores,dtype=float)
    if not len(vals):return None
    n=len(vals);avg=float(np.mean(vals));sd=float(np.std(vals,ddof=1)) if n>1 else float('nan')
    stderr=sd/math.sqrt(n) if n>1 else float('nan')
    # ITU BT.500: descriptive 1.96 S/sqrt(n), small-n Student-t also shown for honesty.
    ci_itu=1.96*stderr if n>1 else float('nan')
    ci_t=float(student_t.ppf(.975,n-1)*stderr) if n>1 else float('nan')
    return {'N':n,'среднее':avg,'S':sd,'SEM':stderr,'полуширина_1.96':ci_itu,
            'ДИ95_1.96':[avg-ci_itu,avg+ci_itu] if n>1 else [],
            'ДИ95_Student_t':[avg-ci_t,avg+ci_t] if n>1 else [],
            'медиана':float(np.median(vals)),'мин':float(np.min(vals)),'макс':float(np.max(vals))}



def statistics_only(config,progress=lambda s:None,cancel=lambda:False):
    """Отдельный пересчёт фактически записанных оценок без повторной обработки изображений."""
    if cancel():raise InterruptedError('Остановлено')
    folder=root_dir(config)
    path=folder/'оценки_наблюдателей.csv'
    selected=experiment_id(config)
    rows=[r for r in (io.read_csv(path) if path.exists() else [])
          if r.get('эксперимент')==selected]
    scores=[]
    for r in rows:
        try:grade=int(float(r.get('оценка_DSIS','')))
        except (TypeError,ValueError):continue
        if grade in SCALE:scores.append(grade)
    stats=summarize(scores)
    late=sum(str(r.get('вне_интервала_11с','')).lower() in ('true','1','yes') for r in rows)
    output=io.ensure(folder/'расчёты_по_выбору')
    io.write_csv(output/'статистика_наблюдателей.csv',
                 [{'эксперимент':selected,'всего_оценок':len(scores),'непо_регламенту':late,
                   'средняя_оценка':stats['среднее'] if stats else None,
                   'медиана':stats['медиана'] if stats else None,
                   'стандартное_отклонение':stats['S'] if stats else None,
                   'полуширина_95':stats['полуширина_1.96'] if stats else None}])
    io.write_json(output/'статистика_наблюдателей.json',
                  {'эксперимент':selected,'вне_регламента':late,'статистика':stats})
    progress(f'Статистика пересчитана по {len(scores)} фактическим голосам (ID {selected})')
    return {'folder':str(output),'metrics':
            {'фактических_оценок':len(scores),'поздних_или_ручных':late,
             'средняя_DSIS':stats['среднее'] if stats else None,
             'стандартное_отклонение':stats['S'] if stats else None}}


def run_all(config,progress=lambda s:None,cancel=lambda:False):
    output=root_dir(config)/'полный отчет'/experiment_id(config);io.ensure(output)
    if cancel():raise InterruptedError('Остановлено')
    ref,test,mode=stimuli(config)
    io.write_image(output/'01_эталон.png',ref)
    io.write_image(output/'02_тест.png',test)
    from .presentation import export_dsis
    export_dsis(output/'01_эталон.png',output/'02_тест.png',output/'DSIS_I.pptx')
    diff=np.abs(ref.astype(np.int16)-test.astype(np.int16)).astype(np.uint8)
    amplified=np.minimum(255,diff.astype(np.float64)*4).astype(np.uint8)
    io.write_image(output/'03_разность_увеличена_x4.png',amplified)
    from .external_ops import image_panel
    comp=image_panel(output/'04_сравнение.png',[
        ('Эталон',ref),('Тест',test),('Разность ×4',amplified)],cols=3,title='ITU-R BT.500 / DSIS: подготовленные стимулы')
    progress('Подготовлены эталон, тест и визуализация разности')
    all_rows=io.read_csv(root_dir(config)/'оценки_наблюдателей.csv') if (root_dir(config)/'оценки_наблюдателей.csv').exists() else []
    test_id=experiment_id(config)
    rows=[r for r in all_rows if r.get('эксперимент')==test_id]
    for r in rows:
        try:r['оценка_DSIS']=int(float(r['оценка_DSIS']))
        except (ValueError,TypeError):r['оценка_DSIS']=''
    valid=[int(r['оценка_DSIS']) for r in rows if r.get('оценка_DSIS') in SCALE]
    late_votes=sum(str(r.get('вне_интервала_11с','')).lower() in ('true','1','yes') for r in rows)
    stats=summarize(valid)
    io.write_csv(output/'таблица_реальных_оценок.csv',rows,
        headers=['эксперимент','наблюдатель','оценка_DSIS','описание','дата_время','тест',
                 'способ_голосования','вне_интервала_11с'])
    io.write_csv(output/'распределение_оценок.csv',[
        {'балл':k,'интерпретация':SCALE[k],'количество':valid.count(k)} for k in (1,2,3,4,5)])
    from .external_ops import plt
    fig,ax=plt.subplots(figsize=(8,5))
    ax.bar([1,2,3,4,5],[valid.count(k) for k in (1,2,3,4,5)])
    ax.set(xlabel='Оценка DSIS',ylabel='Количество наблюдателей',title='Распределение реальных оценок')
    ax.set_xticks([1,2,3,4,5]);ax.grid(axis='y',alpha=.2)
    if not valid:ax.text(.5,.8,'Оценки ещё не собраны',transform=ax.transAxes,ha='center')
    fig.tight_layout();fig.savefig(output/'гистограмма_оценок.png',dpi=180);plt.close(fig)
    io.write_json(output/'условия_и_статистика.json',{
        'метод':'ITU-R BT.500-15 DSIS, вариант I',
        'расписание_сек':{'эталон':10,'серый_интервал':3,'тест':10,'голосование':11},
        'число_наблюдателей':len(valid),'голосов_вне_интервала':late_votes,'статистика':stats,'искажение':mode,'эксперимент':test_id,
        'разрешение':list(ref.shape[:2][::-1]),'PSNR_только_объективный':psnr(ref,test),
        'ограничения':['Минимум три посторонних наблюдателя по учебному заданию',
                       'Тест с малым N — неформальный, CI по 1.96 является приближением',
                       'PSNR не является субъективной оценкой',
                       'Следует фиксировать условия дисплея и просмотра']})
    protocol=['ЛАБОРАТОРНАЯ: СУБЪЕКТИВНАЯ ОЦЕНКА ПО ITU-R BT.500-15',
              'Метод: DSIS, вариант I (10 с / 3 с / 10 с / 11 с).',
              f'Тестовый материал: {config.get("reference")}',f'ID пары: {test_id}',f'Искажение: {mode}',
              f'Объективный PSNR (дополнительный показатель): {psnr(ref,test):.4f} дБ',
              f'Получено фактических оценок: {len(valid)}.',
              f'Поздних или вручную перенесённых голосов: {late_votes}.',
              'Нужно не менее 3 оценок ОДНОГРУППНИКОВ, не включая автора; сами баллы не вычисляются автоматически.',
              'Проверить показ F5 / встроенную демонстрацию на одинаковом дисплее и записать условия просмотра.']
    if stats:
        protocol.extend([f'Средний балл: {stats["среднее"]:.3f}',f'Стандартное отклонение S: {stats["S"]:.3f}' if len(valid)>1 else 'S не определяется при N=1',
                         '95% CI (1.96·SEM): '+str(stats['ДИ95_1.96']),
                         '95% CI (Student t, справочно при малом N): '+str(stats['ДИ95_Student_t'])])
    else:protocol.append('Эксперимент ещё не проведён; оценки и итоговый вывод не заполнены.')
    io.write_text(output/'ПРОТОКОЛ_ОТЧЕТА.txt','\n'.join(protocol))
    return {'folder':str(output),'metrics':{'наблюдателей':len(valid),'среднее_DSIS':stats['среднее'] if stats else None,
             'PSNR_объективный':psnr(ref,test)},
             'images':{'Эталон':ref,'Тест':test,'Разность ×4':amplified,'Гистограмма':io.read_image(output/'гистограмма_оценок.png')},
             'preview':str(comp)}


def single(config,progress=lambda s:None,cancel=lambda:False):
    # Single is useful for preview; no ratings simulated.
    ref,test,mode=stimuli(config)
    output=io.ensure(root_dir(config)/'одиночные')
    io.write_image(output/'эталон.png',ref)
    io.write_image(output/'тест.png',test)
    diff=np.minimum(255,np.abs(ref.astype(np.int16)-test.astype(np.int16))*4).astype(np.uint8)
    io.write_image(output/'разность_x4.png',diff)
    comp=io.image_panel(output/'сравнение.png', [('Эталон',ref),('Тест',test),('Разность ×4',diff)],cols=3)
    progress(f'Подготовлен тест: {mode}')
    return {'folder':str(output),'metrics':{'PSNR_объективный':psnr(ref,test),'искажение':mode},
            'images':{'Эталон':ref,'Тест':test,'Разность ×4':diff},'preview':str(comp)}
