"""Лабораторная Audacity: реальные цифровые эксперименты с ресэмплингом и аудиокодированием.

Вычисления не заменяют субъективное прослушивание и не подтверждают ГОСТ автоматически.
"""
from __future__ import annotations
import math
import subprocess
from subprocess import TimeoutExpired
import shutil
from pathlib import Path
from datetime import datetime
from fractions import Fraction
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, correlate, correlation_lags, welch
from . import external_ops as io
from . import math_utils as m

SAMPLE_RATES=(96000,44100,48000,32000,44100)
BITRATES=(320,160,80,40,20)
ENCODERS={'MP3':('libmp3lame','.mp3'),'AAC':('aac','.m4a'),'Vorbis':('libvorbis','.ogg'),'AC3':('ac3','.ac3')}


resample=m.resample_audio


def marker(samples,sr,tone_hz=1000,amplitude=.25):
    lead=np.zeros((round(2*sr),samples.shape[1]),dtype=np.float64)
    start=round(.5*sr);n=round(sr)
    lead[start:start+n,:]=amplitude*np.sin(2*np.pi*tone_hz*np.arange(n)/sr)[:,None]
    return np.concatenate((lead,np.asarray(samples,dtype=np.float64)),axis=0)


def noise(sr,seconds,seed):
    rng=np.random.default_rng(seed)
    return rng.uniform(-.25,.25,size=(round(sr*seconds),1))


def open_music(path,seconds):
    data,sr,subtype=io.read_audio_lossless(path,max_seconds=seconds)
    if len(data)<round(sr*.5):raise ValueError('Запись слишком короткая')
    return data,sr,subtype

save_wav=io.write_audio_wav
rms=m.audio_rms
levels=m.audio_difference_metrics


def spectrum(path,signals,sr,title):
    from .external_ops import plt
    fig,ax=plt.subplots(figsize=(10,5))
    for label,a,rate in signals:
        v=np.mean(a,axis=1); f,P=welch(v,rate,nperseg=min(16384,len(v)),scaling='density')
        ax.plot(f,10*np.log10(np.maximum(P,1e-17)),label=label,linewidth=1)
    ax.set(xlabel='Частота, Гц',ylabel='Спектральная плотность, дБ/Гц',title=title)
    ax.grid(alpha=.3);ax.legend(fontsize=8);ax.set_xlim(left=0,right=48000)
    fig.tight_layout();io.ensure(Path(path).parent);fig.savefig(path,dpi=160);plt.close(fig)
    return path


def waveform(path,original,modified,difference,sr,title):
    from .external_ops import plt
    fig,axes=plt.subplots(3,1,figsize=(11,6.5),sharex=True)
    for ax,(label,a) in zip(axes,[('Эталон',original),('Обработано',modified),('Разность',difference)]):
        lo=int(.48*sr);hi=min(int(.54*sr),len(a))
        vals=np.mean(a[lo:hi],axis=1)
        ax.plot(np.arange(lo,hi)/sr,vals,lw=.7);ax.set_ylabel(label);ax.grid(alpha=.2)
    axes[-1].set_xlabel('Время, с');fig.suptitle(title);fig.tight_layout()
    io.ensure(Path(path).parent);fig.savefig(path,dpi=160);plt.close(fig)
    return path


def align_with_marker(reference,decoded,rate,max_delay_ms=120):
    """Выравнивание по *огибающей* контрольного тона, затем точная фаза.

    Прежний поиск только по 1000-Гц синусу мог выбрать соседний максимум
    корреляции (±один период), что давало ложное ухудшение SNR музыки.
    Огибающая с onset/offset позволяет отличить эти периоды.
    """
    from scipy.ndimage import uniform_filter1d
    ref=np.asarray(reference,dtype=np.float64)
    dec=np.asarray(decoded,dtype=np.float64)
    if ref.ndim!=2 or dec.ndim!=2 or ref.shape[1]!=dec.shape[1]:
        raise ValueError('Сигналы должны иметь одинаковое число аудиоканалов')
    a=np.mean(ref,axis=1);b=np.mean(dec,axis=1)
    max_shift=min(round(max_delay_ms*rate/1000),len(a)//8)
    lo=int(.35*rate);hi=min(int(1.75*rate),len(a),len(b))
    if hi-lo<50:raise ValueError('Недостаточно данных контрольного тона')
    start=max(0,lo-max_shift);end=min(len(b),hi+max_shift)
    # 5-мс RMS огибающая: меньше чувствительна к фазе несущей, но сохраняет границы метки.
    win=max(5,round(rate*.005))
    aa=uniform_filter1d(a[lo:hi]**2,size=win,mode='constant')
    bb=uniform_filter1d(b[start:end]**2,size=win,mode='constant')
    if np.max(aa)<1e-8 or np.max(bb)<1e-8:
        raise ValueError('Контрольный тон 0,5–1,5 с не обнаружен')
    corr=correlate(bb,aa,mode='full',method='fft')
    shifts=correlation_lags(len(bb),len(aa),mode='full')+start-lo
    valid=np.abs(shifts)<=max_shift
    if not np.any(valid):raise ValueError('Нет сдвигов в разрешённом окне')
    coarse=int(shifts[valid][np.argmax(corr[valid])])
    # До 0,5 мс поиска по исходному сигналу для субмиллисекундной точности.
    radius=max(1,round(rate*.0005))
    fine_shifts=np.arange(max(-max_shift,coarse-radius),min(max_shift,coarse+radius)+1,dtype=int)
    scores=[]
    reference_piece=a[lo:hi]
    for shift in fine_shifts:
        p=lo+shift;q=hi+shift
        if p<0 or q>len(b):scores.append(float('-inf'));continue
        scores.append(float(np.dot(reference_piece,b[p:q])))
    lag=int(fine_shifts[int(np.argmax(scores))])
    if abs(lag)>max_shift:raise ValueError('Сдвиг контрольного тона вне допустимого предела')
    if lag>=0:shifted=dec[lag:]
    else:shifted=np.pad(dec,((-lag,0),(0,0)))
    if len(shifted)<len(ref):shifted=np.pad(shifted,((0,len(ref)-len(shifted)),(0,0)))
    return shifted[:len(ref)],lag


def _run_ffmpeg(args,cancel=None):
    if cancel and cancel():raise InterruptedError('Остановлено')
    process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                             text=True,encoding='utf-8',errors='replace')
    try:
        while True:
            if cancel and cancel():
                process.kill();process.communicate()
                raise InterruptedError('Остановлено: FFmpeg-процесс прерван')
            try:
                stdout,stderr=process.communicate(timeout=.25)
                break
            except TimeoutExpired:
                continue
    except BaseException:
        if process.poll() is None:
            process.kill();process.communicate()
        raise
    if process.returncode:raise RuntimeError((stderr or stdout)[-1600:])
    return stderr


def probe_encoded_audio(path, ffmpeg='ffmpeg'):
    """Метаданные именно аудиопотока, а не оценка по объёму контейнера.

    При отсутствии ffprobe не подменять реальное измерение расчётной оценкой.
    """
    import json
    from pathlib import Path
    ffprobe=str(Path(ffmpeg).with_name('ffprobe.exe' if Path(ffmpeg).suffix.lower()=='.exe' else 'ffprobe')) if Path(ffmpeg).is_file() else 'ffprobe'
    if not (shutil.which(ffprobe) or Path(ffprobe).is_file()):
        return {'bitrate_kbps':None,'sample_rate':None,'channels':None,'source':'ffprobe недоступен'}
    proc=subprocess.run([ffprobe,'-v','error','-select_streams','a:0',
        '-show_entries','stream=bit_rate,sample_rate,channels,codec_name',
        '-of','json',str(path)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        text=True,encoding='utf-8',errors='replace',timeout=30)
    if proc.returncode:
        return {'bitrate_kbps':None,'sample_rate':None,'channels':None,
                'source':f'ffprobe error: {proc.stderr[-160:]}'}
    streams=json.loads(proc.stdout).get('streams',[])
    if not streams:return {'bitrate_kbps':None,'sample_rate':None,'channels':None,'source':'no audio stream'}
    st=streams[0]
    def integer(key):
        try:return int(st[key])
        except (TypeError,ValueError,KeyError):return None
    rate=integer('bit_rate')
    return {'bitrate_kbps':rate/1000 if rate is not None else None,
            'sample_rate':integer('sample_rate'),'channels':integer('channels'),
            'codec':st.get('codec_name'),'source':'ffprobe stream'}


def _decode(path,rate,channels,ffmpeg):
    """Decode compressed audio to aligned uncompressed PCM for quantification."""
    args=[ffmpeg,'-hide_banner','-loglevel','error','-i',str(path),'-vn','-ac',str(channels),'-ar',str(rate),'-f','f32le','-acodec','pcm_f32le','pipe:1']
    proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if proc.returncode:raise RuntimeError(proc.stderr.decode('utf-8','replace')[-1200:])
    raw=np.frombuffer(proc.stdout,dtype='<f4')
    return raw[:len(raw)//channels*channels].reshape(-1,channels).astype(np.float64)


def _context(config,full):
    return io.ensure(Path(config.get('output') or io.result_dir('Audacity'))/('полный отчет' if full else 'одиночные'))


def _inputs(config,progress):
    seconds=float(config.get('duration',12))
    if seconds<=0 or seconds>180:raise ValueError('Длительность должна быть в диапазоне 0–180 с')
    inputs={}
    if config.get('music'):
        music,sr,subtype=open_music(config['music'],seconds)
        inputs['Музыка']=(music,sr,subtype)
        progress(f'Музыка: {sr} Гц, {music.shape[1]} каналов, источник {subtype}')
    if config.get('use_noise',True):
        inputs['Белый_шум']=(noise(96000,seconds,int(config.get('seed',42))),96000,'generated uniform white')
        progress('Создан белый шум с сохранённым seed')
    if not inputs:raise ValueError('Укажите музыкальный WAV/FLAC и/или включите белый шум')
    return inputs


def run_experiment(config,progress=lambda s:None,cancel=lambda:False):
    mode=config.get('mode','all');full=bool(config.get('full',False))
    root=_context(config,full)
    inputs=_inputs(config,progress)
    rows_res=[];rows_codec=[];plots=[];errors=[];inputs_metadata=[]
    preview={};protocol=['ЛАБОРАТОРНАЯ: ВЛИЯНИЕ ПЕРЕДИСКРЕТИЗАЦИИ И СЖАТИЯ НА ЗВУК',
                      f'Дата: {datetime.now().isoformat(timespec="seconds")}',
                      'Модель Python + scipy.signal.resample_poly; при сжатии используется внешний FFmpeg.',
                      'Цифровые SNR и RMS не заменяют прослушивание и не доказывают соответствие ГОСТ Р 52742-2007.',
                      'Сравнение: прямой эталон 44,1 кГц против каскадной передискретизации.',
                      'Контрольная метка: тон 1 кГц, 0,5–1,5 с; музыка начинается на 2,0 с.', '']
    for label,(signal,sr,source_type) in inputs.items():
        if cancel():raise InterruptedError('Остановлено')
        inputs_metadata.append({'сигнал':label,'исходная_частота':sr,'каналы':signal.shape[1],
                                'отсчётов':len(signal),'тип':source_type})
        clip=marker(signal,sr,int(config.get('tone',1000)),float(config.get('tone_amp',.25)))
        sound_dir=io.ensure(root/label)
        save_wav(sound_dir/'исходное_с_маркером.wav',clip,sr)
        protocol.append(f'Сигнал: {label}; частота: {sr} Гц; число каналов: {signal.shape[1]}')
        if mode in ('all','resample'):
            current=resample(clip,sr,96000)
            save_wav(sound_dir/'resample_00_96000.wav',current,96000)
            recorded=[('96 кГц',current,96000)]
            for idx,to_rate in enumerate(SAMPLE_RATES[1:],1):
                prev_rate=SAMPLE_RATES[idx-1]
                current=resample(current,prev_rate,to_rate)
                save_wav(sound_dir/f'resample_{idx:02d}_{to_rate}.wav',current,to_rate)
                recorded.append((f'{to_rate} Гц (шаг {idx})',current,to_rate))
                progress(f'{label}: {prev_rate} → {to_rate} Гц')
                if cancel():raise InterruptedError('Остановлено')
            reference=resample(clip,sr,44100)
            aligned=current[:min(len(reference),len(current))]
            clean=reference[:len(aligned)];diff=clean-aligned
            save_wav(sound_dir/'resample_эталон_44100.wav',clean,44100)
            save_wav(sound_dir/'resample_разность.wav',diff,44100)
            metric=levels(clean,aligned)
            rows_res.append({'сигнал':label,'этап':'ИТОГО 96000→44100→48000→32000→44100',
                             'эталон_Гц':44100,'финал_Гц':44100,**metric})
            for idx,(_,arr,rate) in enumerate(recorded):
                rows_res.append({'сигнал':label,'этап':idx,'частота_Гц':rate,'отсчётов_стадии':len(arr),
                                 'частота_Найквиста_Гц':rate/2,'наблюдения_на_слух':'ЗАПОЛНИТЬ ВРУЧНУ'})
            spec=spectrum(sound_dir/'спектры_ресэмплинг.png',recorded,44100,f'{label}: каскадная передискретизация')
            wav=waveform(sound_dir/'осциллограммы_разность.png',clean,aligned,diff,44100,f'{label}: вычитание при 44,1 кГц')
            diffspec=spectrum(sound_dir/'спектр_разности_ресэмплинг.png',[('Разность',diff,44100)],44100,f'{label}: спектр разностного сигнала')
            plots.extend([spec,wav,diffspec]);preview['Ресэмплинг, спектры']=io.read_image(spec)
            preview['Разностный сигнал']=io.read_image(wav)
            protocol.append(f'Ресэмплинг {label}: SNR={metric["SNR_dB"]:.3f} дБ, остаток RMS={metric["разность_dBFS"]:.3f} dBFS; без психоакустического взвешивания')
        if mode in ('all','codec'):
            encoder=config.get('codec','MP3')
            if encoder not in ENCODERS:raise ValueError('Неизвестный аудиокодек')
            codec,ext=ENCODERS[encoder]
            ffmpeg=str(config.get('ffmpeg') or 'ffmpeg')
            if not (shutil.which(ffmpeg) or Path(ffmpeg).is_file()):raise FileNotFoundError('Не найден ffmpeg; задайте путь к ffmpeg.exe')
            encoding_rate=int(config.get('codec_rate') or (sr if label=='Музыка' else 44100))
            source=resample(clip,sr,encoding_rate)
            if source.shape[1]==1:source=np.repeat(source,2,axis=1)
            source_path=save_wav(sound_dir/'codec_эталон.wav',source,encoding_rate)
            rates=config.get('bitrates') or list(BITRATES)
            if isinstance(rates,str):rates=[int(v.strip()) for v in rates.replace(',',';').split(';') if v.strip()]
            for bitrate in rates:
                if cancel():raise InterruptedError('Остановлено')
                bitrate=int(bitrate)
                output=sound_dir/f'{encoder}_{bitrate}kbps{ext}'
                cmd=[ffmpeg,'-hide_banner','-y','-loglevel','error','-i',str(source_path),'-vn','-c:a',codec,
                     '-b:a',f'{bitrate}k','-ar',str(encoding_rate),'-ac',str(source.shape[1]),str(output)]
                try:
                    _run_ffmpeg(cmd,cancel)
                    decoded=_decode(output,encoding_rate,source.shape[1],ffmpeg)
                    decoded,lag=align_with_marker(source,decoded,encoding_rate)
                    diff=source-decoded
                    metrics=levels(source,decoded)
                    save_wav(sound_dir/f'разность_{encoder}_{bitrate}.wav',diff,encoding_rate)
                    audio_info=probe_encoded_audio(output,ffmpeg)
                    row={'сигнал':label,'кодек':encoder,'заданный_битрейт_кбитс':bitrate,
                         'размер_файла_байт':output.stat().st_size,
                         'оценка_по_размеру_файла_кбитс':8*output.stat().st_size/(len(source)/encoding_rate)/1000,
                         'фактический_битрейт_потока_кбитс':audio_info['bitrate_kbps'],
                         'фактическая_частота_Гц':audio_info['sample_rate'],
                         'фактические_каналы':audio_info['channels'],
                         'источник_метаданных':audio_info['source'],
                         'сдвиг_отсчётов':lag,**metrics,'оценка_на_слух':'','повторная_оценка_на_слух':'','наблюдения':''}
                    rows_codec.append(row)
                    spec=spectrum(sound_dir/f'спектры_{encoder}_{bitrate}.png',
                                  [('Эталон',source,encoding_rate),(f'{encoder} {bitrate}k',decoded,encoding_rate),('Разность',diff,encoding_rate)],encoding_rate,
                                  f'{label}: {encoder} {bitrate} кбит/с')
                    plots.append(waveform(sound_dir/f'осциллограммы_{encoder}_{bitrate}.png',source,decoded,diff,encoding_rate,f'{label}: {encoder} {bitrate} кбит/с'))
                    save_wav(sound_dir/f'декодировано_{encoder}_{bitrate}.wav',decoded,encoding_rate)
                    plots.append(spec);preview['Спектры сжатия']=io.read_image(spec)
                    progress(f'{label}: {encoder} задано {bitrate} кбит/с, фактически {audio_info["bitrate_kbps"]} кбит/с; SNR={metrics["SNR_dB"]:.2f} дБ, сдвиг {lag} отсчётов')
                    protocol.append(f'{label} | {encoder} | задано {bitrate} кбит/с | поток {audio_info["bitrate_kbps"]} кбит/с | фактическая частота {audio_info["sample_rate"]} Гц | SNR {metrics["SNR_dB"]:.2f} дБ | задержка {lag} отсчётов')
                except (RuntimeError,ValueError) as e:
                    errors.append(f'{label} / {encoder} / {bitrate} кбит/с: {e}')
                    protocol.append('РЕЖИМ НЕ ПОДДЕРЖАН / ОШИБКА: '+errors[-1]);progress(errors[-1])
    io.write_csv(root/'таблица_ресэмплинг.csv',rows_res)
    io.write_csv(root/'таблица_кодеки.csv',rows_codec)
    io.write_csv(root/'исходные_параметры.csv',inputs_metadata)
    io.write_text(root/'ПРОТОКОЛ_ОТЧЕТА.txt','\n'.join(protocol+['','Неподдержанные режимы:',*errors,
           'ВНИМАНИЕ: этапы субъективного прослушивания, ГОСТ-измерения по псофометру и вывод заполняются человеком.']))
    io.write_json(root/'условия_эксперимента.json',{**{k:v for k,v in config.items() if k not in ('output',)},
               'этапы_ресэмплинга':SAMPLE_RATES,'ошибки':errors,'исходные_данные':inputs_metadata})
    return {'folder':str(root),'metrics':{'ресэмплинг_строк':len(rows_res),'кодек_измерений':len(rows_codec),'ошибок':len(errors)},
            'images':dict(list(preview.items())[:4]),'preview':str(plots[0]) if plots else None}


def run_all(config,progress=lambda s:None,cancel=lambda:False):
    return run_experiment({**config,'mode':'all','full':True},progress,cancel)


def single(config,progress=lambda s:None,cancel=lambda:False):
    return run_experiment({**config,'full':False},progress,cancel)
