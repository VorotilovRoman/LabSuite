"""ЛР №64 по методичке Власюка/Поташникова: пп. 1—13, включая 10 замеров."""
from __future__ import annotations
from pathlib import Path
import numpy as np
from . import math_utils as m
from . import external_ops as io

TRANSFORMS={'ДКП':(4,8,16,32),'Фурье':(4,8,16,32),'Целочисленное':(4,),'Адамар':(4,)}
SCALES=[.1,.5,1.,5.,20.]


def _gray(image):return m.luminance(image)


def _run(gray,kind='ДКП',n=4,quant=None,scale=1.,mask=None,no_dc=False,lossless=False):
    rec,coeff,t=m.spectral_process(gray,kind,n,quant,scale,mask,no_dc,bypass_quant=lossless)
    rec=m.as_u8(rec)
    return {'restored':rec,'psnr':m.psnr(gray,rec),'mse':m.mse(gray,rec),
            'time_s':t,'coeff':coeff,'zeros':100*float(np.mean(np.abs(coeff)<1e-12)),
            'num_active':int(np.count_nonzero(mask)) if mask is not None else n*n}


def _save_preview(gray,r,dest,name,note=''):
    folder=io.ensure(dest)
    io.write_image(folder/(name+'_восстановлено.png'),r['restored'])
    diff=m.as_u8(np.abs(gray.astype(float)-r['restored'])*4)
    img=io.image_panel(folder/(name+'_сравнение.png'),
       [('Исходное (яркость Y)',gray),('После обработки',r['restored']),
        ('Разность ×4',diff),('Спектральные коэффициенты',m.coefficient_visualization(r['coeff'],*gray.shape))],
       cols=2,title=note[:100])
    return img


def single(config,progress=lambda x:None,cancel=lambda:False):
    image=io.read_image(config['image'])
    gray=_gray(image)
    kind=config.get('transform','ДКП');n=int(config.get('block',4));
    if n not in TRANSFORMS.get(kind,()):raise ValueError(f'Для {kind} доступны блоки {TRANSFORMS.get(kind)}')
    custom=config.get('quant')
    quant=np.asarray(custom,float) if custom is not None else m.resized_quant(m.QY_STANDARD,n)
    mask=config.get('mask')
    result=_run(gray,kind,n,quant,float(config.get('scale',1.)),mask,config.get('remove_dc',False),
                config.get('lossless',False))
    root=io.ensure(Path(config.get('output') or io.result_dir(64))/'одиночные')
    label=f'{kind}_N{n}_Q{config.get("scale",1)}'
    preview=_save_preview(gray,result,root,label,label)
    io.write_csv(root/(label+'_данные.csv'),[{'преобразование':kind,'блок':n,
          'PSNR_дБ':result['psnr'],'время_прямого_преобразования_с':result['time_s'],
          'доля_нулей_%':result['zeros']}])
    progress(f'ЛР64: {kind} {n}×{n}, PSNR={result["psnr"]:.2f} дБ')
    return {'preview':str(preview),'folder':str(root),
            'images':{'Исходное':gray,'Восстановленное':result['restored'],'Разность':m.as_u8(abs(gray-result['restored'])*4),'Коэффициенты':m.coefficient_visualization(result['coeff'],*gray.shape)},
            'metrics':{'PSNR_дБ':result['psnr'],'время_с':result['time_s'],'нулей_%':result['zeros']}}


def homework(config,root=None):
    """Две нормировки: ортонормированная Python и 1/2·H·X·Hᵀ из методички."""
    a=config.get('a');b=config.get('b')
    if a is None or b is None:return None
    x,y_orth=m.hadamard_homework(a,b)
    y_method=2*y_orth
    h=m.transform_matrix('Адамар',4)*2
    reconstructed=h.T@y_method@h/8
    if not np.allclose(x,reconstructed,atol=1e-9):
        raise ArithmeticError('Не сошлось контрольное обратное преобразование Адамара')
    root=io.ensure(root or io.result_dir(64)/'домашнее задание')
    for stem,arr in [('исходный_блок',x),('ортонормированный_спектр',y_orth),
                     ('спектр_по_методичке',y_method)]:
        io.write_csv(root/f'64_{stem}.csv',[
            {'i':i,**{f'j={j}':float(arr[i,j]) for j in range(4)}} for i in range(4)])
    text=(f'Студенческий билет: a={a}, b={b}.\n'
          'X[i,j] = 100 + 10a − 3b + i(a−5) − 2j(b−3) + j² − 2i(i−2).\n'
          'Ортонормированная форма: Y_orth = (1/4) H X Hᵀ.\n'
          'Форма методички: Y_method = (1/2) H X Hᵀ = 2 Y_orth.\n'
          'Обратная проверка по методичке: X = (1/8) Hᵀ Y_method H.\n'
          f'X:\n{x}\nY_orth:\n{np.array2string(y_orth,precision=6)}\n'
          f'Y_method:\n{np.array2string(y_method,precision=6)}\n'
          f'Максимальная ошибка обратного преобразования: {np.max(abs(reconstructed-x)):.3g}\n')
    io.write_text(root/'64_решение_домашнего.txt',text)
    return {'X':x.tolist(),'F':y_method.tolist(),'F_orth':y_orth.tolist(),'text':text}


def run_all(config,progress=lambda x:None,cancel=lambda:False):
    root=io.ensure(Path(config.get('output') or io.result_dir(64))/'полный отчет')
    report=io.Reporter(64,root,'Лабораторная №64 — исследование спектральных преобразований')
    path1=config.get('image');path2=config.get('image2')
    if not path1:raise ValueError('Выберите основное изображение (Image1.bmp)')
    if not path2:raise ValueError('Для пункта 9 выберите второе изображение. Без него полный отчёт будет неполным.')
    gray_images=[_gray(io.read_image(path1)),_gray(io.read_image(path2))]
    report.say(f'Первое изображение: {path1}, {gray_images[0].shape[1]}×{gray_images[0].shape[0]}')
    report.say(f'Второе изображение: {path2}, {gray_images[1].shape[1]}×{gray_images[1].shape[0]}')
    report.say('Обработка осуществляется по яркостному каналу Y; PSNR также рассчитан по Y.')
    report.say('Для п. 13 используется/создается отдельный BMP 352×288, RGB 24 бита (по указанию преподавателя).')
    report.say('Ручные оценки 1–5 остаются незаполненными до осмотра восстановленных изображений.')
    if 'a' in config and 'b' in config:
        item=homework(config,root/'домашнее задание')
        report.section('Домашнее задание: преобразование Адамара 4×4')
        report.say(item['text'])
    else:
        report.say('Домашнее задание: введите две последние цифры студенческого билета (a,b), чтобы вычислить матрицу 4×4.')
    report.section('Пункты 2–9: последовательное исключение высокочастотных коэффициентов 4×4')
    sweep_rows=[];pictures=[]
    for image_idx,gray in enumerate(gray_images,1):
        for tr in TRANSFORMS:
            for cutoff in range(6,-1,-1):
                if cancel():raise InterruptedError('Пользователь отменил работу')
                mask=m.frequency_mask(4,max_sum=cutoff)
                r=_run(gray,tr,4,mask=mask,lossless=True)
                sweep_rows.append({'изображение':image_idx,'преобразование':tr,'максимальная_сумма_индексов':cutoff,
                                   'число_коэффициентов':int(mask.sum()),'PSNR_дБ':r['psnr'],
                                   'оценка_качества':'','время_с':r['time_s']})
                if cutoff in (6,3,0):
                    _save_preview(gray,r,root/'01_исключение_частот',
                                  f'img{image_idx}_{tr}_{cutoff}',
                                  f'Изображение {image_idx} / {tr} / u+v≤{cutoff}')
                progress(f'ЛР64: исключение • изображение {image_idx}, {tr}, u+v ≤ {cutoff}')
    report.table('исключение_коэффициентов',sweep_rows,title='PSNR от количества оставленных коэффициентов')
    # Separate charts for each input to avoid duplicate x values on each series.
    for idx in (1,2):
        series={}
        for tr in TRANSFORMS:
            rr=[r for r in sweep_rows if r['изображение']==idx and r['преобразование']==tr]
            series[tr]=([r['число_коэффициентов'] for r in rr],[r['PSNR_дБ'] for r in rr])
        io.plot_series(root/'графики'/f'64_PSNR_число_коэффициентов_изобр{idx}.png',series,
            f'Изображение {idx}: PSNR от числа коэффициентов','Число оставленных коэффициентов','PSNR, дБ',integer_x=True)
    io.plot_series(root/'графики'/'64_субъективная_оценка_число_коэффициентов.png',{},
                   'Субъективная оценка после ручного ввода','Число коэффициентов','Баллы 1–5')
    report.section('Пункт 10: коэффициент квантования, все трансформации и допустимые размеры')
    custom_base=config.get('base_quant')
    base_quant=np.asarray(custom_base,dtype=float) if custom_base is not None else m.QY_STANDARD
    report.say('Матрица квантования: пользовательская' if custom_base is not None else 'Матрица квантования: стандартная JPEG-Y (интерполируется к размеру N).')
    scales=list(config.get('scales',SCALES))
    rows=[]
    gray=gray_images[0]
    for tr,sizes in TRANSFORMS.items():
        for n in sizes:
            for scale in scales:
                if cancel():raise InterruptedError('Пользователь отменил работу')
                res=_run(gray,tr,n,m.resized_quant(base_quant,n),float(scale))
                rows.append({'преобразование':tr,'размер_блока':n,'множитель':scale,
                             'PSNR_дБ':res['psnr'],'доля_нулевых_%':res['zeros'],
                             'оценка_качества':'','время_с':res['time_s']})
                if scale in (min(scales),max(scales)):
                    _save_preview(gray,res,root/'02_квантование',f'{tr}_N{n}_Q{scale}',
                                  f'{tr} • блок {n}×{n} • Q×{scale}')
            progress(f'ЛР64: множители квантования • {tr} {n}×{n}')
    report.table('квантование',rows,title='PSNR от масштаба квантования для всех режимов')
    quant_rows=rows.copy()
    for n in (4,8,16,32):
        values={}
        for tr in TRANSFORMS:
            r=[x for x in rows if x['преобразование']==tr and x['размер_блока']==n]
            if r:values[tr]=([x['множитель'] for x in r],[x['PSNR_дБ'] for x in r])
        io.plot_series(root/'графики'/f'64_PSNR_масштаб_N{n}.png',values,
                       f'Квантование: блок {n}×{n}','Множитель матрицы','PSNR, дБ',xlog=True)
    io.plot_series(root/'графики'/'64_субъективная_оценка_квантование.png',{},
                   'Оценки появятся после заполнения CSV','Множитель квантования','Баллы 1–5')
    report.section('Пункт 11: исключение DC-компоненты F(0,0) в ДКП и ДПФ')
    rows=[];comparison=[]
    for tr in ('ДКП','Фурье'):
        for n in (4,8,16,32):
            for remove in (False,True):
                if cancel():raise InterruptedError('Пользователь отменил работу')
                r=_run(gray,tr,n,no_dc=remove,lossless=True)
                rows.append({'преобразование':tr,'блок':n,'DC':('отключён' if remove else 'включён'),
                             'PSNR_дБ':r['psnr'],'оценка_качества':''})
                if n in (4,16):comparison.append((f'{tr} N{n} DC={"нет" if remove else "да"}',r['restored']))
            progress(f'ЛР64: исключение DC • {tr} {n}')
    report.table('DC_компонента',rows,title='Роль постоянной составляющей')
    dc_rows=rows.copy()
    io.image_panel(root/'03_DC'/'DC_сравнение.png',comparison,4,'Влияние исключения F(0,0)')
    report.section('Пункт 12: исключение F(x,y), y ≠ 0; 4-й, 5-й, 6-й квадраты второго столбца')
    rows=[];parts=[]
    for tr in TRANSFORMS:
        mask=m.frequency_mask(4,vertical_only=True)
        r=_run(gray,tr,4,mask=mask,lossless=True)
        _save_preview(gray,r,root/'04_вертикальные_коэффициенты',f'{tr}_без_y',f'{tr}: F(x,y)=0 при y≠0')
        rows.append({'преобразование':tr,'число_коэффициентов':int(mask.sum()),'PSNR_дБ':r['psnr']})
        for block_row in (3,4,5):
            i,j=block_row*4,4
            tile=r['restored'][i:i+4,j:j+4]
            if tile.shape==(4,4):
                parts.append((f'{tr}: квадрат {block_row+1}, колонка 2',
                              np.repeat(np.repeat(tile,25,axis=0),25,axis=1)))
        progress(f'ЛР64: вертикальные составляющие • {tr}')
    report.table('вертикальные_составляющие',rows,title='Обнуление вертикальных коэффициентов')
    vertical_rows=rows.copy()
    io.image_panel(root/'04_вертикальные_коэффициенты'/'квадраты_2_столбец.png',parts,3,
                   'Фрагменты 4, 5, 6 по второму столбцу (каждый 4×4)')
    report.section('Пункт 13: 10 повторных замеров времени ПРЯМОГО преобразования каждого режима')
    # Изображение для опыта с таймингами 352×288, 24-bit BMP.
    if config.get('image_352'):
        timing_input=io.read_image(config['image_352'])
        if timing_input.shape[:2]!=(288,352):
            report.say('Размер файла для хронометража не 352×288. Он будет приведён к требуемому.')
    else:
        timing_input=io.read_image(path1)
        report.say('Отдельный BMP 352×288 не задан: подготовлена копия из первого изображения методом bicubic.')
    timing_gray=_gray(io.create_352_288(timing_input,root/'05_хронометраж'/'Image_352x288_RGB24.bmp'))
    report.say('Файл хронометража: 05_хронометраж/Image_352x288_RGB24.bmp')
    trials=max(1,int(config.get('timing_repeats',10)))
    timing=[];stats=[]
    for tr,sizes in TRANSFORMS.items():
        for n in sizes:
            values=[]
            for k in range(trials):
                if cancel():raise InterruptedError('Пользователь отменил работу')
                r=_run(timing_gray,tr,n,lossless=True)
                values.append(r['time_s'])
                timing.append({'преобразование':tr,'блок':n,'повтор':k+1,'время_мс':r['time_s']*1000})
            stats.append({'преобразование':tr,'блок':n,'число_замеров':trials,'среднее_мс':np.mean(values)*1000,
                          'СКО_мс':np.std(values,ddof=1)*1000 if trials>1 else 0.,
                          'минимум_мс':min(values)*1000,'максимум_мс':max(values)*1000})
            progress(f'ЛР64: хронометраж • {tr}, {n}×{n}, {trials} измерений')
    report.table('измерения_времени',timing,title='Исходные значения 10 измерений')
    report.table('среднее_время',stats,title='Среднее время прямого спектрального преобразования')
    data={}
    for tr in TRANSFORMS:
        rr=[r for r in stats if r['преобразование']==tr]
        data[tr]=([r['блок'] for r in rr],[r['среднее_мс'] for r in rr])
    io.plot_series(root/'графики'/'64_время_по_блокам.png',data,
                   'Время прямого спектрального преобразования (среднее из испытаний)',
                   'Размер блока N (N×N)','Среднее время, мс')
    report.section('Количественный анализ результатов по пунктам методички')
    for tr in TRANSFORMS:
        seq=[r for r in sweep_rows if r['изображение']==1 and r['преобразование']==tr]
        large=next(r for r in seq if r['число_коэффициентов']==16)
        small=next(r for r in seq if r['число_коэффициентов']==1)
        report.say(f"{tr}: при 16 коэффициентах PSNR={large['PSNR_дБ']:.2f} дБ; при одном DC={small['PSNR_дБ']:.2f} дБ.")
    for tr in ('ДКП','Фурье'):
        example=[r for r in dc_rows if r['преобразование']==tr and r['блок']==8]
        report.say(f"{tr}, блок 8×8: DC включён {example[0]['PSNR_дБ']:.2f} дБ; DC исключён {example[1]['PSNR_дБ']:.2f} дБ.")
    for tr in TRANSFORMS:
        vv=[r for r in stats if r['преобразование']==tr]
        report.say(f"{tr}: средние времена, мс — " + ', '.join(f"N={v['блок']}: {v['среднее_мс']:.4f}" for v in vv))
    report.say('Время измерено через perf_counter только внутри функции прямого спектрального преобразования; '
               'визуализация, чтение с диска, квантование и декодирование не включены.')
    report.say('Используются scipy DCT/FFT и матричные CPU-преобразования, а не нативная реализация Picture.exe. '
               'Время зависит от компьютера, версии NumPy/SciPy и нагрузки ОС.')
    report.say('Для графика субъективной оценки следует ввести баллы в CSV через интерфейс и обновить график.')
    report.finish({'image1':path1,'image2':path2,'scales':scales,'timing_repeats':trials,
                   'algorithms':{k:list(v) for k,v in TRANSFORMS.items()},'timing_image':config.get('image_352','сформировано из image1')})
    progress(f'ЛР64: полный отчет сохранён: {root}')
    return {'folder':str(root),'preview':str(root/'04_вертикальные_коэффициенты'/'квадраты_2_столбец.png'),
            'images':{'Изображение 1 (яркость)':gray_images[0],
                      'Изображение 2 (яркость)':gray_images[1],
                      'Фрагменты спектра':io.read_image(root/'04_вертикальные_коэффициенты'/'квадраты_2_столбец.png'),
                      'График PSNR':io.read_image(root/'графики'/'64_PSNR_число_коэффициентов_изобр1.png')},
            'metrics':{'количество_строк_экспериментов':len(sweep_rows)+len(rows)+len(timing)}}
