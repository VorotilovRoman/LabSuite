"""FFmpeg laboratory: actual encoding, PSNR/SSIM, rate-control and performance.

All FFmpeg invocations are subprocesses (no shell), with cancellation and logs.
A row is never labelled successful if a command fails.  Subjective ratings remain empty.
"""
from __future__ import annotations
import json
import math
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from . import external_ops as io

CODECS = {
    'AV1': {'encoder': 'libaom-av1', 'options': ['-cpu-used', '6', '-threads', '4']},
    'H.265': {'encoder': 'libx265', 'options': ['-preset', 'medium', '-threads', '4', '-x265-params', 'log-level=error']},
    'H.264': {'encoder': 'libx264', 'options': ['-preset', 'medium', '-threads', '4']},
    'MPEG-2': {'encoder': 'mpeg2video', 'options': ['-threads', '4']},
}
RESOLUTIONS = [(4096,2160),(2560,1440),(1920,1080),(1280,720),(854,480)]
BITRATE_RESOLUTIONS = [(4096,2160),(1920,1080),(1280,720)]
MULTIPLIERS = [3.0,1.0,0.5,0.25,0.05]


def resolution_label(size):return f'{int(size[0])}x{int(size[1])}'


def _checked_tools(ffmpeg='ffmpeg', ffprobe='ffprobe'):
    if not (shutil.which(str(ffmpeg)) or Path(ffmpeg).is_file()):
        raise FileNotFoundError(f'FFmpeg не найден: {ffmpeg}. Установите FFmpeg и задайте полный путь либо добавьте его в PATH.')
    if not (shutil.which(str(ffprobe)) or Path(ffprobe).is_file()):
        raise FileNotFoundError(f'ffprobe не найден: {ffprobe}. Укажите путь к ffprobe.')
    return str(ffmpeg),str(ffprobe)


def run_command(args, log_file=None, cancel=lambda:False, progress=lambda s:None, cwd=None):
    """Execute FFmpeg safely without a shell; support interruption and diagnostics.

    Use a temporary output file instead of PIPE so verbose FFmpeg errors cannot
    fill an OS pipe and deadlock the worker while the GUI waits.
    """
    if cancel():raise InterruptedError('Операция отменена')
    start=time.perf_counter()
    args=[str(v) for v in args]
    if log_file:
        log_file=Path(log_file).resolve();io.ensure(log_file.parent)
    prefix=['Команда: '+subprocess.list2cmdline(args),'']
    proc=None;error=None;output=''
    with tempfile.TemporaryFile(mode='w+b') as buffer:
        try:
            proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=buffer,
                 stderr=subprocess.STDOUT,cwd=str(cwd) if cwd else None,
                 creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
            while proc.poll() is None:
                if cancel():
                    proc.terminate()
                    try:proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
                    raise InterruptedError('Операция отменена пользователем; частичный файл не является результатом')
                time.sleep(.10)
            buffer.seek(0)
            output=buffer.read().decode('utf-8',errors='replace')
            if proc.returncode!=0:
                raise RuntimeError(f'FFmpeg завершился с кодом {proc.returncode}:\n{output[-2200:]}')
            return {'seconds':time.perf_counter()-start,'output':output}
        except Exception as exc:
            error=exc
            raise
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill();proc.wait()
            if not output:
                buffer.seek(0)
                output=buffer.read().decode('utf-8',errors='replace')
            if log_file:
                prefix += [output, f'Код возврата: {proc.returncode if proc else "не запущен"}',
                           f'Время выполнения: {time.perf_counter()-start:.4f} с']
                if error is not None:prefix.append(f'ОШИБКА: {error}')
                io.write_text(log_file,'\n'.join(prefix)+'\n')


def probe(path, ffprobe='ffprobe'):
    args=[str(ffprobe),'-v','error','-select_streams','v:0',
          '-show_entries','stream=codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,bit_rate,duration:format=duration,size,bit_rate',
          '-of','json',str(path)]
    proc=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=40)
    if proc.returncode!=0:raise RuntimeError(f'ffprobe: {proc.stderr.strip()}')
    data=json.loads(proc.stdout)
    if not data.get('streams'):raise ValueError(f'Не найден видеопоток: {path}')
    stream=data['streams'][0];fmt=data.get('format',{})
    def number(x):
        try:return float(x)
        except (ValueError,TypeError):return None
    duration=number(stream.get('duration')) or number(fmt.get('duration'))
    fps_text=stream.get('avg_frame_rate') or stream.get('r_frame_rate') or '0/1'
    try:
        n,d=map(float,fps_text.split('/'));fps=n/d if d else None
    except (ValueError,ZeroDivisionError):fps=None
    frames=stream.get('nb_frames')
    try:
        frames=int(frames)
        frame_source='ffprobe.nb_frames'
    except (TypeError,ValueError):
        frames=int(round(fps*duration)) if fps and duration else None
        frame_source='оценка по fps × duration' if frames is not None else 'неизвестно'
    # Битрейт контейнера не выдаётся за точный битрейт видеопотока.
    rate=number(stream.get('bit_rate'))
    bitrate_source='ffprobe.stream.bit_rate' if rate else 'неизвестно'
    if not rate and duration:
        size=number(fmt.get('size'))
        rate=8*size/duration if size else number(fmt.get('bit_rate'))
        if rate:bitrate_source='оценка по размеру и длительности контейнера'
    return {'codec':stream.get('codec_name',''), 'width':int(stream.get('width',0)),
            'height':int(stream.get('height',0)),'pix_fmt':stream.get('pix_fmt',''),
            'duration':duration, 'fps':fps,'frames':frames,'bitrate_bps':rate,
            'frames_source':frame_source,'bitrate_source':bitrate_source,
            'format_size':number(fmt.get('size'))}


def available_codecs(ffmpeg='ffmpeg'):
    proc=subprocess.run([str(ffmpeg),'-hide_banner','-encoders'],capture_output=True,text=True,
                        encoding='utf-8',errors='replace',timeout=40)
    if proc.returncode!=0:raise RuntimeError(proc.stderr[-1600:])
    names=set(re.findall(r'^\s*[A-Z\.]{6}\s+(\S+)',proc.stdout,re.MULTILINE))
    # fallback: inspect presence in encoder-description rows
    return {name:bool(re.search(r'^\s*[A-Z\.]{6}\s+'+re.escape(c['encoder'])+r'\b',proc.stdout,re.M))
            for name,c in CODECS.items()}


def _codec_args(name, bitrate=None):
    if name not in CODECS:raise ValueError(f'Неизвестный кодек: {name}')
    cfg=CODECS[name]
    result=['-c:v',cfg['encoder'],*cfg['options'],'-pix_fmt','yuv420p']
    if bitrate is not None:
        bitrate=int(round(float(bitrate)))
        if bitrate<1000:raise ValueError('Битрейт ниже 1000 бит/с')
        result+=['-b:v',str(bitrate)]
    return result


def _common(config):
    return _checked_tools(config.get('ffmpeg','ffmpeg'),config.get('ffprobe','ffprobe'))


def _validate_source(path, ffprobe, config):
    if not path or not Path(path).is_file():raise FileNotFoundError('Выберите исходный видеофайл 4K')
    data=probe(path,ffprobe)
    if not config.get('allow_small_source',False) and (data['width']<3840 or data['height']<2160):
        raise ValueError(f'По заданию необходим 4K-исходник; выбран файл {data["width"]}x{data["height"]}.')
    return data


def _encode(ffmpeg, source, target, codec, bitrate, logs, cancel):
    io.ensure(Path(target).parent)
    cmd=[ffmpeg,'-y','-nostdin','-hide_banner','-nostats','-loglevel','warning',
         '-i',source,'-map','0:v:0','-an','-sn','-dn',*_codec_args(codec,bitrate),str(target)]
    try:result=run_command(cmd,logs,cancel)
    except Exception:
        Path(target).unlink(missing_ok=True)
        raise
    return result


def _reference(ffmpeg,source,target,size,log,cancel,limit_frames=0):
    io.ensure(Path(target).parent)
    w,h=size
    filt=(f'scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic,'
          f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p')
    cmd=[ffmpeg,'-y','-nostdin','-hide_banner','-nostats','-loglevel','warning',
         '-i',str(source),'-map','0:v:0','-an','-sn','-dn','-vf',filt,
         '-c:v','ffv1','-level','3']
    if limit_frames:cmd+=['-frames:v',str(limit_frames)]
    cmd.append(str(target))
    try:run_command(cmd,log,cancel)
    except Exception:Path(target).unlink(missing_ok=True);raise


def _measure(ffmpeg,encoded,reference,logs,name,cancel):
    result={}
    # PSNR/SSIM logs have single-line summaries; per-frame data are stored separately.
    for metric in ('psnr','ssim'):
        logfile=logs/f'{name}_{metric}.txt'
        io.ensure(logs)
        statfile=logs/f'{name}_{metric}_покадрово.log'
        # Relative stats filename + cwd avoids the Windows C: filtergraph escaping trap.
        filt=f'[0:v:0][1:v:0]{metric}=stats_file={statfile.name}'
        out=run_command([ffmpeg,'-nostdin','-hide_banner','-nostats','-loglevel','info',
                         '-i',str(encoded),'-i',str(reference),'-filter_complex',filt,
                         '-an','-f','null','-'],logfile,cancel,cwd=logs)['output']
        pattern=r'PSNR [^\n]*average:([0-9.eE+-]+|inf)' if metric=='psnr' else r'SSIM [^\n]*All:([0-9.eE+-]+|inf)'
        matches=re.findall(pattern,out,re.IGNORECASE)
        if not matches:raise RuntimeError(f'FFmpeg не выдал итоговую метрику {metric}: {out[-900:]}')
        result[metric]=float(matches[-1])
    return result


def _first_frame(ffmpeg,video,path,cancel):
    run_command([ffmpeg,'-y','-nostdin','-hide_banner','-nostats','-loglevel','error',
                 '-i',str(video),'-map','0:v:0','-frames:v','1','-update','1',str(path)],
                cancel=cancel)
    return io.read_image(path)


def _preview(ffmpeg,ref,encoded,root,tag,cancel):
    root=io.ensure(root)
    original=_first_frame(ffmpeg,ref,root/(tag+'_эталон.png'),cancel)
    after=_first_frame(ffmpeg,encoded,root/(tag+'_кодек.png'),cancel)
    if original.shape!=after.shape:raise ValueError('Кадры эталона и закодированного файла имеют разные размеры')
    diff=np.abs(original.astype(np.int16)-after.astype(np.int16))
    visual=np.clip(diff*4,0,255).astype(np.uint8)
    panel=io.image_panel(root/(tag+'_сравнение.png'),
             [('Эталон',original),('После кодирования',after),('Разность ×4',visual)],cols=3,
             title=f'FFmpeg: {tag}')
    return {'images':{'Эталон':original,'После кодирования':after,'Разность ×4':visual,
                      'Объединённое сравнение':io.read_image(panel)},'preview':str(panel)}


def _graph_results(root,rows_res,rows_rate,rows_speed):
    graph=io.ensure(root/'графики')
    from collections import defaultdict
    for metric in ('PSNR_дБ','SSIM'):
        groups={}
        for c in CODECS:
            rr=[r for r in rows_res if r['кодек']==c and isinstance(r.get(metric),float)]
            if rr:
                rr.sort(key=lambda r:r['пикселей'])
                groups[c]=([r['пикселей'] for r in rr],[r[metric] for r in rr])
        io.plot_series(graph/f'FFmpeg_разрешение_{metric}.png',groups,
                       f'{metric}: зависимость от разрешения','Число пикселей в кадре',metric)
        for size in sorted({r['разрешение'] for r in rows_rate}):
            groups={}
            for c in CODECS:
                rr=[r for r in rows_rate if r['разрешение']==size and r['кодек']==c
                    and isinstance(r.get(metric),float) and r.get('фактический_битрейт_бит_с')]
                rr.sort(key=lambda r:r['фактический_битрейт_бит_с'])
                if rr:groups[c]=([r['фактический_битрейт_бит_с']/1e6 for r in rr],[r[metric] for r in rr])
            if groups:io.plot_series(graph/f'FFmpeg_битрейт_{size}_{metric}.png',groups,
                      f'{metric} от фактического битрейта — {size}','Битрейт, Мбит/с',metric)
    for field,title in [('скорость_кадров_с','Абсолютная скорость'),('относительная_скорость','Относительная скорость')]:
        groups={}
        for c in CODECS:
            rr=[r for r in rows_speed if r['кодек']==c and isinstance(r.get(field),float)]
            rr.sort(key=lambda r:r['пикселей'])
            if rr:groups[c]=([r['пикселей'] for r in rr],[r[field] for r in rr])
        io.plot_series(graph/f'FFmpeg_{field}.png',groups,title,'Число пикселей в кадре',
                       'кадр/с' if field=='скорость_кадров_с' else 'H.264 / 1920×1080 = 1')
    # Two aligned axes: same ratios multiply by global reference value.
    if rows_speed:
        io.plot_dual_speed(graph/'FFmpeg_скорость_две_шкалы.png',rows_speed)


def _config(config,require_source=True):
    ffmpeg,ffprobe=_common(config)
    source=Path(config.get('source') or '').expanduser().resolve()
    if require_source:_validate_source(source,ffprobe,config)
    requested=config.get('codecs',list(CODECS))
    codecs=list(dict.fromkeys(requested))
    if not codecs:raise ValueError('Выберите хотя бы один видеокодек')
    available=available_codecs(ffmpeg)
    missing=[c for c in codecs if not available.get(c)]
    if missing:raise RuntimeError('В текущей сборке FFmpeg отсутствуют кодировщики: '+', '.join(missing))
    resolutions=[tuple(map(int,v)) for v in config.get('resolutions',RESOLUTIONS)]
    if len(resolutions)<1 or any(w<16 or h<16 or w%2 or h%2 for w,h in resolutions):
        raise ValueError('Разрешения должны быть положительными, чётными и не меньше 16×16')
    if len(set(resolutions))!=len(resolutions):raise ValueError('Разрешения не должны повторяться')
    return ffmpeg,ffprobe,source,codecs,resolutions


def prepare(config,progress=lambda s:None,cancel=lambda:False):
    ffmpeg,ffprobe,source,codecs,resolutions=_config(config)
    root=io.ensure(Path(config.get('output') or io.result_dir('FFmpeg')).expanduser().resolve()/'эталоны')
    last=None
    for size in resolutions:
        key=resolution_label(size);progress('Эталон: '+key)
        target=root/f'эталон_{key}.mkv'
        _reference(ffmpeg,source,target,size,root/f'{key}_команда.txt',cancel,int(config.get('limit_frames',0)))
        last=target
    if last is None:raise ValueError('Нет разрешений')
    raw=_first_frame(ffmpeg,last,root/'эталон_кадр.png',cancel)
    return {'folder':str(root),'images':{'Подготовленный эталон':raw},'metrics':{'эталонов':len(resolutions)}}


def single(config,progress=lambda s:None,cancel=lambda:False):
    ffmpeg,ffprobe,source,codecs,resolutions=_config(config)
    codec=config.get('codec',codecs[0]);size=tuple(map(int,config.get('single_resolution',resolutions[0])))
    if codec not in codecs:raise ValueError('Выбранный кодек не включён в список')
    bitrate=int(config.get('bitrate_bps',8_000_000));key=resolution_label(size)
    root=io.ensure(Path(config.get('output') or io.result_dir('FFmpeg')).expanduser().resolve()/'одиночные')
    ref=root/f'эталон_{key}.mkv'
    progress(f'Бикубический эталон {key}')
    _reference(ffmpeg,source,ref,size,root/f'эталон_{key}_создание.txt',cancel,int(config.get('limit_frames',0)))
    out=root/f'{codec.replace(".","").replace("-","")}_{key}_{bitrate}.mkv'
    progress(f'Кодирование: {codec}, {key}, {bitrate} бит/с')
    elapsed=_encode(ffmpeg,ref,out,codec,bitrate,root/'логи'/'кодирование.txt',cancel)['seconds']
    metrics=_measure(ffmpeg,out,ref,root/'логи','одиночный',cancel)
    info=probe(out,ffprobe)
    metrics.update({'кодек':codec,'разрешение':key,'заданный_битрейт_бит_с':bitrate,
                    'фактический_битрейт_бит_с':info['bitrate_bps'],
                    'время_кодирования_с':elapsed,'скорость_кадров_с':info['frames']/elapsed if info['frames'] else None})
    graphics=_preview(ffmpeg,ref,out,root/'сравнение','одиночный',cancel)
    io.write_csv(root/'измерения.csv',[metrics])
    io.write_text(root/'результаты_одиночного.txt','\n'.join(f'{k}: {io.safe_float(v)}' for k,v in metrics.items()))
    return {**graphics,'folder':str(root),'metrics':metrics,'video':str(out)}


def run_all(config,progress=lambda s:None,cancel=lambda:False):
    ffmpeg,ffprobe,source,codecs,resolutions=_config(config)
    root=io.ensure(Path(config.get('output') or io.result_dir('FFmpeg')).expanduser().resolve()/'полный отчет')
    report=io.Reporter(0,root,'Лабораторная работа — сравнение AV1 / H.265 / H.264 / MPEG-2 средствами FFmpeg')
    info=_validate_source(source,ffprobe,config)
    report.section('ИСХОДНЫЕ УСЛОВИЯ')
    report.say('Файл: '+str(source))
    report.say('Исходное видео (ffprobe): '+json.dumps(info,ensure_ascii=False))
    version=subprocess.run([ffmpeg,'-version'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30).stdout.splitlines()[0]
    report.say('Версия: '+version)
    report.say('Машина: '+json.dumps({'platform':platform.platform(),'processor':platform.processor(),
        'cpu_count':os.cpu_count()},ensure_ascii=False))
    report.say('Кодеки: '+', '.join(codecs))
    report.say('Бикубическая интерполяция scale=...:flags=bicubic с сохранением пропорций и pad; кодирование эталона — FFV1 lossless.')
    report.say('PSNR/SSIM считаются между закодированным файлом и эталоном того ЖЕ разрешения.')
    report.say('Значения по умолчанию определяются отдельным запуском без параметра -b:v; фиксируются фактические битрейты.')
    report.say('Оценку субъективного качества наблюдатель заполняет самостоятельно.')
    bitrate=int(config.get('bitrate_bps',8_000_000))
    multipliers=[float(v) for v in config.get('multipliers',MULTIPLIERS)]
    bitrate_res=[tuple(map(int,x)) for x in config.get('bitrate_resolutions',BITRATE_RESOLUTIONS)]
    bitrate_res=[s for s in bitrate_res if s in resolutions]
    if not bitrate_res:raise ValueError('Нет разрешений для исследования битрейта')
    report.say(f'Задание 1: общий целевой битрейт {bitrate} бит/с; разрешения {resolutions}.')
    report.say(f'Задание 2: разрешения {bitrate_res}; множители {multipliers}.')
    io.write_json(root/'условия_эксперимента.json',{'source':str(source),'source_info':info,'ffmpeg':version,
        'codecs':codecs,'resolutions':resolutions,'bitrate_resolutions':bitrate_res,'multipliers':multipliers,
        'bitrate_task1':bitrate,'encoder_options':{c:CODECS[c] for c in codecs}})
    # Generate uncompressed-reference-equivalent, in a lossless codec and identical pixel format.
    refs={}
    report.section('ПОДГОТОВКА ЭТАЛОНОВ')
    for size in resolutions:
        if cancel():raise InterruptedError('FFmpeg: прервано')
        key=resolution_label(size);progress('Эталон '+key)
        target=root/'эталоны'/f'эталон_{key}.mkv'
        _reference(ffmpeg,source,target,size,root/'логи'/f'масштабирование_{key}.txt',cancel,int(config.get('limit_frames',0)))
        refs[size]=target
        report.say(f'{key}: {target}; ffprobe: '+json.dumps(probe(target,ffprobe),ensure_ascii=False))
    rows_res=[];rows_speed=[];preview=None;lastvideo=None
    report.section('ЗАДАНИЕ 1. КАЧЕСТВО ОТ РАЗРЕШЕНИЯ + ЗАДАНИЕ 3. СКОРОСТЬ КОДИРОВАНИЯ')
    for codec in codecs:
        for size in resolutions:
            if cancel():raise InterruptedError('FFmpeg: прервано')
            key=resolution_label(size);tag=codec.replace('.','').replace('-','')+'_'+key
            progress(f'Кодирование {codec} / {key}, битрейт {bitrate}')
            out=root/'01_разрешение'/f'{tag}.mkv'
            row={'кодек':codec,'разрешение':key,'пикселей':size[0]*size[1],
                 'целевой_битрейт_бит_с':bitrate,'фактический_битрейт_бит_с':None,'источник_битрейта':'',
                 'PSNR_дБ':None,'SSIM':None,'оценка_качества':'','оценка_искажений':'','статус':'ОШИБКА'}
            try:
                elapsed=_encode(ffmpeg,refs[size],out,codec,bitrate,root/'логи'/(tag+'_кодирование.txt'),cancel)['seconds']
                actual=probe(out,ffprobe)
                metrics=_measure(ffmpeg,out,refs[size],root/'логи',tag,cancel)
                row.update({'фактический_битрейт_бит_с':actual['bitrate_bps'],
                            'источник_битрейта':actual['bitrate_source'],
                            'PSNR_дБ':metrics['psnr'],'SSIM':metrics['ssim'],'статус':'OK'})
                frames=actual['frames'] or probe(refs[size],ffprobe)['frames']
                speed=frames/elapsed if frames and elapsed else None
                rows_speed.append({'кодек':codec,'разрешение':key,'пикселей':size[0]*size[1],
                    'число_кадров':frames,'способ_подсчёта_кадров':actual['frames_source'],
                    'время_с':elapsed,'скорость_кадров_с':speed,
                    'относительная_скорость':None,'статус':'OK'})
                if preview is None or (codec=='H.264' and size==(1920,1080)):
                    preview=_preview(ffmpeg,refs[size],out,root/'сравнение',tag,cancel)
                lastvideo=out
                progress(f'  → PSNR {metrics["psnr"]:.3f} дБ; SSIM {metrics["ssim"]:.5f}; {speed:.2f} кадр/с')
            except InterruptedError:raise
            except Exception as e:
                report.say(f'ОШИБКА {tag}: {e}')
                progress(f'ПРОПУСК {tag}: {str(e)[:150]}')
                rows_speed.append({'кодек':codec,'разрешение':key,'пикселей':size[0]*size[1],
                    'число_кадров':None,'время_с':None,'скорость_кадров_с':None,
                    'относительная_скорость':None,'статус':'ОШИБКА: '+str(e)[:180]})
            rows_res.append(row)
    base=next((r['скорость_кадров_с'] for r in rows_speed
               if r['кодек']=='H.264' and r['разрешение']=='1920x1080' and r['скорость_кадров_с']),None)
    if base:
        for r in rows_speed:
            if r['скорость_кадров_с']:
                r['относительная_скорость']=r['скорость_кадров_с']/base
    else:report.say('ВНИМАНИЕ: базовая точка H.264 1920×1080 отсутствует. Относительная скорость не рассчитана.')
    report.table('FFmpeg_01_качество_разрешение',rows_res,title='Задание 1 — все разрешения и кодеки')
    report.table('FFmpeg_03_скорость',rows_speed,title='Задание 3 — скорость в абсолютных и относительных единицах')
    report.section('ЗАДАНИЕ 2. КАЧЕСТВО ОТ ФАКТИЧЕСКОГО БИТРЕЙТА')
    rows_rate=[]
    for codec in codecs:
        for size in bitrate_res:
            if cancel():raise InterruptedError('FFmpeg: прервано')
            key=resolution_label(size);tag=codec.replace('.','').replace('-','')+'_'+key
            default=root/'02_битрейт'/f'{tag}_default.mkv'
            progress(f'Базовый битрейт {codec} / {key} (режим по умолчанию)')
            try:
                _encode(ffmpeg,refs[size],default,codec,None,root/'логи'/(tag+'_default_кодирование.txt'),cancel)
                b0=probe(default,ffprobe)['bitrate_bps']
                if not b0 or b0<1000:raise ValueError(f'Не удалось получить достоверный базовый битрейт: {b0}')
                report.say(f'{tag}: R0 (битрейт режима по умолчанию) = {b0:.0f} бит/с')
            except InterruptedError:raise
            except Exception as e:
                report.say('ОШИБКА расчёта режима по умолчанию '+tag+': '+str(e))
                progress('ОШИБКА R0 '+tag)
                for k in multipliers:
                    rows_rate.append({'кодек':codec,'разрешение':key,'множитель':k,'R0_бит_с':None,
                      'целевой_битрейт_бит_с':None,'фактический_битрейт_бит_с':None,
                      'PSNR_дБ':None,'SSIM':None,'оценка_качества':'','оценка_искажений':'','статус':'Нет R0'})
                continue
            for k in multipliers:
                if cancel():raise InterruptedError('FFmpeg: прервано')
                target_bps=int(round(b0*k))
                output=default if abs(k-1)<1e-9 else root/'02_битрейт'/f'{tag}_x{str(k).replace(".","p")}.mkv'
                row={'кодек':codec,'разрешение':key,'множитель':k,'R0_бит_с':b0,
                     'целевой_битрейт_бит_с':b0 if output==default else target_bps,
                     'фактический_битрейт_бит_с':None,'PSNR_дБ':None,'SSIM':None,'оценка_качества':'','оценка_искажений':'','статус':'ОШИБКА'}
                try:
                    progress(f'Битрейт {codec} / {key} / ×{k:g}')
                    if output!=default:
                        _encode(ffmpeg,refs[size],output,codec,target_bps,
                          root/'логи'/(tag+f'_x{k:g}_кодирование.txt'),cancel)
                    actual=probe(output,ffprobe)
                    metrics=_measure(ffmpeg,output,refs[size],root/'логи',tag+f'_x{k:g}',cancel)
                    row.update({'фактический_битрейт_бит_с':actual['bitrate_bps'],
                            'источник_битрейта':actual['bitrate_source'],
                        'PSNR_дБ':metrics['psnr'],'SSIM':metrics['ssim'],'статус':'OK'})
                    lastvideo=output
                except InterruptedError:raise
                except Exception as e:
                    report.say(f'ОШИБКА {tag} ×{k:g}: {e}')
                    progress('ОШИБКА '+tag+f' ×{k:g}')
                rows_rate.append(row)
    report.table('FFmpeg_02_качество_битрейт',rows_rate,title='Задание 2 — базовые и относительные битрейты')
    _graph_results(root,rows_res,rows_rate,rows_speed)
    report.section('АНАЛИЗ И ПОДГОТОВКА ГРУППОВОГО СРАВНЕНИЯ')
    report.say(f'Успешных измерений задания 1: {sum(r["статус"]=="OK" for r in rows_res)}/{len(rows_res)}.')
    report.say(f'Успешных измерений задания 2: {sum(r["статус"]=="OK" for r in rows_rate)}/{len(rows_rate)}.')
    report.say('Для оценки качества при фиксированном разрешении используйте PSNR/SSIM в паре с эталоном этого разрешения. '
               'Качество отображения разных разрешений на одном экране требует отдельной субъективной оценки детализации.')
    report.say('Субъективные баллы в CSV намеренно пустые — заполните их по результатам собственного просмотра.')
    report.say('На компьютерах других участников группы результаты скорости надо сравнивать только с указанием конфигураций.')
    group_template=[{'участник':'','процессор':'','ОЗУ':'','версия_FFmpeg':'','исходник':'',
        'условия':'','скорость_H264_FHD':'','PSNR_H264_FHD':''}]
    io.write_csv(root/'таблицы'/'FFmpeg_групповое_сравнение_шаблон.csv',group_template)
    report.finish({'source':str(source),'codecs':codecs,'resolution_count':len(resolutions),
                   'rate_resolution_count':len(bitrate_res),'multipliers':multipliers,
                   'base_fps':base,'actual_video':str(lastvideo) if lastvideo else None})
    if preview is None:
        raise RuntimeError('Нет ни одного успешного кодирования. Откройте журналы в папке «логи».')
    progress('Полный протокол FFmpeg: '+str(root))
    return {'folder':str(root),'preview':preview['preview'],'images':preview['images'],
            'video':str(lastvideo),'metrics':{'задача1':len(rows_res),'задача2':len(rows_rate),
                          'успешных_1':sum(r['статус']=='OK' for r in rows_res),
                          'успешных_2':sum(r['статус']=='OK' for r in rows_rate)}}
