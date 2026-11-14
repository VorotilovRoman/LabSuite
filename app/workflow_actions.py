"""Adapters with the same worker contract as laboratory operations."""
from pathlib import Path
from . import external_ops as io, lab64, lab65, lab_ffmpeg


def homework64(config, progress=lambda s:None, cancel=lambda:False):
    if cancel():raise InterruptedError('Остановлено')
    root=io.ensure(Path(config['output'])/'домашнее задание')
    data=lab64.homework(config,root)
    if data is None:raise ValueError('Укажите обе цифры билета a и b')
    progress(data['text'])
    return {'folder':str(root),'metrics':{'a':config['a'],'b':config['b']}}


def homework65(config, progress=lambda s:None, cancel=lambda:False):
    if cancel():raise InterruptedError('Остановлено')
    root=io.ensure(Path(config['output'])/'домашнее задание')
    data=lab65.homework(config,root);progress(data['text'])
    return {'folder':str(root),'metrics':{'вариант':config['home_variant']}}


def prepare352(config, progress=lambda s:None, cancel=lambda:False):
    if cancel():raise InterruptedError('Остановлено')
    root=io.ensure(Path(config['output'])/'подготовка')
    path=root/'Image_352x288_RGB24.bmp'
    image=io.create_352_288(io.read_image(config['input']),path)
    progress('Подготовлен BMP 352×288: '+str(path))
    return {'folder':str(root),'images':{'BMP 352×288':image},'generated_image':str(path)}


def camera(config, progress=lambda s:None, cancel=lambda:False):
    try:import cv2
    except ImportError:raise RuntimeError('Для камеры установите opencv-python')
    import sys
    capture=cv2.VideoCapture(0,cv2.CAP_DSHOW) if sys.platform=='win32' else cv2.VideoCapture(0)
    try:
        if not capture.isOpened():raise RuntimeError('Камера не открылась. Проверьте разрешения ОС.')
        frame=None
        for _ in range(5):
            if cancel():raise InterruptedError('Остановлено')
            ok,frame=capture.read()
        if not ok or frame is None:raise RuntimeError('Не удалось получить кадр')
    finally:capture.release()
    root=io.ensure(Path(config['output'])/'камера');path=root/'Кадр_352x288.bmp'
    image=io.create_352_288(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB),path)
    progress('Кадр сохранён: '+str(path))
    return {'folder':str(root),'images':{'Кадр камеры':image},'generated_image':str(path)}


def check_video_tools(config,progress=lambda s:None,cancel=lambda:False):
    if cancel():raise InterruptedError('Остановлено')
    ffmpeg,ffprobe=lab_ffmpeg._checked_tools(config['ffmpeg'],config['ffprobe'])
    codecs=lab_ffmpeg.available_codecs(ffmpeg)
    root=io.ensure(Path(config['output'])/'проверка инструментов')
    io.write_csv(root/'кодировщики.csv',[{'кодек':name,'доступен':available} for name,available in codecs.items()])
    progress('\n'.join(name+': '+('доступен' if value else 'нет в сборке') for name,value in codecs.items()))
    return {'folder':str(root),'metrics':codecs}


def manual_vote(config,progress=lambda s:None,cancel=lambda:False):
    from . import lab_itu500
    if cancel():raise InterruptedError('Остановлено')
    if not config.get('confirmed'):raise ValueError('Подтвердите, что наблюдатель уже посмотрел изображения')
    lab_itu500.record_vote(config,config['observer'],int(config['score']),source='ручной ввод после показа',late=True)
    progress('Ручная оценка сохранена с отметкой о неконтролируемом времени показа')
    return lab_itu500.statistics_only(config,progress,cancel)
