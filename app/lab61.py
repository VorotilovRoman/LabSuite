"""ЛР №61: преддискретизация, ДКП 8×8, квантование, цветность, квартальные матрицы."""
from __future__ import annotations
from pathlib import Path
from io import BytesIO
from PIL import Image
import numpy as np
from . import math_utils as m
from . import external_ops as io


def _valid_image(path,label):
    if not path:raise ValueError(f'Выберите файл изображения для «{label}»')
    return io.read_image(path)


def compress(image,mode='4:2:2',qy=None,qc=None,scale_y=1.,scale_c=1.,downsample='average'):
    qy=m.QY_STANDARD if qy is None else np.asarray(qy,dtype=float)
    qc=m.QC_STANDARD if qc is None else np.asarray(qc,dtype=float)
    y,u,v=m.rgb_to_yuv(image,mode,downsample)
    yr,cy,ty=m.spectral_process(y,'ДКП',8,qy,scale_y)
    ur,cu,tu=m.spectral_process(u,'ДКП',8,qc,scale_c)
    vr,cv,tv=m.spectral_process(v,'ДКП',8,qc,scale_c)
    restored=m.yuv_to_rgb(yr,ur,vr,mode)
    quant=[cy,cu,cv]
    coeffs=sum(int(np.count_nonzero(c)) for c in quant)
    total=sum(c.size for c in quant)
    ratio=m.estimate_entropy_ratio(quant,np.asarray(image).size)
    # Два РАЗНЫХ результата: экспериментальный JPEG-файл PIL и наша отдельная модель ДКП.
    # PIL ограничивает элементы матриц до 255: отличие критично при масштабе Q×20.
    qy_pillow=np.clip(np.rint(qy*scale_y),1,255).astype(int)
    qc_pillow=np.clip(np.rint(qc*scale_c),1,255).astype(int)
    clamp_percent=100*float(np.mean(np.concatenate(((qy*scale_y).ravel(),(qc*scale_c).ravel()))>255))
    buffer=BytesIO()
    Image.fromarray(np.asarray(image,dtype=np.uint8)).save(buffer,format='JPEG',
       qtables=[qy_pillow.ravel().tolist(),qc_pillow.ravel().tolist()],
       subsampling={'4:4:4':0,'4:2:2':1,'4:2:0':2}[mode],optimize=True)
    jpeg_data=buffer.getvalue()
    jpeg_recovered=np.asarray(Image.open(BytesIO(jpeg_data)).convert('RGB'))
    jpeg_ratio=float(np.asarray(image).size/len(jpeg_data))
    out={'restored':restored, 'difference':m.as_u8(np.abs(np.asarray(image,dtype=float)-restored)),
         'coeffs_vis':m.coefficient_visualization(cy,limit_h=y.shape[0],limit_w=y.shape[1]),
         'psnr':m.psnr(image,restored),'mse':m.mse(image,restored),
         'entropy_ratio':ratio,'jpeg_ratio_raw24':jpeg_ratio,
         'jpeg_file_size_bytes':len(jpeg_data),'jpeg_psnr':m.psnr(image,jpeg_recovered),
         'jpeg_clamped_q_pct':clamp_percent,'reference_jpeg':jpeg_data,
         'nonzero':coeffs,'coeff_count':total,
         'zero_share_pct':(total-coeffs)*100/total,'time_s':ty+tu+tv,
         'mode':mode,'scale_y':scale_y,'scale_c':scale_c}
    return out


def _save_run(img,out,folder,name,notes=None):
    folder=io.ensure(folder)
    io.write_image(folder/(name+'_восстановленное.bmp'),out['restored'])
    (folder/(name+'_настоящий_JPEG.jpg')).write_bytes(out['reference_jpeg'])
    io.write_image(folder/(name+'_разность.png'),out['difference'])
    io.write_image(folder/(name+'_коэффициенты_Y.png'),out['coeffs_vis'])
    preview=io.image_panel(folder/(name+'_сравнение.png'),[
        ('Исходное',img),('Восстановленное',out['restored']),('Абсолютная разность ×4',m.as_u8(out['difference'].astype(float)*4)),
        ('Коэффициенты Y',out['coeffs_vis'])],cols=2,
        title=f'JPEG-модель • {out["mode"]} • PSNR {out["psnr"]:.2f} дБ')
    if notes:io.write_text(folder/(name+'_параметры.txt'),notes)
    return preview


def single(config,progress=lambda x:None,cancel=lambda:False):
    img=_valid_image(config.get('image') or config.get('bicubic') or config.get('nearest'),'ЛР61')
    target=io.ensure(Path(config.get('output') or io.result_dir(61))/'одиночные')
    progress('ЛР61: расчёт ДКП, квантования и восстановления')
    out=compress(img,config.get('mode','4:2:2'),config.get('qy'),config.get('qc'),
                 float(config.get('scale_y',1)),float(config.get('scale_c',1)),config.get('chroma','average'))
    name=f'JPEG_{out["mode"].replace(":","")}_Y{out["scale_y"]}_C{out["scale_c"]}'
    preview=_save_run(img,out,target,name)
    csv={k:out[k] for k in ('mode','scale_y','scale_c','psnr','mse','entropy_ratio','jpeg_ratio_raw24','jpeg_psnr','jpeg_file_size_bytes','jpeg_clamped_q_pct','zero_share_pct','time_s')}
    io.write_csv(target/(name+'.csv'),[csv])
    io.write_text(target/(name+'_лог.txt'), '\n'.join([f'{k}: {io.safe_float(v)}' for k,v in csv.items()])+
                  '\nКоэффициент сжатия: энтропийная оценка, не реальный JPEG.\n')
    progress(f'Результат: PSNR={out["psnr"]:.2f} дБ; {preview}')
    return {'preview':str(preview),'metrics':csv,'folder':str(target),'images':{'Исходное':img,'Восстановленное':out['restored'],'Разность':out['difference'],'Коэффициенты':out['coeffs_vis']}}


def prepare(config,progress=lambda x:None,cancel=lambda:False):
    source=config.get('source') or config.get('image')
    if not source:raise ValueError('Выберите исходное крупное изображение')
    factor=int(config.get('factor',4))
    out_dir=io.ensure(Path(config.get('output') or io.result_dir(61))/'подготовка')
    near,original_size=io.downsample(source,factor,'nearest',out_dir/'Изображение1_nearest.bmp')
    bic,_=io.downsample(source,factor,'bicubic',out_dir/'Изображение2_bicubic.bmp')
    preview=io.image_panel(out_dir/'сравнение_интерполяций.png',
                           [('Nearest neighbor',near),('Bicubic',bic)],cols=2,
                           title=f'Уменьшение ×{factor}; исходное {original_size[0]}×{original_size[1]}')
    io.write_text(out_dir/'подготовка.txt',f'Исходный файл: {source}\nИсходное: {original_size}\n'
                  f'Результат: {near.shape[1]}×{near.shape[0]}. Метод: nearest / bicubic.\n')
    progress(f'Созданы два BMP: {out_dir}')
    return {'preview':str(preview),'nearest':str(out_dir/'Изображение1_nearest.bmp'),
            'bicubic':str(out_dir/'Изображение2_bicubic.bmp'),'folder':str(out_dir)}


def run_all(config,progress=lambda x:None,cancel=lambda:False):
    """Разделы А–Г методички ЛР61; пять масштабов строго по заданию."""
    base=io.ensure(Path(config.get('output') or io.result_dir(61))/'полный отчет')
    report=io.Reporter(61,base,'Лабораторная №61 — внутрикадровое JPEG-сжатие')
    near_path=config.get('nearest');bic_path=config.get('bicubic')
    if not near_path and config.get('source'):
        prep=prepare(config,progress);near_path=prep['nearest'];bic_path=bic_path or prep['bicubic']
    if not near_path:raise ValueError('Для пункта А нужна версия с nearest neighbor (или исходное для подготовки)')
    if not bic_path:raise ValueError('Для пунктов Б–Г нужна версия с бикубической интерполяцией')
    near,bic=io.read_image(near_path),io.read_image(bic_path)
    report.say(f'Изображение 1 (nearest): {near_path} — {near.shape[1]}×{near.shape[0]}')
    report.say(f'Изображение 2 (bicubic): {bic_path} — {bic.shape[1]}×{bic.shape[0]}')
    if min(*near.shape[:2],*bic.shape[:2])<200:report.say('ПРЕДУПРЕЖДЕНИЕ: одна из сторон изображения меньше 200 пикселей (требование преподавателя).')
    if cancel():raise InterruptedError('Остановлено пользователем')
    saved_near=io.write_image(base/'исходные'/'Изображение1_nearest.bmp',near)
    saved_bic=io.write_image(base/'исходные'/'Изображение2_bicubic.bmp',bic)
    qy=np.asarray(config.get('qy',m.QY_STANDARD),float)
    qc=np.asarray(config.get('qc',m.QC_STANDARD),float)
    downsample=config.get('chroma','average')
    report.section('А. Ознакомление, перевод RGB→YUV и ДКП для изображения nearest')
    a=compress(near,'4:2:2',qy,qc,downsample=downsample)
    preview=_save_run(near,a,base/'А_базовая_обработка','A_4_2_2')
    report.say(f'RGB→YUV 4:2:2, масштабы Y/C = 1, PSNR={a["psnr"]:.3f} дБ, '
               f'доля нулей={a["zero_share_pct"]:.2f}%, энтропийное отношение≈{a["entropy_ratio"]:.2f}.')
    progress('ЛР61: А выполнено')
    if cancel():raise InterruptedError('Остановлено пользователем')
    report.section('Б. Устранение цветовой избыточности: 4:4:4, 4:2:2, 4:2:0')
    rows=[];parts=[]
    for mode in ('4:4:4','4:2:2','4:2:0'):
        r=compress(bic,mode,qy,qc,downsample=downsample)
        _save_run(bic,r,base/'Б_цветовые_форматы','B_'+mode.replace(':',''))
        rows.append({'формат':mode,'PSNR_дБ':r['psnr'],'MSE':r['mse'],
                     'JPEG_реальное_сжатие_к_сырому_RGB':r['jpeg_ratio_raw24'],
                     'JPEG_PIL_PSNR_дБ':r['jpeg_psnr'],
                     'оценка_сжатия_энтропия':r['entropy_ratio'],'нулевых_%':r['zero_share_pct'],
                     'оценка_качества':''})
        parts.append((mode,r['restored']))
        progress(f'ЛР61: Б • {mode}')
        if cancel():raise InterruptedError('Остановлено пользователем')
    report.table('61_Б_цветовые_форматы',rows,title='Влияние субдискретизации цветности')
    report.say('Количественный анализ Б: ' + '; '.join(f"{r['формат']}: PSNR модели={r['PSNR_дБ']:.2f} дБ, реальный JPEG/PIL={r['JPEG_реальное_сжатие_к_сырому_RGB']:.2f}x" for r in rows))
    io.image_panel(base/'Б_цветовые_форматы'/'Б_сравнение_форматов.png',parts,3,'YUV: 4:4:4 / 4:2:2 / 4:2:0')
    report.section('В. Масштабирование матриц квантования')
    scales=[.1,.5,1.,5.,20.]
    rows=[];parts=[]
    mode=config.get('scale_mode','4:2:2')
    for scale in scales:
        r=compress(bic,mode,qy,qc,scale,scale,downsample)
        _save_run(bic,r,base/'В_масштабы',f'V_scale_{scale:g}')
        rows.append({'масштаб':scale,'формат':mode,'PSNR_дБ':r['psnr'],
                     'JPEG_реальное_сжатие_к_сырому_RGB':r['jpeg_ratio_raw24'],
                     'JPEG_PIL_PSNR_дБ':r['jpeg_psnr'],
                     'JPEG_ограничение_Q_выше_255_%':r['jpeg_clamped_q_pct'],
                     'оценка_сжатия_энтропия':r['entropy_ratio'],'нулевых_%':r['zero_share_pct'],
                     'оценка_качества':''})
        parts.append((f'Q×{scale:g} • PSNR {r["psnr"]:.1f} дБ',r['restored']))
        progress(f'ЛР61: В • масштаб {scale:g}')
        if cancel():raise InterruptedError('Остановлено пользователем')
    report.table('61_В_масштабы',rows,title='Зависимость искажений от коэффициента квантования')
    report.say('Количественный анализ В: при Q×'+f'{scales[0]:g}'+' PSNR='+f"{rows[0]['PSNR_дБ']:.2f}"+' дБ; при Q×'+f'{scales[-1]:g}'+' PSNR='+f"{rows[-1]['PSNR_дБ']:.2f}"+' дБ. Изменение: '+f"{rows[-1]['PSNR_дБ']-rows[0]['PSNR_дБ']:+.2f}"+' дБ. Нельзя трактовать это как субъективную оценку.')
    io.image_panel(base/'В_масштабы'/'В_сравнение.png',parts,3,'Изменение масштаба матрицы Y и C')
    io.plot_series(base/'графики'/'61_масштаб_PSNR.png',
                   {'PSNR учебной модели':(scales,[r['PSNR_дБ'] for r in rows]),
                    'PSNR реального PIL JPEG':(scales,[r['JPEG_PIL_PSNR_дБ'] for r in rows])},
                   'Зависимость PSNR от масштаба квантования','Масштаб матрицы','PSNR, дБ',xlog=True)
    io.plot_series(base/'графики'/'61_масштаб_сжатие_оценка.png',
                   {'Фактический JPEG (PIL)':(scales,[r['JPEG_реальное_сжатие_к_сырому_RGB'] for r in rows]),
                    'Энтропийная модель':(scales,[r['оценка_сжатия_энтропия'] for r in rows])},
                   'JPEG-файл (PIL) и энтропийная модель: разные величины','Масштаб матрицы','Кратность сжатия',xlog=True)
    report.section('Г. Влияние расположения малых шагов матрицы квантования')
    rows=[];parts=[]
    for name,top_left in (('Низкие частоты (левый верхний квадрант)',True),
                          ('Высокие частоты (правый нижний квадрант)',False)):
        custom=np.full((8,8),100.,dtype=float)
        custom[:4,:4]=1 if top_left else 100
        custom[4:,4:]=100 if top_left else 1
        r=compress(bic,'4:2:0',custom,np.ones((8,8)),downsample=downsample)
        slug='низкие' if top_left else 'высокие'
        _save_run(bic,r,base/'Г_матрицы',f'G_{slug}',notes='Матрица Y:\n'+str(custom)+'\nМатрица C: все 1\n')
        rows.append({'сохранённый_квадрант':name,'PSNR_дБ':r['psnr'],
                     'JPEG_реальное_сжатие_к_сырому_RGB':r['jpeg_ratio_raw24'],
                     'оценка_сжатия_энтропия':r['entropy_ratio'],'нулевых_%':r['zero_share_pct'],
                     'оценка_качества':''})
        parts.append((name,r['restored']))
        progress(f'ЛР61: Г • {slug}')
        if cancel():raise InterruptedError('Остановлено пользователем')
    report.table('61_Г_квадранты',rows,title='Влияние пространственной частоты на качество')
    report.say(f"Количественный анализ Г: сохранение низких частот PSNR {rows[0]['PSNR_дБ']:.2f} дБ, высоких — {rows[1]['PSNR_дБ']:.2f} дБ, разница {rows[0]['PSNR_дБ']-rows[1]['PSNR_дБ']:+.2f} дБ.")
    io.image_panel(base/'Г_матрицы'/'Г_сравнение.png',parts,2,'Сохранение низких / высоких частот')
    report.say('Субъективные оценки должен поставить человек, откройте CSV в «Оценки для отчёта».')
    report.say('Поле JPEG_реальное_сжатие_к_сырому_RGB — размер чистых RGB-данных (W×H×3) / физический размер PIL JPEG.\n'
               'Отдельно дана энтропийная оценка на основе собственной модели ДКП. Эти величины несопоставимы с результатом закрытой Lab.exe.\n'
               'JPEG ограничивает Q до 255; при крупных масштабах ограничение указано в CSV.')
    report.finish({'nearest':near_path,'bicubic':bic_path,'scales':scales,'chroma_method':downsample})
    progress(f'ЛР61: полный отчет сохранён в {base}')
    return {'folder':str(base),'nearest':str(saved_near),'bicubic':str(saved_bic),'preview':str(base/'Г_матрицы'/'Г_сравнение.png'),
            'images':{'Исходное Bicubic':bic,
                      'Малые Q: низкие частоты':parts[0][1],
                      'Малые Q: высокие частоты':parts[1][1],
                      'Сравнение режимов YUV':io.read_image(base/'Б_цветовые_форматы'/'Б_сравнение_форматов.png')},
            'metrics':{'experiments':'А, Б, В, Г','files':len(rows)}}
