"""Внешние операции: изображения, CSV/JSON, текстовые протоколы, графики, папки."""
from __future__ import annotations
import csv
from threading import RLock
from functools import wraps
import json
import math
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass,field
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Matplotlib используется только для статических файлов; backend не зависит от окна Qt.
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from .math_utils import as_u8

PROJECT_ROOT=Path(__file__).resolve().parent.parent


def result_dir(lab):
    return PROJECT_ROOT/f'результаты {lab}'


def ensure(path):
    path=Path(path);path.mkdir(parents=True,exist_ok=True)
    return path


def read_image(path):
    if not path or not Path(path).is_file():raise FileNotFoundError(f'Не найден файл изображения: {path}')
    with Image.open(path) as im:return np.asarray(im.convert('RGB'),dtype=np.uint8)


def write_image(path,data):
    path=Path(path);ensure(path.parent)
    Image.fromarray(as_u8(data)).save(path)
    return path


def downsample(path,factor=4,mode='bicubic',dst=None):
    if factor not in (2,4,8,16):raise ValueError('Поддерживается уменьшение в 2, 4, 8 или 16 раз')
    with Image.open(path) as im:
        im=im.convert('RGB')
        w,h=im.size
        out=im.resize((max(1,round(w/factor)),max(1,round(h/factor))),
                      resample=Image.Resampling.NEAREST if mode=='nearest' else Image.Resampling.BICUBIC)
        if dst:ensure(Path(dst).parent);out.save(dst,format='BMP')
        return np.asarray(out), (w,h)


def create_352_288(img,path):
    im=Image.fromarray(as_u8(img)).resize((352,288),Image.Resampling.BICUBIC).convert('RGB')
    ensure(Path(path).parent);im.save(path,format='BMP');return np.asarray(im)


def safe_float(val):
    if val is None:return ''
    if isinstance(val,(float,np.floating)):
        if math.isinf(val):return '∞'
        if math.isnan(val):return '—'
        return f'{float(val):.5f}'.rstrip('0').rstrip('.')
    return str(val)


def write_csv(path,rows,headers=None):
    path=Path(path);ensure(path.parent)
    if not rows:return path
    if headers is None:headers=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=headers,extrasaction='ignore',delimiter=';')
        wr.writeheader()
        for row in rows:
            wr.writerow({k: safe_float(row.get(k,'')) for k in headers})
    return path


def read_csv(path):
    with open(path,'r',encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,delimiter=';'))


def write_text(path,text):
    path=Path(path);ensure(path.parent);path.write_text(text,encoding='utf-8');return path


def write_json(path,obj):
    path=Path(path);ensure(path.parent)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,
                               default=lambda x: x.tolist() if isinstance(x,np.ndarray) else str(x)),encoding='utf-8')
    return path


def _font(size=20):
    for font in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','C:/Windows/Fonts/arial.ttf'):
        if Path(font).exists():return ImageFont.truetype(font,size)
    return ImageFont.load_default()


def image_panel(path,parts,cols=3,title='',max_side=440):
    """Сохранить сравнительную иллюстрацию. parts: [(подпись, numpy image), ...]."""
    parts=list(parts);count=len(parts)
    if not count:raise ValueError('Нет изображений')
    cols=min(cols,count);rows=(count+cols-1)//cols
    tile_w,tile_h=max_side,int(max_side*.74)
    header=80 if title else 18
    out=Image.new('RGB',(cols*tile_w+20,(tile_h+58)*rows+header+10),'white')
    d=ImageDraw.Draw(out)
    if title:d.text((18,16),title,fill='#111827',font=_font(21))
    for k,(label,raw) in enumerate(parts):
        r,c=divmod(k,cols)
        img=Image.fromarray(as_u8(raw)).convert('RGB')
        img.thumbnail((tile_w-22,tile_h-14),Image.Resampling.LANCZOS)
        x=10+c*tile_w+(tile_w-img.width)//2
        y=header+r*(tile_h+58)+10+(tile_h-img.height)//2
        out.paste(img,(x,y))
        d.text((20+c*tile_w,header+r*(tile_h+58)+tile_h+8),str(label)[:58],fill='#161616',font=_font(15))
    path=Path(path);ensure(path.parent);out.save(path)
    return path


def image_grid(path,arrays,labels,title='',cols=3):
    return image_panel(path,list(zip(labels,arrays)),cols,title)


def plot_series(path,data, title,xlabel,ylabel, xlog=False,ylog=False,integer_x=False):
    """data={название:(x,y)}; None/nonfinite values omitted."""
    fig,ax=plt.subplots(figsize=(9.2,5.1))
    shown=0
    for name,(xs,ys) in data.items():
        good=[(float(x),float(y)) for x,y in zip(xs,ys) if x not in ('',None) and y not in ('',None,'—')
              and math.isfinite(float(x)) and math.isfinite(float(y))]
        if not good:continue
        x,y=zip(*good);ax.plot(x,y,marker='o',linewidth=1.5,label=name);shown+=1
    if not shown:
        ax.text(.5,.5,'Нет заполненных численных / субъективных оценок',transform=ax.transAxes,
                ha='center',va='center',fontsize=12)
    if shown>1:ax.legend(loc='best',fontsize=9)
    ax.set(title=title,xlabel=xlabel,ylabel=ylabel)
    if xlog:ax.set_xscale('log')
    if ylog:ax.set_yscale('log')
    if integer_x:ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.grid(alpha=.25)
    fig.tight_layout()
    path=Path(path);ensure(path.parent);fig.savefig(path,dpi=170);plt.close(fig)
    return path


def plot_table(path,rows,columns,title='',max_rows=35):
    """PNG-таблица (если много строк, страницы с суффиксами -01,-02 ...)."""
    path=Path(path);ensure(path.parent);files=[]
    if not rows:return []
    for off in range(0,len(rows),max_rows):
        sub=rows[off:off+max_rows]
        h=max(2.,min(16, .5*len(sub)+1.5));w=max(10.,2.05*len(columns))
        fig,ax=plt.subplots(figsize=(w,h));ax.axis('off')
        table=ax.table(cellText=[[safe_float(r.get(c,'')) for c in columns] for r in sub],
                       colLabels=columns,loc='center',cellLoc='center')
        table.auto_set_font_size(False);table.set_fontsize(8);table.scale(1,1.35)
        ax.set_title(title + (f' — часть {off//max_rows+1}' if len(rows)>max_rows else ''),pad=15)
        fig.tight_layout()
        fname=path if len(rows)<=max_rows else path.with_name(path.stem+f'_{off//max_rows+1:02d}'+path.suffix)
        fig.savefig(fname,dpi=145,bbox_inches='tight');plt.close(fig);files.append(fname)
    return files


@dataclass
class Reporter:
    lab:int
    root:Path
    title:str
    logs:list[str]=field(default_factory=list)
    index:dict=field(default_factory=dict)

    def __post_init__(self):
        self.root=ensure(self.root)
        self.say(f'{self.title}\nДата формирования: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
        self.say('Примечание: ПО исполняет численные модели; показатели не считаются результатами оригинальных Lab.exe/Picture.exe/Filter.exe.')

    def say(self,text):self.logs.append(str(text))
    def section(self,name):self.say('\n'+'='*74+'\n'+name+'\n'+'='*74)
    def table(self,tag,rows,columns=None,title=None):
        rows=list(rows)
        if not rows:return
        if columns is None:columns=list(rows[0])
        dst=ensure(self.root/'таблицы')
        csv_path=write_csv(dst/(tag+'.csv'),rows,columns)
        plot_table(dst/(tag+'.png'),rows,columns,title or tag)
        self.say('\n'+(title or tag)+'\n'+' | '.join(columns))
        for row in rows:self.say(' | '.join(safe_float(row.get(k,'')) for k in columns))
        self.index[tag]=str(csv_path.relative_to(self.root))

    def finish(self,metadata=None):
        self.section('ОГРАНИЧЕНИЯ, ИНТЕРПРЕТАЦИЯ И РЕКОМЕНДАЦИИ')
        self.say('PSNR — объективная метрика. Пятибалльные субъективные оценки заполняет наблюдатель; они не вычисляются автоматически из PSNR.')
        if self.lab in (61,64):self.say('Оценка коэффициента сжатия по энтропии коэффициентов — модельная нижняя оценка битовой стоимости; она не эквивалентна размеру файла JPEG.')
        self.say('Сведения о режимах и параметрах приведены в соответствующих CSV и JSON. Скриншоты оригинальных лабораторных программ не генерируются.' if self.lab else 'FFmpeg используется для фактического кодирования и измерения; наличие субъективных оценок проверяйте отдельно.')
        write_text(self.root/'ПРОТОКОЛ_ОТЧЕТА.txt','\n'.join(self.logs)+'\n')
        write_json(self.root/'МАНИФЕСТ.json',{'lab':self.lab,'title':self.title,'tables':self.index,'metadata':metadata or {},
                                         'created':datetime.now().isoformat(timespec='seconds')})
        return self.root


def subject_rating_plot(root, csv_name='исключение_коэффициентов.csv',x='число_коэффициентов',group='преобразование'):
    """Обновить график субъективной оценки ПОСЛЕ ручного заполнения CSV."""
    from collections import defaultdict
    path=Path(root)/'таблицы'/csv_name
    if not path.exists():return None
    rows=read_csv(path);groups=defaultdict(lambda:([],[]))
    for r in rows:
        try:
            score=float(r['оценка_качества'])
            xx=float(r[x])
            name=str(r.get(group,'Все'))
            if r.get('кодек'):
                name=str(r['кодек'])+(f" / {r['разрешение']}" if r.get('разрешение') else '')
            if r.get('изображение'):name+=f" / изображение {r['изображение']}"
            if r.get('размер_блока'):name+=f" / N={r['размер_блока']}"
        except (ValueError,KeyError,TypeError):continue
        groups[name][0].append(xx);groups[name][1].append(score)
    return plot_series(Path(root)/'графики'/('ручная_оценка_'+path.stem+'.png'),groups,
                       'Субъективная оценка (введена вручную)',x,'Баллы, 1…5')

# Один процесс может одновременно запускать расчёты в нескольких QThread.
# Matplotlib pyplot использует глобальное состояние: сохраняем графики последовательно.
_PLOT_LOCK=RLock()
def _synchronized_plot(func):
    @wraps(func)
    def locked(*args,**kwargs):
        with _PLOT_LOCK:return func(*args,**kwargs)
    return locked
plot_series=_synchronized_plot(plot_series)
plot_table=_synchronized_plot(plot_table)


def plot_dual_speed(path, rows):
    """График скорости: левая ось fps, правая — fps / fps(H.264 FHD)."""
    from collections import defaultdict
    grouped=defaultdict(list)
    for row in rows:
        if row.get('скорость_кадров_с') is not None and row.get('относительная_скорость') is not None:
            grouped[str(row['кодек'])].append(row)
    if not grouped:return None
    fig,ax=plt.subplots(figsize=(10,5.8))
    factor=None
    for name,rr in grouped.items():
        rr.sort(key=lambda x:x['пикселей'])
        xx=[r['пикселей']/1e6 for r in rr]
        yy=[r['скорость_кадров_с'] for r in rr]
        ax.plot(xx,yy,'-o',label=name)
        for r in rr:
            if r['относительная_скорость']:
                factor=r['скорость_кадров_с']/r['относительная_скорость'];break
    ax2=ax.twinx()
    if factor and factor>0:
        lo,hi=ax.get_ylim();ax2.set_ylim(lo/factor,hi/factor)
    ax.set(title='Скорость программного кодирования FFmpeg',
           xlabel='Миллионов пикселей в кадре',ylabel='Скорость, кадров/с')
    ax2.set_ylabel('Относительная скорость (H.264 Full HD = 1)')
    ax.grid(alpha=.25);ax.legend(loc='best')
    fig.tight_layout();path=Path(path);ensure(path.parent);fig.savefig(path,dpi=180);plt.close(fig)
    return path
plot_dual_speed=_synchronized_plot(plot_dual_speed)


# --- Общие операции аудио: файловый ввод/вывод без потерь ---
def read_audio_lossless(path, max_seconds=None):
    import soundfile as sf
    p=Path(path)
    if not p.is_file():raise FileNotFoundError(f'Аудиофайл не найден: {p}')
    if p.suffix.lower() not in ('.flac','.wav','.wave','.aif','.aiff'):
        raise ValueError('Для исходного музыкального материала требуется WAV / FLAC / AIFF без потерь')
    with sf.SoundFile(p) as stream:
        data=stream.read(frames=-1 if max_seconds is None else round(float(max_seconds)*stream.samplerate),
                         dtype='float64',always_2d=True)
        return data,stream.samplerate,stream.subtype


def write_audio_wav(path,samples,sample_rate):
    import soundfile as sf
    path=Path(path);ensure(path.parent)
    sf.write(str(path),np.clip(samples,-1,1),int(sample_rate),subtype='PCM_24')
    return path
