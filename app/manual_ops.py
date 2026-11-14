"""Независимые действия на готовых файлах, не запускающие лабораторию целиком.

Каждая функция принимает config, progress, cancel — контракт BatchWorker.
Содержимое рассчитано/сохранено только по явно выбранным исходным файлам.
"""
from __future__ import annotations
import json
import re
import shutil
import subprocess
from pathlib import Path
import numpy as np
from PIL import Image
from . import external_ops as io, math_utils as m
from . import lab65, lab_audacity, lab_ffmpeg


def _root(lab, cfg, suffix='операции_по_выбору'):
    return io.ensure(Path(cfg.get('output') or io.result_dir(lab)) / suffix)


def _image(path):
    if not path:raise ValueError('Выберите входной файл изображения')
    return io.read_image(path)


def _check(cancel):
    if cancel():raise InterruptedError('Операция остановлена пользователем')


def _images_result(root, image_dict, metrics=None, basename='результат'):
    src=list(image_dict.items())
    panel=io.image_panel(root/(basename+'_сравнение.png'),src,cols=2,title=basename)
    if metrics:
        io.write_csv(root/(basename+'_показатели.csv'),[metrics])
    return {'folder':str(root),'images':image_dict,'preview':str(panel),'metrics':metrics or {}}


def view_image(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    src=_image(config.get('input'))
    progress(f'Загружен снимок {src.shape[1]}×{src.shape[0]} пикселей')
    return {'images':{'Открытый снимок':src},'metrics':{'размер':f'{src.shape[1]}×{src.shape[0]}'},'folder':str(Path(config['input']).parent)}


def resize_image(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    src=_image(config.get('input'))
    factor=float(config.get('factor',4))
    if factor<=0 or not np.isfinite(factor):raise ValueError('Масштаб должен быть > 0')
    w=int(config.get('width') or max(1,round(src.shape[1]/factor)))
    h=int(config.get('height') or max(1,round(src.shape[0]/factor)))
    if w<1 or h<1 or w*h>100_000_000:raise ValueError('Недопустимое разрешение результата')
    kind=str(config.get('interpolation','bicubic')).lower()
    methods={'nearest':Image.Resampling.NEAREST,'bicubic':Image.Resampling.BICUBIC,
             'bilinear':Image.Resampling.BILINEAR,'lanczos':Image.Resampling.LANCZOS}
    if kind not in methods:raise ValueError('Метод интерполяции не найден')
    result=np.array(Image.fromarray(src).resize((w,h),methods[kind]))
    root=_root(61,config)
    filename=f'масштаб_{w}x{h}_{kind}.bmp'
    path=io.write_image(root/filename,result)
    progress(f'Создан BMP: {path}')
    return {**_images_result(root,{'Исходное':src,'Масштабированное':result},
                  {'вход':str(config['input']),'выход':str(path),'метод':kind,'ширина':w,'высота':h},'масштабирование'),
            'generated_image':str(path)}


def crop_image(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    src=_image(config.get('input'))
    x,y=int(config.get('x',0)),int(config.get('y',0))
    w,h=int(config.get('width',128)),int(config.get('height',128))
    if min(x,y)<0 or min(w,h)<1 or x+w>src.shape[1] or y+h>src.shape[0]:
        raise ValueError(f'Фрагмент ({x},{y}) {w}×{h} выходит за изображение {src.shape[1]}×{src.shape[0]}')
    dst=src[y:y+h,x:x+w].copy()
    root=_root(config.get('lab',64),config)
    path=io.write_image(root/f'фрагмент_x{x}_y{y}_{w}x{h}.png',dst)
    progress(f'Извлечён фрагмент {path}')
    return {**_images_result(root,{'Исходное':src,'Фрагмент':dst},
                    {'x':x,'y':y,'ширина':w,'высота':h,'файл':str(path)},'фрагмент'),
            'generated_image':str(path)}


def compare_images(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    a=_image(config.get('reference'));b=_image(config.get('candidate'))
    if a.shape != b.shape:raise ValueError('Сравниваемые изображения должны иметь одинаковый размер и число каналов')
    diff=np.abs(a.astype(np.int16)-b.astype(np.int16)).astype(np.uint8)
    md={'эталон':str(config['reference']),'сравниваемое':str(config['candidate']),
        'MSE':m.mse(a,b),'RMSE':float(np.sqrt(m.mse(a,b))),'PSNR_дБ':m.psnr(a,b)}
    root=_root(config.get('lab',61),config)
    progress('Объективное сравнение завершено: '+f'PSNR={md["PSNR_дБ"]:.3f} дБ')
    return _images_result(root,{'Эталон':a,'Сравниваемое':b,'Разность':diff,
                               'Разность ×4':m.as_u8(diff.astype(float)*4)},md,'сравнение_двух_файлов')


def convert_jpeg(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    a=_image(config.get('input'))
    quality=int(config.get('quality',75))
    mode=str(config.get('mode','4:2:0'))
    if quality<1 or quality>100:raise ValueError('Quality допустимо 1–100')
    if mode not in ('4:4:4','4:2:2','4:2:0'):raise ValueError('Недопустимая субдискретизация')
    root=_root(61,config)
    path=root/f'кодирование_Q{quality}_{mode.replace(":","")}.jpg'
    Image.fromarray(a).save(path,format='JPEG',quality=quality,
                            subsampling={'4:4:4':0,'4:2:2':1,'4:2:0':2}[mode],optimize=True)
    b=io.read_image(path)
    decoded=io.write_image(root/f'декодированное_Q{quality}.bmp',b)
    metrics={'JPEG_байт':path.stat().st_size,'кратность_к_несжатому_RGB':a.size/path.stat().st_size,
             'PSNR_дБ':m.psnr(a,b),'MSE':m.mse(a,b),'quality':quality,'цветность':mode}
    progress(f'Сохранён JPEG: {path.name}; PSNR={metrics["PSNR_дБ"]:.3f} дБ')
    return {**_images_result(root,{'Исходное':a,'JPEG после декодирования':b,
              'Разность ×4':m.as_u8(abs(a.astype(float)-b)*4)},metrics,'кодирование_JPEG'),
            'generated_image':str(decoded)}


def calculate_spectrum(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    img=_image(config.get('input'))
    gray=m.luminance(img)
    kind=config.get('transform','ДКП');n=int(config.get('block',4))
    if n<1:raise ValueError('Размер блока должен быть положительным')
    x,y=int(config.get('x',0)),int(config.get('y',0))
    if not(0<=x<gray.shape[1] and 0<=y<gray.shape[0]):raise ValueError('Координата вне изображения')
    if x+n>gray.shape[1] or y+n>gray.shape[0]:raise ValueError('Блок N×N выходит за границы изображения')
    block=gray[y:y+n,x:x+n]
    coeff=m.transform_forward(block,kind)
    restored=m.transform_inverse(coeff,kind)
    mag=np.log1p(abs(coeff));mag=(mag/(mag.max() or 1.)*255).astype(np.uint8)
    root=_root(64,config)
    def matrix_export(name,arr):
        io.write_csv(root/name,[{'i':i,**{f'j={j}':float(arr[i,j]) for j in range(n)}} for i in range(n)])
    matrix_export('блок_пространственные_отсчеты.csv',block)
    matrix_export('спектр_модуль.csv',abs(coeff))
    if np.iscomplexobj(coeff):
        matrix_export('спектр_фаза_радианы.csv',np.angle(coeff))
        matrix_export('спектр_действительная.csv',coeff.real)
        matrix_export('спектр_мнимая.csv',coeff.imag)
    else:matrix_export('спектр_знаковый.csv',coeff)
    factor=max(1,256//n)
    up=lambda a:np.repeat(np.repeat(m.as_u8(a),factor,0),factor,1)
    metrics={'преобразование':kind,'размер_блока':n,'x_пиксель':x,'y_пиксель':y,
             'максимальная_ошибка_обратного_преобразования':float(np.max(abs(block-restored)))}
    progress(f'Спектр блока с координатами X={x}, Y={y}: {kind}; матрицы экспортированы в CSV')
    return _images_result(root,{'Исходное':img,'Выбранный блок':up(block),
                                'Модуль спектра, log':up(mag),'Восстановленный блок':up(restored)},
                          metrics,'спектральный_анализ')


def noise_only(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    a=_image(config.get('input'));kind=config.get('noise_type','gaussian')
    val=float(config.get('noise_value',.0018))
    distorted=m.as_u8(m.add_noise(a,kind,val,int(config.get('seed',42)),config.get('noise_interpretation','variance_fraction')))
    root=_root(65,config)
    path=io.write_image(root/f'шум_{kind}_{val:g}_seed{int(config.get("seed",42))}.bmp',distorted)
    metrics={'модель':kind,'параметр':val,'PSNR_дБ':m.psnr(a,distorted),'MSE':m.mse(a,distorted),
             'файл':str(path)}
    progress('Сгенерировано зашумлённое изображение: '+str(path))
    return {**_images_result(root,{'Исходное':a,'Зашумлённое':distorted,
                   'Разность ×4':m.as_u8(abs(a.astype(float)-distorted)*4)},metrics,'наложение_шума'),
            'generated_noisy':str(path)}


def filter_only(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    a=_image(config.get('input'));kind=config.get('filter','Гауссов')
    sigma=float(config.get('sigma',1.))
    sig_noise=float(config.get('sigma_noise',6.))
    if kind=='Адаптивный' and config.get('sigma_noise_auto',True) and config.get('reference'):
        clean_ref=_image(config['reference'])
        if clean_ref.shape!=a.shape:raise ValueError('Для оценки σ шума нужен эталон того же размера')
        sig_noise=float(np.sqrt(np.mean((a.astype(float)-clean_ref.astype(float))**2)))
    result=m.as_u8(lab65.apply_filter(a,kind,int(config.get('size',3)),sigma,
                float(config.get('threshold',11)),sig_noise,config.get('kernel')))
    root=_root(65,config)
    path=io.write_image(root/f'фильтр_{kind}_{int(config.get("size",3))}.bmp',result)
    metrics={'фильтр':kind,'файл_результата':str(path),'MSE_изменения_от_входа':m.mse(a,result),
             'σ_шума_для_адаптивного_фильтра':sig_noise if kind=='Адаптивный' else None}
    comparison={'Входное изображение':a,'После фильтра':result,
                'Изменённые отсчёты ×4':m.as_u8(abs(a.astype(float)-result)*4)}
    if config.get('reference'):
        ref=_image(config['reference'])
        if ref.shape!=a.shape:raise ValueError('Размер эталона не совпадает с выбранным файлом')
        metrics.update({'PSNR_входного_дБ':m.psnr(ref,a),'PSNR_выходного_дБ':m.psnr(ref,result),
                        'прирост_PSNR_дБ':m.psnr(ref,result)-m.psnr(ref,a)})
        comparison={'Эталон':ref,'Входной файл':a,'После фильтра':result,
                    'Ошибка от эталона ×4':m.as_u8(abs(ref.astype(float)-result)*4)}
    progress(f'Фильтр «{kind}» применён к выбранному снимку: {path}')
    return {**_images_result(root,comparison,metrics,'фильтрация_отдельного_файла'),
            'generated_image':str(path)}


def audio_resample(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    path=config.get('input')
    if not path:raise ValueError('Выберите исходный WAV или FLAC')
    samples,sr,subtype=io.read_audio_lossless(path)
    target=int(config.get('rate',44100))
    if target<8000 or target>384000:raise ValueError('Частота вне диапазона 8–384 кГц')
    out=m.resample_audio(samples,sr,target)
    root=_root('Audacity',config)
    dest=io.write_audio_wav(root/f'передискретизация_{sr}_to_{target}.wav',out,target)
    metrics={'исходная_частота':sr,'результат_Гц':target,'каналы':samples.shape[1],
             'исходное_число_отсчётов':len(samples),'новое_число_отсчётов':len(out),
             'исходная_длительность_с':len(samples)/sr,'новая_длительность_с':len(out)/target,
             'сохранено':str(dest)}
    io.write_csv(root/'отдельный_resample.csv',[metrics])
    progress(f'Получен WAV: {sr} → {target} Гц, файл: {dest}')
    return {'folder':str(root),'metrics':metrics,'generated_audio':str(dest)}


def audio_encode(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    path=config.get('input')
    if not path or not Path(path).is_file():raise ValueError('Выберите исходный аудиофайл')
    ffmpeg=config.get('ffmpeg') or 'ffmpeg'
    if not (shutil.which(ffmpeg) or Path(ffmpeg).is_file()):raise FileNotFoundError(ffmpeg)
    codec=config.get('codec','MP3');encoder,extension=lab_audacity.ENCODERS[codec]
    bitrate=int(config.get('bitrate_kbps',160));rate=int(config.get('rate',44100))
    if bitrate<8 or bitrate>512:raise ValueError('Битрейт вне диапазона 8–512 кбит/с')
    root=_root('Audacity',config)
    dst=root/f'{Path(path).stem}_{codec}_{bitrate}k{extension}'
    args=[ffmpeg,'-y','-hide_banner','-loglevel','error','-i',str(path),'-vn',
          '-c:a',encoder,'-b:a',f'{bitrate}k','-ar',str(rate),str(dst)]
    try:lab_audacity._run_ffmpeg(args,cancel)
    except Exception:dst.unlink(missing_ok=True);raise
    probed=lab_audacity.probe_encoded_audio(dst,ffmpeg=ffmpeg)
    metrics={'кодек':codec,'задано_кбитс':bitrate,'битрейт_потока_кбитс':probed.get('bitrate_kbps'),
             'фактическая_частота_Гц':probed.get('sample_rate'),
             'фактическое_число_каналов':probed.get('channels'),
             'размер_файла_байт':dst.stat().st_size,'выход':str(dst)}
    io.write_csv(root/'кодирование_одного_файла.csv',[metrics])
    progress('Кодирование готово: '+str(dst))
    return {'folder':str(root),'metrics':metrics,'generated_audio':str(dst)}


def audio_compare(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    ref=config.get('reference');tested=config.get('candidate')
    if not ref or not tested:raise ValueError('Выберите два аудиофайла')
    ffmpeg=config.get('ffmpeg') or 'ffmpeg'
    rate=int(config.get('rate',44100));channels=int(config.get('channels',2))
    a=lab_audacity._decode(ref,rate,channels,ffmpeg)
    b=lab_audacity._decode(tested,rate,channels,ffmpeg)
    lag=0
    if config.get('has_marker',False):b,lag=lab_audacity.align_with_marker(a,b,rate)
    else:
        if len(b)<len(a):raise ValueError('Кандидат короче эталона. Выравняйте по метке или подрежьте исходные файлы.')
        b=b[:len(a)]
    metrics=m.audio_difference_metrics(a,b)
    metrics.update({'задержка_отсчётов':lag,'частота_сравнения_Гц':rate,'каналы':channels})
    root=_root('Audacity',config)
    diff=a-b
    dest=io.write_audio_wav(root/'разность_двух_файлов.wav',diff,rate)
    chart=lab_audacity.spectrum(root/'спектры_двух_файлов.png',
             [('Эталон',a,rate),('Сравниваемое',b,rate),('Разность',diff,rate)],rate,
             'Сравнение двух выбранных аудиофайлов')
    io.write_csv(root/'сравнение_двух_аудиофайлов.csv',[metrics])
    progress(f'SNR={metrics["SNR_dB"]:.3f} дБ, разностный WAV: {dest}')
    return {'folder':str(root),'images':{'Спектры':io.read_image(chart)},'preview':str(chart),'metrics':metrics}


def video_prepare(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    ffmpeg,ffprobe=lab_ffmpeg._checked_tools(config.get('ffmpeg','ffmpeg'),config.get('ffprobe','ffprobe'))
    source=config.get('source');size=tuple(config.get('size',(1920,1080)))
    if not source or not Path(source).is_file():raise FileNotFoundError('Выберите видеопоток')
    root=_root('FFmpeg',config)
    target=root/f'эталон_{lab_ffmpeg.resolution_label(size)}.mkv'
    lab_ffmpeg._reference(ffmpeg,source,target,size,root/'масштабирование_команда.txt',cancel)
    image=lab_ffmpeg._first_frame(ffmpeg,target,root/'эталон_кадр.png',cancel)
    metrics={'файл':str(target),'разрешение':lab_ffmpeg.resolution_label(size),
             'метод':'bicubic + pad + FFV1 lossless'}
    progress(f'Подготовлен эталон FFV1: {target}')
    return {'folder':str(root),'images':{'Эталонный кадр':image},'metrics':metrics,
            'generated_reference':str(target)}


def video_encode(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    ffmpeg,ffprobe=lab_ffmpeg._checked_tools(config.get('ffmpeg','ffmpeg'),config.get('ffprobe','ffprobe'))
    source=config.get('source')
    if not source or not Path(source).is_file():raise FileNotFoundError('Выберите входной видеофайл')
    codec=config.get('codec','H.264')
    bitrate=config.get('bitrate')
    if bitrate is not None and int(bitrate)<=0:raise ValueError('Битрейт должен быть положительным')
    root=_root('FFmpeg',config)
    target=root/f'{Path(source).stem}_{codec.replace(".","").replace("-","")}_{"default" if bitrate is None else bitrate}.mkv'
    t=lab_ffmpeg._encode(ffmpeg,source,target,codec,bitrate,root/'кодирование_команда.txt',cancel)['seconds']
    info=lab_ffmpeg.probe(target,ffprobe)
    metrics={'вход':str(source),'выход':str(target),'кодек':codec,'задано_бит_с':bitrate,
             'фактический_битрейт':info['bitrate_bps'],'время_кодирования_с':t,
             'скорость_кадров_с':info['frames']/t if info['frames'] and t>0 else None}
    io.write_csv(root/'одиночное_кодирование.csv',[metrics])
    progress(f'{codec} закодирован в {target}')
    return {'folder':str(root),'metrics':metrics,'generated_video':str(target),'video':str(target)}


def video_metrics(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    ffmpeg,ffprobe=lab_ffmpeg._checked_tools(config.get('ffmpeg','ffmpeg'),config.get('ffprobe','ffprobe'))
    source=config.get('reference');candidate=config.get('candidate')
    if not source or not candidate:raise ValueError('Укажите эталон и закодированное видео')
    a,b=lab_ffmpeg.probe(source,ffprobe),lab_ffmpeg.probe(candidate,ffprobe)
    if (a['width'],a['height'])!=(b['width'],b['height']):raise ValueError('Сравнение PSNR/SSIM требует совпадения размеров')
    if a['fps'] and b['fps'] and abs(a['fps']-b['fps'])>.01:
        raise ValueError('Не совпадают частоты кадров. Сначала приведите потоки к одной FPS')
    if a['frames'] and b['frames'] and a['frames']!=b['frames']:
        raise ValueError('Не совпадает число кадров. Подготовьте одинаковые временные интервалы')
    if a['duration'] and b['duration'] and abs(a['duration']-b['duration'])>max(0.05,1./(a['fps'] or 25)):
        raise ValueError('Не совпадает длительность видеороликов')
    root=_root('FFmpeg',config)
    metrics=lab_ffmpeg._measure(ffmpeg,candidate,source,root,'выбранные_видео',cancel)
    metrics.update({'эталон':str(source),'сравниваемое':str(candidate)})
    graphics=lab_ffmpeg._preview(ffmpeg,source,candidate,root,'выбранные_видео',cancel)
    io.write_csv(root/'PSNR_SSIM_двух_видео.csv',[metrics])
    progress(f'PSNR={metrics["psnr"]:.3f} дБ, SSIM={metrics["ssim"]:.5f}')
    return {**graphics,'folder':str(root),'metrics':metrics}


def video_frame(config,progress=lambda s:None,cancel=lambda:False):
    _check(cancel)
    ffmpeg,ffprobe=lab_ffmpeg._checked_tools(config.get('ffmpeg','ffmpeg'),config.get('ffprobe','ffprobe'))
    source=config.get('source')
    if not source or not Path(source).is_file():raise FileNotFoundError('Выберите видео')
    sec=float(config.get('seconds',0))
    if sec<0:raise ValueError('Время должно быть неотрицательным')
    root=_root('FFmpeg',config)
    path=root/f'кадр_{sec:.3f}с.png'
    args=[ffmpeg,'-y','-hide_banner','-loglevel','error','-ss',str(sec),'-i',str(source),
          '-map','0:v:0','-frames:v','1','-update','1',str(path)]
    lab_ffmpeg.run_command(args,root/'извлечение_кадра.txt',cancel)
    frame=io.read_image(path)
    progress(f'Кадр {sec:g} с извлечён: {path}')
    return {'folder':str(root),'images':{'Извлечённый кадр':frame},
            'generated_image':str(path),'metrics':{'время_с':sec,'файл':str(path)}}
