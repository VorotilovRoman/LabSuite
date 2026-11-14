"""ЛР65: шумы, пространственные фильтры, домашнее задание, таблицы и графики."""
from __future__ import annotations
from pathlib import Path
import numpy as np
from . import math_utils as m
from . import external_ops as io

HOME_VARIANTS={
 1:[[38,30,19,20],[42,46,40,24],[30,35,94,28],[26,37,40,39]],
 2:[[72,67,59,64],[71,65,57,60],[75,14,68,68],[74,64,70,70]],
 3:[[56,53,56,58],[60,21,65,68],[59,61,89,59],[57,56,59,61]],
 4:[[21,18,17,19],[22,21,16,20],[24,23,78,17],[15,16,18,21]],
 5:[[89,91,93,94],[91,9,88,89],[97,99,94,87],[98,79,94,76]],
 6:[[31,30,35,39],[32,31,98,45],[36,39,3,51],[45,38,41,35]]}
HOME_SIGMAS={1:.3,2:.7,3:.8,4:1.2,5:1.7,6:2.0}
GAUSSIAN_LEVELS=[3e-4,6e-4,9e-4,12e-4,15e-4,18e-4]
IMPULSE_LEVELS=[.02,.04,.06,.08,.10,.12]
GAUSS_CONFIGS=[(n,s) for n in (3,5) for s in (.5,1.,1.5)]
THRESHOLDS=[3,7,11,15,19,23]
MEDIAN_SIZES=[3,5,7]


def apply_filter(image,kind='Гауссов',size=3,sigma=1.,threshold=11.,
                 sigma_noise=6.,custom=None):
    if kind=='Гауссов':return m.gaussian_blur(image,int(size),float(sigma))
    if kind=='Усредняющий':return m.mean_blur(image,int(size))
    if kind=='Медианный':return m.median_blur(image,int(size))
    if kind=='Пороговый':return m.threshold_filter(image,float(threshold))
    if kind=='Адаптивный':return m.adaptive_filter(image,float(sigma_noise),int(size))
    if kind=='Своя маска':
        if custom is None:raise ValueError('Не задана собственная матрица фильтра')
        q=np.asarray(custom,float)
        if q.ndim!=2 or q.shape[0]%2!=1 or q.shape[1]%2!=1:raise ValueError('Ожидается нечетная матрица 3×3/5×5/...')
        return np.clip(m.filter_channels(image,q),0,255)
    raise ValueError(f'Неизвестный фильтр: {kind}')


def homework(config,folder):
    folder=io.ensure(folder)
    variant=int(config.get('home_variant',1))
    if variant not in HOME_VARIANTS:raise ValueError('Вариант 1–6')
    matrix=np.asarray(config.get('home_matrix',HOME_VARIANTS[variant]),dtype=int)
    sigma=float(config.get('home_sigma',HOME_SIGMAS[variant]))
    med,details=m.median_central(matrix)
    ker=m.gaussian_kernel(3,sigma)
    rows=[]
    txt=['Домашнее задание ЛР65',f'Вариант: {variant}',f'Исходная матрица:\n{matrix}',
         f'Результат медианного фильтра для центральных четырех пикселей:\n{med.astype(int)}']
    for d in details:
        txt.append(f'({d["row"]},{d["column"]}): окно {d["window"]}, '
                   f'отсортировано: {d["sorted"]}, медиана={d["median"]}')
        rows.append({'строка':d['row'],'столбец':d['column'],'медиана':d['median'],
                     'отсортированные_значения':','.join(map(str,d['sorted']))})
    txt.extend([f'Гауссово ядро 3×3; σ={sigma}:\n{np.array2string(ker,precision=8)}',
                f'Сумма элементов ядра: {ker.sum():.12f}'])
    io.write_text(folder/'65_домашнее_решение.txt','\n'.join(txt)+'\n')
    io.write_csv(folder/'65_медианные_расчеты.csv',rows)
    io.write_csv(folder/'65_гауссово_ядро.csv',[
        {'i':i,**{f'j={j}':float(ker[i,j]) for j in range(3)}} for i in range(3)])
    return {'median':med.tolist(),'kernel':ker.tolist(),'text':'\n'.join(txt)}


def single(config,progress=lambda x:None,cancel=lambda:False):
    clean=io.read_image(config['image']).astype(float)
    root=io.ensure(Path(config.get('output') or io.result_dir(65))/'одиночные')
    typ=config.get('noise_type','gaussian');val=float(config.get('noise_value',.0018))
    interp=config.get('noise_interpretation','variance_fraction')
    noisy=m.as_u8(m.add_noise(clean,typ,val,int(config.get('seed',42)),interp))
    filt=config.get('filter','Гауссов');size=int(config.get('size',3));sigma=float(config.get('sigma',1.0))
    sigma_pix=float(np.sqrt(np.mean((noisy.astype(float)-clean)**2))) if typ!='none' else 0.
    restored=apply_filter(noisy,filt,size,sigma,float(config.get('threshold',11)),sigma_pix,
                          config.get('kernel'))
    restored=m.as_u8(restored)
    diff=m.as_u8(abs(clean-restored)*4)
    name=f'{typ}_{filt}_{size}_{val:g}'
    preview=io.image_panel(root/(name+'_сравнение.png'),[
        ('Исходное',clean),('После добавления шума',noisy),('После фильтрации',restored),
        ('Разность с исходным ×4',diff)],cols=2,
        title=f'{filt}: PSNR {m.psnr(clean,restored):.2f} дБ')
    io.write_image(root/(name+'_зашумленное.bmp'),noisy)
    io.write_image(root/(name+'_фильтрованное.bmp'),restored)
    data={'шум':typ,'параметр_шума':val,'модель_шума':interp,'фильтр':filt,'окно':size,'σ_ядра':sigma,
          'PSNR_до_дБ':m.psnr(clean,noisy),'PSNR_после_дБ':m.psnr(clean,restored),
          'прирост_PSNR_дБ':m.psnr(clean,restored)-m.psnr(clean,noisy)}
    io.write_csv(root/(name+'.csv'),[data])
    io.write_text(root/(name+'_описание.txt'),'\n'.join(f'{k}: {io.safe_float(v)}' for k,v in data.items()))
    progress(f'ЛР65: {filt}, PSNR={data["PSNR_после_дБ"]:.2f} дБ')
    return {'preview':str(preview),'folder':str(root),'metrics':data,
            'images':{'Исходное':clean,'Зашумлённое':noisy,'Фильтрованное':restored,'Разность':diff}}


def run_all(config,progress=lambda x:None,cancel=lambda:False):
    root=io.ensure(Path(config.get('output') or io.result_dir(65))/'полный отчет')
    report=io.Reporter(65,root,'Лабораторная №65 — пространственная цифровая фильтрация')
    if not config.get('image'):raise ValueError('Выберите Image2.bmp (желательно бикубическую версию из ЛР61)')
    clean=io.read_image(config['image']).astype(float)
    seed=int(config.get('seed',42));interp=config.get('noise_interpretation','variance_fraction')
    report.say(f'Исходное изображение: {config["image"]}; {clean.shape[1]}×{clean.shape[0]} RGB')
    report.say(f'Фиксированный seed = {seed} для воспроизводимости.')
    report.say('PSNR рассчитывается относительно пикселей сохранённого 8-битового изображения (округление и clipping учтены).')
    report.say(f'Интерпретация значений гауссова шума: {interp}. '
               'variance_fraction означает σ_пикс = 255√v; std_fraction означает σ_пикс = 255v.')
    report.section('Домашнее задание: медиана 3×3 и гауссово ядро 3×3')
    hd=homework(config,root/'домашнее задание');report.say(hd['text'])
    report.section('Пункты 3–6. Наложение гауссова шума и измерение PSNR')
    gauss=[];noises=[]
    for lev in GAUSSIAN_LEVELS:
        if cancel():raise InterruptedError('Пользователь остановил расчёт')
        noisy=m.as_u8(m.add_noise(clean,'gaussian',lev,seed,interp))
        data={'σ_или_v':lev,'σ_пикс':255*(np.sqrt(lev) if interp=='variance_fraction' else lev),
              'PSNR_дБ':m.psnr(clean,noisy),'оценка_качества':'','оценка_искажений':''}
        gauss.append(data);noises.append(noisy)
        if lev in (GAUSSIAN_LEVELS[0],GAUSSIAN_LEVELS[-1]):
            io.write_image(root/'01_шумы'/f'гауссов_{lev:g}.png',noisy)
        progress(f'ЛР65: гауссов шум {lev:g}')
    report.table('гауссов_шум',gauss,title='Зависимость PSNR от параметра гауссова шума')
    io.plot_series(root/'графики'/'65_гауссов_шум_PSNR.png',
                   {'Гауссов шум':([r['σ_или_v'] for r in gauss],[r['PSNR_дБ'] for r in gauss])},
                   'Влияние гауссова шума','Параметр шума','PSNR, дБ')
    # Один шум при всех фильтрах, иначе фильтры нельзя сравнить корректно.
    noisy_gaussian=noises[-1]
    report.section('Пункт 14: наложение импульсного шума')
    impulses=[];noises=[]
    for p in IMPULSE_LEVELS:
        if cancel():raise InterruptedError('Пользователь остановил расчёт')
        noisy=m.as_u8(m.add_noise(clean,'impulse',p,seed))
        impulses.append({'вероятность_%':p*100,'PSNR_дБ':m.psnr(clean,noisy),
                         'оценка_качества':'','оценка_искажений':''})
        noises.append(noisy)
        if p in (IMPULSE_LEVELS[0],IMPULSE_LEVELS[-1]):
            io.write_image(root/'01_шумы'/f'импульс_{p:g}.png',noisy)
        progress(f'ЛР65: импульсный шум {p*100:g}%')
    report.table('импульсный_шум',impulses,title='Зависимость PSNR от вероятности импульсного шума')
    io.plot_series(root/'графики'/'65_импульс_PSNR.png',
                   {'Импульсный шум':([r['вероятность_%'] for r in impulses],[r['PSNR_дБ'] for r in impulses])},
                   'Влияние импульсного шума','Вероятность испорченного пикселя, %','PSNR, дБ')
    noisy_impulse=noises[-1]
    report.section('Пункты 7–15: сравнение фильтров при гауссовом, импульсном шуме и без шума')
    root_exp=root/'02_фильтрация';sigma_home=float(config.get('home_sigma',HOME_SIGMAS[int(config.get('home_variant',1))]))
    # Для адаптивного фильтра берём измеренную СКО ошибки синтетического шума,
    # а не 255*p для salt-and-pepper: p не является среднеквадратичным отклонением.
    cases={'Гауссов':(noisy_gaussian,float(np.sqrt(np.mean((noisy_gaussian.astype(float)-clean)**2)))),
           'Импульсный':(noisy_impulse,float(np.sqrt(np.mean((noisy_impulse.astype(float)-clean)**2)))),
           'Без шума':(clean,0.)}
    mean_rows=[];threshold_rows=[];median_rows=[];adaptive_rows=[]
    for case,(noisy,sigma_noise) in cases.items():
        compare=[('Исходное',clean),('С шумом' if case!='Без шума' else 'Без шума',noisy)]
        def add(kind,params,description,category):
            out=apply_filter(noisy,kind,**params,sigma_noise=sigma_noise)
            value=m.psnr(clean,m.as_u8(out))
            row={'тип_шума':case,'фильтр':description,'PSNR_дБ':value,
                 'PSNR_до_дБ':m.psnr(clean,noisy),'прирост_PSNR_дБ':value-m.psnr(clean,noisy),
                 'оценка_качества':'','оценка_искажений':''}
            category.append(row)
            folder=io.ensure(root_exp/case)
            slug=description.replace(' ','_').replace('×','x').replace('σ','s').replace('=','_').replace('%','pct')
            # Сохраняем ВСЕ фильтрованные изображения для последующей субъективной оценки.
            io.write_image(folder/(slug+'.png'),out)
            return out,value
        for n,s in GAUSS_CONFIGS:
            out,val=add('Гауссов',{'size':n,'sigma':s},f'Гауссов {n}×{n} σ={s:g}',mean_rows)
            if n==3 and s==1:compare.append((f'Гауссов 3×3 • {val:.1f}дБ',out))
        out,val=add('Гауссов',{'size':3,'sigma':sigma_home},f'Гауссов 3×3 σ_дом={sigma_home:g}',mean_rows)
        for threshold in THRESHOLDS:
            out,val=add('Пороговый',{'threshold':threshold},f'Пороговый min={threshold}%',threshold_rows)
            if threshold==11:compare.append((f'Пороговый 11% • {val:.1f}дБ',out))
        for n in MEDIAN_SIZES:
            out,val=add('Медианный',{'size':n},f'Медианный {n}×{n}',median_rows)
            if n==3:compare.append((f'Медианный 3×3 • {val:.1f}дБ',out))
        out,val=add('Адаптивный',{'size':3},'Адаптивный 3×3 (доп.)',adaptive_rows)
        compare.append((f'Адаптивный 3×3 • {val:.1f}дБ',out))
        io.image_panel(root_exp/(f'Сравнение_{case}.png'),compare,3,
                       f'ЛР65: {case}, PSNR относительно оригинала')
        progress(f'ЛР65: фильтрация • {case}')
        if cancel():raise InterruptedError('Пользователь остановил расчёт')
    for label,name,rows in [('усредняющие','Усредняющие/гауссовы фильтры',mean_rows),
                             ('пороговые','Пороговые фильтры',threshold_rows),
                             ('медианные','Медианные фильтры',median_rows),
                             ('адаптивный','Дополнительный адаптивный фильтр',adaptive_rows)]:
        report.table(label,rows,title=name)
        groups={}
        names=list(dict.fromkeys(r['фильтр'] for r in rows))
        for case in cases:
            # Для наглядности X — номер конфигурации; в CSV есть точные значения.
            rr=[r for r in rows if r['тип_шума']==case]
            groups[case]=([names.index(r['фильтр'])+1 for r in rr],[r['PSNR_дБ'] for r in rr])
        io.plot_series(root/'графики'/f'65_{label}_PSNR.png',groups,
                       f'Сравнение: {name} (сверить названия с CSV)','Номер конфигурации из CSV','PSNR, дБ',integer_x=True)
    report.section('Количественный анализ и выводы по проведенным опытам')
    report.say(f"Гауссов шум: изменение PSNR от {gauss[0]['PSNR_дБ']:.2f} до {gauss[-1]['PSNR_дБ']:.2f} дБ при увеличении заданного параметра.")
    report.say(f"Импульсный шум: изменение PSNR от {impulses[0]['PSNR_дБ']:.2f} до {impulses[-1]['PSNR_дБ']:.2f} дБ при росте вероятности {IMPULSE_LEVELS[0]*100:g}–{IMPULSE_LEVELS[-1]*100:g}%.")
    for case in cases:
        rr=[r for r in mean_rows+threshold_rows+median_rows+adaptive_rows if r['тип_шума']==case]
        best=max(rr,key=lambda v:v['PSNR_дБ'])
        report.say(f"Для сценария {case}, наибольший измеренный PSNR={best['PSNR_дБ']:.2f} дБ у «{best['фильтр']}». Это объективный критерий, не субъективная оценка.")
    report.say('Условие «без шума» используется как контрольный опыт: фильтрация чистого изображения может снижать PSNR.')
    report.say('Субъективные оценки 1–5 и степень заметности искажений нужно внести вручную после просмотра PNG; '
               'приложение не заменяет их оценкой по PSNR.')
    report.say('Гауссовские уровни трактуются как заданная модель синтетического шума; '
               'числа не тождественны измерениям закрытой программы Filter.exe.')
    report.finish({'image':config['image'],'seed':seed,'noise_interpretation':interp,
                   'home_variant':config.get('home_variant',1),'home_sigma':sigma_home})
    progress(f'ЛР65: полный отчет сохранён: {root}')
    return {'folder':str(root),'preview':str(root_exp/'Сравнение_Гауссов.png'),
            'images':{'Исходное':clean,'Гауссов шум':noisy_gaussian,
                      'Импульсный шум':noisy_impulse,
                      'Сравнение фильтров':io.read_image(root_exp/'Сравнение_Гауссов.png')},
            'metrics':{'шум_гауссов':len(gauss),'шум_импульсный':len(impulses),
                       'фильтрации':len(mean_rows)+len(threshold_rows)+len(median_rows)}}
